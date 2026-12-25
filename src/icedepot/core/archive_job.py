# SPDX-License-Identifier: Apache-2.0
"""The archive flow as one job, for callers that show progress instead of printing it.

SPEC 5.1. ``ArchiveJob.prepare`` scans, hashes and plans a folder and estimates the cost,
writing nothing anywhere (a dry run). ``ArchiveJob.upload`` carries the plan out after the
same checks as ``icedepot archive``: sign-in, bucket health, the archive lock, then the bucket
README, upload and verify, the safe-to-delete report and a catalog snapshot. Both are meant to
run in a worker thread; ``view`` gives a consistent copy of the state at any time, and
``stop`` asks the running step to end.

Hashing and uploading each run inside keep-awake, entered in the calling thread (on Windows
the setting belongs to that thread). Local files are only read.
"""

from __future__ import annotations

import enum
import hashlib
import os
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError

from icedepot.core import (
    archive,
    auth,
    awake,
    catalog,
    config,
    cost,
    destination,
    health,
    marker,
    media,
    pacing,
    plan,
    readme,
    report,
    reviews,
    rules,
    scanner,
    snapshot,
    status,
    storage,
    sync,
)

# No guess at the time left before this much of the upload is behind it: it would jump about.
MIN_SECONDS_FOR_GUESS = 10.0
MIN_SHARE_FOR_GUESS = 0.01
# Hashes are handed to ``ArchiveJob.keep`` this many at a time, or after this many seconds.
KEEP_FILES = 200
KEEP_SECONDS = 5.0
# How long a plan waits for a catalog that is being written to.
CATALOG_WAIT_SECONDS = 120.0

OverviewProvider = Callable[[], status.Overview]
DiskUsage = Callable[[Path], int]


class Phase(enum.Enum):
    WAITING = "waiting"  # for its turn: nothing was done yet
    SCANNING = "scanning"
    HASHING = "hashing"
    PLANNED = "planned"
    UPLOADING = "uploading"
    FINISHING = "finishing"
    DONE = "done"
    STOPPED = "stopped"
    FAILED = "failed"


RUNNING = frozenset({Phase.SCANNING, Phase.HASHING, Phase.UPLOADING, Phase.FINISHING})


class Stopped(Exception):
    """Raised inside a step when the job was asked to stop."""


def local_region() -> str:
    """The bucket's region as the archive finds it, without signing in or any network call.

    Same order as the sign-in: the local settings, then the AWS CLI's saved region, then the
    default. Settings that cannot be read are passed over here; the archive reports them.
    """
    try:
        settings = config.load()
    except config.ConfigError:
        settings = config.Settings()
    try:
        return auth.resolve_region(settings, boto3.Session())
    except BotoCoreError:
        return settings.region or config.DEFAULT_REGION


def local_bucket(last_bucket: str | None) -> str | None:
    """The bucket the next archive would use, as far as can be known without signing in.

    The account comes from the last bucket archived to on this computer, and the region from
    ``local_region``. None when no bucket was archived to yet: then nothing counts as archived.
    """
    account = catalog.bucket_account(last_bucket)
    return auth.bucket_name(account, local_region()) if account else None


def saved_rules(names: tuple[str, ...] | None) -> rules.Rules:
    """What to leave out, from the settings, when a folder is scanned: nothing when the person
    chose the files ``names`` one by one. Raises ConfigError."""
    return rules.NO_RULES if names is not None else config.load().leave_out


# Kept here for callers that use it from this module.
catalog_info = sync.catalog_info


@dataclass(frozen=True)
class EstimateResult:
    """The cost estimate of the plan's uploads, or why there is none."""

    estimate: cost.Estimate | None = None
    unavailable: str = ""


def estimate_for(
    archive_plan: plan.ArchivePlan,
    region: str,
    part_size: int = storage.PART_SIZE,
    previews: media.Previews = media.ALL_PREVIEWS,
) -> EstimateResult:
    """Estimate the plan's uploads in ``region``. No estimate when nothing is uploaded."""
    if not archive_plan.count(plan.Action.UPLOAD):
        return EstimateResult()
    try:
        prices = cost.prices_for(region)
    except cost.PriceError as error:
        return EstimateResult(unavailable=str(error))
    if prices is None:
        return EstimateResult(
            unavailable=f"IceDepot has no prices for {region}. Expect a higher bill than in "
            "US East (N. Virginia), one of the cheapest regions."
        )
    return EstimateResult(cost.estimate(archive_plan, prices, part_size, previews))


@dataclass
class State:
    """Everything a page shows about a job. ``ArchiveJob.view`` returns a copy."""

    folder: Path
    into: str  # the folder of the archive its files go to
    phase: Phase = Phase.SCANNING
    error: str = ""
    # Sign-in state when a check stopped the upload, so the caller can say how to sign in.
    sign_in: auth.SignIn | None = None
    problems: list[health.Result] = field(default_factory=list)
    lock_device: str = ""
    # The run is over, but its own lock could not be given back.
    lock_left: bool = False
    warnings: list[str] = field(default_factory=list)
    # What happened to the catalog: the sync before the plan, a merge before the snapshot.
    catalog_notes: list[str] = field(default_factory=list)
    stop_requested: bool = False
    # The catalog matched the bucket when the plan was made: what it calls archived is.
    synced: bool = False
    # Some of what was read could not be saved for a restart.
    unsaved: bool = False
    # The folder is looked at again just before the upload, and what was found when it is not
    # what the person agreed to any more.
    checking_again: bool = False
    changed: str = ""
    # Pause and speed limit of the upload (Mbit/s, None for no limit).
    paused: bool = False
    speed_limit: float | None = None
    # Progress.
    to_hash: int = 0
    hashed: int = 0
    to_hash_bytes: int = 0
    hashed_bytes: int = 0
    to_do: int = 0
    done: int = 0
    done_bytes: int = 0
    to_do_bytes: int = 0
    last_file: str = ""
    # Bytes of the files done and of the part of the current file already sent, and the time
    # left at the speed so far (None while it cannot be guessed, or while paused).
    sent_bytes: int = 0
    seconds_left: float | None = None
    # Results of each step.
    scan: scanner.ScanResult | None = None
    hashes: scanner.HashResult | None = None
    plan: plan.ArchivePlan | None = None
    estimate: EstimateResult = field(default_factory=EstimateResult)
    shown: str = ""  # changes with everything the person agrees to (``fingerprint``)
    region: str = ""
    bucket: str | None = None
    ready: bool = False
    result: archive.ArchiveResult | None = None
    report: report.Report | None = None
    saved: snapshot.Saved | None = None
    took_over: marker.Lock | None = None
    readme_outcome: readme.Outcome | None = None

    @property
    def running(self) -> bool:
        return self.phase in RUNNING

    @property
    def can_upload(self) -> bool:
        """A plan is ready and not carried out: first time, or again after a failed check."""
        return (
            self.plan is not None
            and self.result is None
            and self.phase in (Phase.PLANNED, Phase.FAILED)
        )

    @property
    def needs_work(self) -> bool:
        return self.plan is not None and archive.needs_work(self.plan)

    @property
    def left_out(self) -> list[str]:
        """Files the plan could not include: not read, or with a key too long."""
        if self.scan is None or self.hashes is None or self.plan is None:
            return []
        return (
            [f"{item.rel_path}: {item.reason}" for item in self.scan.unreadable]
            + [f"{item.rel_path}: changed while hashing" for item in self.hashes.changed]
            + [f"{item.rel_path}: {item.reason}" for item in self.hashes.unreadable]
            + [
                f"{entry.rel_path}: key longer than 1,024 bytes"
                for entry in self.plan.with_action(plan.Action.KEY_TOO_LONG)
            ]
        )

    @property
    def folders_left_out(self) -> bool:
        """Whether some of ``left_out`` are folders, with an unknown number of files."""
        return self.scan is not None and any(item.folder for item in self.scan.unreadable)

    @property
    def nothing_read(self) -> bool:
        """The review ended, and not one file of the folder could be read."""
        return bool(self.left_out) and self.hashes is not None and not self.hashes.hashed

    @property
    def not_archived(self) -> int:
        """How many files (or folders in it) a finished upload did not archive."""
        if self.result is None:
            return 0
        return len(self.result.failures) + len(self.left_out)


# One folder at a time takes free space, so two that start at the same moment never count the
# same bytes. Nothing slow is done under it: a network drive that does not answer would hold up
# the other folders.
_room = threading.Lock()


def _disk_of(folder: Path) -> int | None:
    try:
        return os.stat(folder).st_dev
    except OSError:
        return None


def _no_space(error: scanner.NotEnoughSpace, so: str, others: int = 0) -> str:
    """``others``: what the other folders still have to download to the same disk."""
    if others and error.free + others >= error.needed:
        return (
            "Not enough free space to read the cloud-only files. They need "
            f"{format_size(error.needed)} free (including 1 GB to spare), and the disk has "
            f"{format_size(error.free + others)} free, of which other folders at work still "
            f"need {format_size(others)}. {so} Free up space, then try again."
        )
    return (
        "Not enough free space to read the cloud-only files. They need "
        f"{format_size(error.needed)} free (including 1 GB to spare), and the disk "
        f"has {format_size(error.free + others)} free. {so} To archive this "
        "folder a few GB at a time, run `icedepot archive FOLDER --chunked` in a "
        "terminal: it waits between chunks while you free space."
    )


def fingerprint(archive_plan: plan.ArchivePlan, region: str) -> str:
    """A short text for exactly this plan: its files, their content, where each one goes, and the
    region whose prices are shown."""
    where = (archive_plan.bucket, archive_plan.into, region)
    digest = hashlib.sha256(repr(where).encode())
    for entry in archive_plan.entries:
        row = (entry.rel_path, entry.action.value, entry.key, entry.file.size, entry.file.sha256)
        digest.update(repr(row).encode("utf-8", "surrogatepass"))
    return digest.hexdigest()[:32]


def _moved_by_rules(old: scanner.ScanResult | None, new: scanner.ScanResult | None) -> set[str]:
    """The files that other rules took in, or left out, since the scan ``old``."""
    if old is None or new is None or old.rules == new.rules:
        return set()
    out_before = {item.file.rel_path for item in old.ruled_out}
    out_after = {item.file.rel_path for item in new.ruled_out}
    return out_before ^ out_after


def _same_folder(old: State, new: State) -> str:
    """ "" when ``new``, planned just before the upload, asks for nothing beyond ``old``, which
    the person agreed to. Otherwise what changed.

    Files may have been archived in between by another run: then there is less to do, not more.
    """
    if old.plan is None or old.hashes is None or new.plan is None or new.hashes is None:
        return "The folder could not be compared with its review."
    before = {item.file.rel_path: item.sha256 for item in old.hashes.hashed}
    after = {item.file.rel_path: item.sha256 for item in new.hashes.hashed}
    differ = {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}
    by_rules = differ & _moved_by_rules(old.scan, new.scan)
    count = len(differ - by_rules)
    said = []
    if by_rules:
        said.append("What to leave out was changed in Settings since the review.")
    if count:
        files = "1 file was" if count == 1 else f"{count:,} files were"
        said.append(f"{files} changed, added or removed since the review.")
    if said:
        return " ".join(said)
    if old.plan.bucket is not None and old.plan.bucket != new.plan.bucket:
        return "The review was made for another bucket."
    if old.region != new.region:
        return f"The review showed the prices of {old.region}, but your archive is in {new.region}."
    upload = plan.Action.UPLOAD
    agreed = {entry.rel_path for entry in old.plan.with_action(upload)}
    more = [entry for entry in new.plan.with_action(upload) if entry.rel_path not in agreed]
    if more:
        files = "1 more file" if len(more) == 1 else f"{len(more):,} more files"
        return f"The archive changed since the review: {files} would be uploaded."
    return ""


def _work_entries(archive_plan: plan.ArchivePlan) -> list[plan.PlanEntry]:
    return [
        entry
        for entry in archive_plan.entries
        if entry.action not in (plan.Action.ALREADY_ARCHIVED, plan.Action.KEY_TOO_LONG)
    ]


def _at_once(work: Callable[[], None]) -> bool:
    work()
    return True


class ArchiveJob:
    """One archive of one folder, or of the files ``names`` in it: a plan, then an upload once
    the user confirms."""

    def __init__(
        self,
        folder: Path,
        into: str | None = None,
        *,
        disk_usage: DiskUsage | None = None,
        part_size: int = storage.PART_SIZE,
        keep_awake: Callable[[], Any] = awake.keep_awake,
        previews: media.Previews = media.ALL_PREVIEWS,
        names: tuple[str, ...] | None = None,
        rules_for: Callable[[tuple[str, ...] | None], rules.Rules] = saved_rules,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        # For the time left: seconds spent uploading, without the pauses, up to `_since`.
        self._worked = 0.0
        self._since: float | None = None
        self._sent_before = 0  # what the pacer had sent when the current file started
        self.names = names
        self.previews = previews
        # What an earlier run of this review read, and where to keep what this one reads.
        self.known: Mapping[str, reviews.Known] = {}
        # (False: it could not be kept. It is given again with the next.)
        self.keep: Callable[[list[scanner.HashedFile]], bool] | None = None
        self._stop = threading.Event()
        self._held: marker.Held | None = None  # the archive lock, while an upload has it
        self.pacer = pacing.Pacer()
        self._rules_for = rules_for
        self._rules = rules.NO_RULES  # those of the last look at the folder
        self._disk_usage = disk_usage
        # Cloud-only files this job still has to read, with their size, and what the other jobs
        # at work still download to the disk of a folder: the free space is shared.
        self._downloads: dict[str, int] = {}
        self.others_download: Callable[[int | None], int] = lambda _: 0
        self.disk: int | None = None  # the number of the disk they go to, None when not known
        self._others = 0  # what they needed at the last check
        # Waits until the folders that come first have taken theirs, and whether this one has.
        self.room_turn: Callable[[], None] = lambda: None
        self.room_asked = False
        # How many of its files may be downloaded at once now.
        self.cloud_reads: Callable[[], int] = lambda: scanner.CLOUD_READS
        self._part_size = part_size
        self._keep_awake = keep_awake
        self._given_into = into
        self._state = State(folder=folder, into=into or "")

    # The disk.

    def to_download(self) -> int:
        """The bytes of the cloud-only files this job still has to read."""
        with self._lock:
            return sum(self._downloads.values())

    def _take_room(self, listing: scanner.ScanResult) -> None:
        """Say that the cloud-only files of ``listing`` will be downloaded, when the disk has room
        for them beside what the other jobs download. Raises NotEnoughSpace."""
        try:
            found = {item.rel_path: item.size for item in listing.cloud_only}
            if found:
                self._take(listing, found)
        finally:
            self.room_asked = True

    def _take(self, listing: scanner.ScanResult, found: dict[str, int]) -> None:
        disk = _disk_of(listing.root)
        free = (self._disk_usage or scanner.free_bytes)(listing.root)
        with _room:
            self._others = self.others_download(disk)
            scanner.check_free_space(listing, lambda _: free - self._others)
            with self._lock:
                self.disk, self._downloads = disk, found

    def _downloads_over(self) -> None:
        with self._lock:
            self._downloads = {}

    # State shared with other threads.

    def view(self) -> State:
        """A copy of the state, consistent at one moment."""
        with self._lock:
            copy = State(**self._state.__dict__)
            copy.warnings = list(self._state.warnings)
            copy.catalog_notes = list(self._state.catalog_notes)
            copy.problems = list(self._state.problems)
            if copy.phase is Phase.UPLOADING:
                self._measure(copy)
            return copy

    def _measure(self, state: State) -> None:
        """Fill in the bytes sent and the time left. Called with the lock held."""
        current = max(0, self.pacer.sent - self._sent_before)
        state.sent_bytes = min(state.done_bytes + current, state.to_do_bytes)
        worked = self._worked
        if self._since is not None:
            worked += self._clock() - self._since
        enough = state.sent_bytes >= state.to_do_bytes * MIN_SHARE_FOR_GUESS
        if state.paused or not state.sent_bytes or not enough or worked < MIN_SECONDS_FOR_GUESS:
            return
        state.seconds_left = (state.to_do_bytes - state.sent_bytes) * worked / state.sent_bytes

    def stop(self) -> None:
        """Ask the running step to end: hashing at once, uploading after the current file.

        A paused upload is resumed first, so it ends after the current file.
        """
        self._stop.set()
        with self._lock:
            self._state.stop_requested = True
        self.resume()

    def pause(self) -> None:
        """Pause the upload before its next file or part. Nothing changes when none runs."""
        with self._lock:
            if self._state.phase is not Phase.UPLOADING or self._state.stop_requested:
                return
            self.pacer.pause()
            self._state.paused = True
            if self._since is not None:
                self._worked += self._clock() - self._since
                self._since = None

    def resume(self) -> None:
        self.pacer.resume()
        with self._lock:
            self._state.paused = False
            if self._since is None:
                self._since = self._clock()

    def set_speed_limit(self, mbit: float | None) -> None:
        """Limit the upload speed in Mbit/s (None: no limit). ValueError when out of range."""
        self.pacer.set_mbit(mbit)
        self._set(speed_limit=mbit)

    def fail(self, text: str) -> None:
        """End the job with an error the caller caught, so it never looks still running."""
        self._fail(text)

    def _set(self, **changes: Any) -> None:
        with self._lock:
            for name, value in changes.items():
                setattr(self._state, name, value)

    def _warn(self, text: str) -> None:
        with self._lock:
            self._state.warnings.append(text)

    def _fail(self, text: str, **changes: Any) -> None:
        self._set(phase=Phase.FAILED, error=text, **changes)

    @contextmanager
    def _awake(self) -> Iterator[None]:
        with self._keep_awake() as result:
            if result.state is awake.State.FAILED:
                self._warn(f"IceDepot could not keep this computer awake: {result.detail}.")
            yield

    # Plan (dry run).

    def wait(self, stopped: bool = False) -> None:
        """Say that the job waits for its turn, until ``prepare`` is called. ``stopped``: the
        person stopped it in an earlier run."""
        self._set(phase=Phase.STOPPED if stopped else Phase.WAITING)

    def prepare(
        self,
        overview: OverviewProvider | None = None,
        *,
        alone: Callable[[Callable[[], None]], bool] = _at_once,
    ) -> None:
        """Scan, hash, plan and estimate. Writes nothing. Ends in PLANNED, FAILED or STOPPED.

        ``overview`` gives the bucket and its region when signed in; without one, or when
        not signed in, the region is found as ``icedepot archive --dry-run`` finds it.
        Files in ``known`` with the same size and modified time are not read again. ``alone``
        runs the catalog sync, or skips it (False) while other work writes to the catalog.
        """
        try:
            self._prepare(overview, alone)
        except (Stopped, scanner.ReadingStopped):
            self._set(phase=Phase.STOPPED)
        except scanner.NotEnoughSpace as error:
            self._fail(_no_space(error, "Nothing was read.", self._others))
        except (
            plan.PlanError,
            catalog.CatalogError,
            config.ConfigError,
            scanner.ScanError,
        ) as error:
            self._fail(str(error))

    def check_again(self, overview: OverviewProvider) -> bool:
        """Look at the folder again just before the upload, reading only files that changed.

        True when there is nothing to upload that the person did not agree to. Otherwise the
        job is back in review with a new plan and the reason in ``changed``, or it failed.
        """
        agreed = self.view()
        self.known = self.read_so_far()
        self._set(checking_again=True)
        try:
            self.prepare(overview)
        finally:
            self._set(checking_again=False)
        found = self.view()
        if found.phase is not Phase.PLANNED:
            return False
        changed = _same_folder(agreed, found)
        self._set(changed=changed)
        return not changed and self._room_for_downloads(found)

    def _room_for_downloads(self, state: State) -> bool:
        """Whether the disk has room for the cloud-only files the upload reads again."""
        if state.scan is None or state.plan is None:
            return False
        files = [entry.file.file for entry in state.plan.with_action(plan.Action.UPLOAD)]
        try:
            self._take_room(replace(state.scan, files=files))  # until the upload ends
        except scanner.NotEnoughSpace as error:
            self._fail(_no_space(error, "Nothing was uploaded.", self._others))
            return False
        return True

    def read_so_far(self) -> dict[str, reviews.Known]:
        """What is known of the files read, for another job on the same folder."""
        hashes = self.view().hashes
        read = {i.file.rel_path: reviews.Known.of(i) for i in hashes.hashed} if hashes else {}
        return {**self.known, **read}

    def _hash(self, listing: scanner.ScanResult) -> scanner.HashResult:
        """Hash the files of ``listing`` that are not in ``known`` as they are now."""
        known = {
            item.rel_path: scanner.HashedFile(
                item, found.sha256, item.size, item.mtime_ns, item.ctime_ns
            )
            for item in listing.files
            if (found := self.known.get(item.rel_path)) is not None and found.fits(item)
        }
        fresh = [item for item in listing.files if item.rel_path not in known]
        self._set(
            hashed=len(known),
            hashed_bytes=sum(item.size for item in known.values()),
        )
        unsaved: list[scanner.HashedFile] = []
        count, since = 0, self._clock()  # since the last time they were given to ``keep``

        def save() -> None:
            nonlocal count, since
            if self.keep is not None and unsaved:
                kept = self.keep(list(unsaved))
                if kept:
                    unsaved.clear()
                self._set(unsaved=not kept)
            count, since = 0, self._clock()

        def one(done: scanner.HashedFile) -> None:
            nonlocal count
            unsaved.append(done)
            count += 1
            if count >= KEEP_FILES or self._clock() - since >= KEEP_SECONDS:
                save()

        def progress(done: scanner.ScannedFile) -> None:
            with self._lock:
                self._state.hashed += 1
                self._state.hashed_bytes += done.size
                self._downloads.pop(done.rel_path, None)

        to_read = replace(listing, files=fresh)
        if to_read.cloud_only:
            self.room_turn()
            if self._stop.is_set():  # it takes no room, and begins no download
                raise Stopped
        self._take_room(to_read)
        try:
            hashes = scanner.hash_files(
                to_read,
                progress=progress,
                stop=self._stop.is_set,
                hashed=one,
                cloud_reads=self.cloud_reads,
                check_space=False,
            )
        finally:
            save()
            self._downloads_over()
        if known:
            read = {item.file.rel_path: item for item in hashes.hashed}
            found_now = {**known, **read}
            hashes.hashed = [
                found_now[item.rel_path] for item in listing.files if item.rel_path in found_now
            ]
        return hashes

    def _prepare(
        self, overview: OverviewProvider | None, alone: Callable[[Callable[[], None]], bool]
    ) -> None:
        folder = self._state.folder
        into = destination.exact(folder, self._given_into)
        self._rules = self._rules_for(self.names)
        with self._lock:
            self._state.warnings.clear()
            self._state.catalog_notes.clear()
        self._set(
            into=into,
            phase=Phase.SCANNING,
            synced=False,
            error="",
            changed="",
            sign_in=None,
            problems=[],
            lock_device="",
            lock_left=False,
        )
        listing = scanner.scan(folder, rules=self._rules, names=self.names)
        self._set(
            scan=listing,
            to_hash=len(listing.files),
            to_hash_bytes=listing.total_bytes,
            phase=Phase.HASHING,
        )

        if self._stop.is_set():
            raise Stopped
        with self._awake():
            hashes = self._hash(listing)
        if self._stop.is_set():
            raise Stopped
        region, bucket, ready, connection = self._where(overview)
        if connection is not None and bucket is not None:
            s3_connection, name_of_bucket = connection, bucket
            alone(lambda: self._sync_first(s3_connection, name_of_bucket))
        archive_plan = self._plan(hashes, into, bucket)
        work = _work_entries(archive_plan)
        self._set(
            hashes=hashes,
            plan=archive_plan,
            shown=fingerprint(archive_plan, region),
            region=region,
            bucket=bucket,
            ready=ready,
            estimate=estimate_for(archive_plan, region, self._part_size, self.previews),
            to_do=len(work),
            to_do_bytes=sum(
                entry.file.size for entry in work if entry.action is plan.Action.UPLOAD
            ),
            phase=Phase.PLANNED,
        )

    def _plan(self, hashes: scanner.HashResult, name: str, bucket: str | None) -> plan.ArchivePlan:
        """Compare with the catalog. A sync of this IceDepot can hold a big catalog for longer
        than SQLite waits, so a busy one is tried again for a while."""
        until = self._clock() + CATALOG_WAIT_SECONDS
        while True:
            try:
                with catalog.open_read_only() as archive_catalog:
                    planned_for = (
                        bucket
                        if bucket is not None
                        else local_bucket(archive_catalog.last_bucket())
                    )
                    return plan.build_plan(hashes, name, archive_catalog, planned_for)
            except catalog.CatalogBusy:
                if self._clock() >= until:
                    raise
            if self._stop.is_set():
                raise Stopped

    @staticmethod
    def _where(
        overview: OverviewProvider | None,
    ) -> tuple[str, str | None, bool, auth.Connection | None]:
        """(region, bucket, ready to upload, the signed-in connection) as far as can be known
        before the upload."""
        if overview is not None:
            result = overview()
            connection = result.connection
            if connection.state is auth.SignIn.READY and connection.bucket is not None:
                ready = not health.has_problem(result.results)
                return connection.region, connection.bucket, ready, connection
        return local_region(), None, False, None

    def _sync_first(self, connection: auth.Connection, bucket: str) -> None:
        """Sync the catalog before planning, as `icedepot archive` does. Never raises."""
        try:
            result = sync.sync(connection.client("s3"), bucket)
        except (sync.SyncError, BotoCoreError) as error:
            self._warn(
                f"The catalog was not synced with the bucket: {error}. "
                "The plan uses this computer's catalog."
            )
            return
        if result.action is sync.Action.BUSY:
            self._warn(result.summary())
            return
        self._set(synced=True)
        if result.action in (sync.Action.UP_TO_DATE, sync.Action.NOTHING):
            return  # nothing changed: nothing to say
        with self._lock:
            self._state.catalog_notes.append(result.summary())
            if result.kept is not None:
                self._state.catalog_notes.append(
                    f"The previous local catalog is kept as {result.kept}."
                )
        for line in result.warnings:
            self._warn(f"{line}.")

    # Upload.

    def go(self) -> None:
        """Forget an earlier ``stop``: from now on, a new one counts."""
        self._stop.clear()
        self._set(stop_requested=False)

    def upload(self, overview: OverviewProvider = status.overview, *, fresh: bool = True) -> None:
        """Carry out the plan after the checks. Ends in DONE, STOPPED or FAILED.

        Not ``fresh``: a ``stop`` since ``go`` counts, also one made before this call.
        """
        state = self.view()
        if not state.can_upload or state.plan is None or state.hashes is None:
            raise RuntimeError("upload() needs a plan not carried out yet: call prepare() first")
        if fresh:
            self.go()
        elif self._stop.is_set():
            self._set(phase=Phase.STOPPED)
            return
        self._set(
            phase=Phase.UPLOADING,
            error="",
            sign_in=None,
            problems=[],
            lock_device="",
            lock_left=False,
            done=0,
            done_bytes=0,
            last_file="",
        )
        try:
            self._upload(overview, state.plan, state.hashes)
        except (catalog.CatalogError, scanner.ScanError) as error:
            self._fail(str(error))
        finally:
            self._downloads_over()
            self.resume()

    def _checks(self, overview: OverviewProvider) -> tuple[Any, str, str] | None:
        """Sign-in, bucket health and the lock, as the command line checks them.

        Returns (S3 client, bucket, region), or None after failing the job with the reason.
        """
        result = overview()
        connection = result.connection
        if connection.state is not auth.SignIn.READY or connection.bucket is None:
            self._fail(
                connection.detail or "Not signed in through the IceDepot role.",
                sign_in=connection.state,
            )
            return None
        bucket = str(connection.bucket)
        if health.has_problem(result.results):
            self._fail(
                f"The bucket {bucket} has a problem. Fix it before archiving.",
                problems=[r for r in result.results if r.status is health.Status.PROBLEM],
            )
            return None
        s3 = connection.client("s3")
        try:
            marker.check(s3, bucket)
        except marker.MarkerError as error:
            self._lock_failed(error)
            return None
        self._set(bucket=bucket, region=connection.region, ready=True)
        return s3, bucket, connection.region

    def _lock_failed(self, error: marker.MarkerError) -> None:
        device = ""
        if isinstance(error, marker.LockBusy) and error.lock is not None:
            device = error.lock.device
        self._fail(f"{error}. Nothing was uploaded.", lock_device=device)

    def _upload(
        self, overview: OverviewProvider, archive_plan: plan.ArchivePlan, hashes: scanner.HashResult
    ) -> None:
        checked = self._checks(overview)
        if checked is None:
            return
        s3, bucket, region = checked
        with catalog.open_read_only() as archive_catalog:
            fits = archive.plan_fits(archive_plan, bucket, archive_catalog)
        if not fits:
            self._fail(str(archive.WrongBucket(archive_plan.bucket, bucket)))
            return
        try:
            held = marker.acquire(s3, bucket)
        except marker.MarkerError as error:
            self._lock_failed(error)
            return
        self._held = held
        self._set(took_over=held.took_over)

        def progress(done: archive.FileResult) -> None:
            with self._lock:
                self._state.done += 1
                if done.outcome in (archive.Outcome.UPLOADED, archive.Outcome.FOUND):
                    self._state.done_bytes += done.size
                self._state.last_file = done.rel_path
                self._downloads.pop(done.rel_path, None)
                self._sent_before = self.pacer.sent

        saved: snapshot.Saved | None = None
        interrupted = False
        with self._lock:
            self._worked, self._since = 0.0, self._clock()
            self._sent_before = self.pacer.sent
        try:
            with self._awake(), held.keep_alive():
                self._readme(s3, bucket, region)
                with catalog.open_catalog() as archive_catalog:
                    result = archive.carry_out(
                        archive_plan,
                        s3,
                        bucket,
                        archive_catalog,
                        source=Path(os.path.abspath(self._state.folder)),
                        part_size=self._part_size,
                        progress=progress,
                        stop=lambda: self._stop.is_set() or held.lost,
                        previews=self.previews,
                        pacer=self.pacer,
                    )
                interrupted = result.interrupted
                if interrupted and held.lost:
                    self._warn(marker.LOST_LOCK)
                for line in archive.recovered_lines(result.recovered):
                    self._warn(line)
                self._set(result=result, phase=Phase.FINISHING)
                self._report(hashes, bucket)
                saved = self._snapshot(s3, bucket, held)
        finally:
            self._release(held, saved, bucket)
        self._set(phase=Phase.STOPPED if interrupted else Phase.DONE)

    def _readme(self, s3: Any, bucket: str, region: str) -> None:
        try:
            self._set(readme_outcome=readme.ensure(s3, bucket, region))
        except readme.ReadmeError as error:
            self._warn(f"Bucket README not written: {error}. It is tried again next time.")

    def _report(self, hashes: scanner.HashResult, bucket: str) -> None:
        state = self._state
        hashed = {item.file.rel_path: item for item in hashes.hashed}
        try:
            listing = scanner.scan(state.folder, self._rules, names=self.names)
            with catalog.open_catalog() as archive_catalog:
                result = report.build(listing, state.into, archive_catalog, bucket, hashed=hashed)
                report.record_confirmations(result, archive_catalog)
        except (catalog.CatalogError, scanner.ScanError) as error:
            self._warn(
                f"The safe-to-delete report could not be made: {error} "
                "Run `icedepot report` on the folder later."
            )
            return
        self._set(report=result)

    def report_now(self) -> report.Report | None:
        """The safe-to-delete report made again, from the folder and the catalog as they are now:
        files may have changed, or left the archive, since the upload. Reads no file. None when
        no upload made a report. Raises ScanError or CatalogError."""
        state = self.view()
        if state.report is None:
            return None
        listing = scanner.scan(state.folder, self._rules, names=self.names)
        # What the run read of a file counts as long as its size and date are the same: a file
        # edited with its date kept, and not archived since, is not the archived one. The files
        # changed after that are matched to the catalog alone.
        now = {item.rel_path: (item.size, item.mtime_ns) for item in listing.files}
        hashed = {
            item.file.rel_path: item
            for item in (state.hashes.hashed if state.hashes is not None else [])
            if now.get(item.file.rel_path) == (item.size, item.mtime_ns)
        }
        with catalog.open_read_only() as archive_catalog:
            return report.build(
                listing, state.into, archive_catalog, state.report.bucket, hashed=hashed
            )

    def _snapshot(self, s3: Any, bucket: str, held: marker.Held) -> snapshot.Saved | None:
        """Save the snapshot under the lock, merging first when another computer saved one."""
        try:
            settled = sync.save_under_lock(s3, bucket, held)
        except sync.LockLost as error:
            self._warn(f"{str(error)[:1].upper()}{str(error)[1:]}.")
            return None
        except (sync.SyncError, BotoCoreError) as error:
            problem = sync.snapshot_problem(error) if isinstance(error, sync.SyncError) else error
            self._warn(f"Catalog snapshot not saved: {problem}. Run `icedepot snapshot` later.")
            return None
        if settled.merged is not None:
            with self._lock:
                self._state.catalog_notes.extend(sync.merge_lines(settled.merged))
        saved = settled.saved
        if saved.removal_error:
            self._warn(f"Older snapshots not all removed: {saved.removal_error}.")
        self._set(saved=saved)
        return saved

    def give_lock_back(self) -> None:
        """Release the archive lock in the middle of an upload, when the program is about to end
        and cannot wait. What was archived stays; the next run finishes the records."""
        held = self._held
        if held is not None:
            with suppress(marker.MarkerError):
                held.release()

    def _release(self, held: marker.Held, saved: snapshot.Saved | None, bucket: str) -> None:
        if held.renew_error:
            self._warn(f"The archive lock could not always be renewed: {held.renew_error}.")
        try:
            released = held.release(catalog_info(held, saved))
            self._held = None
            if released:
                sync.note_released(bucket, held, saved)
        except marker.MarkerError as error:
            minutes = int(marker.LOCK_DURATION.total_seconds() // 60)
            self._warn(
                f"Archive lock not released: {error}. It clears by itself within {minutes} minutes."
            )
            self._set(lock_left=True)
            return
        if not released:
            self._warn(
                "The archive lock was taken over or removed while this run worked. "
                "It was left as it is."
            )


def format_size(size: int) -> str:
    """Decimal units, as AWS bills them: 1 GB = 10^9 bytes."""
    value = float(size)
    for unit in ("bytes", "KB", "MB", "GB"):
        if value < 1000:
            if unit == "bytes":
                return f"{size} byte" if size == 1 else f"{size} bytes"
            return f"{value:.1f} {unit}"
        value /= 1000
    return f"{value:.1f} TB"
