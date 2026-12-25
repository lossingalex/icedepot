# SPDX-License-Identifier: Apache-2.0
"""Catalog sync between computers (SPEC 8.1).

Each computer keeps its own local catalog, which can hold records of several buckets. A
bucket's snapshots hold that bucket's records only (``Catalog.bucket_copy``), and a sync only
ever replaces the local records of the bucket it syncs. ``icedepot.json`` in the bucket names
the newest catalog snapshot and its generation. Each computer remembers, per bucket, the
snapshot its catalog last matched and the SHA-256 of its part for that bucket at that moment
(``catalog-sync.json`` in the app data folder, no secrets). A sync compares both sides:

- nothing changed: up to date;
- only the bucket changed: download its snapshot (no lock needed, reading only);
- only the local catalog changed: save a snapshot under the archive lock;
- both changed: under the lock, rebuild from the local catalog plus the bucket's manifests,
  keep a copy of the old local catalog, and save the result as a new snapshot.

A run that saves a snapshot under the lock (an archive, ``icedepot snapshot``) does the same
check first with ``save_under_lock``: when another computer saved a newer catalog since this
one last synced, it merges before saving, so neither computer's batches are dropped.

Before a snapshot is saved, the records of archive runs that were cut off are finished: their
manifest is written, so that every computer learns what they archived.

Nothing under ``data/`` is written or deleted, a manifest is never changed or deleted, and no
local file is touched besides the catalog, its kept copy and ``catalog-sync.json``.
"""

from __future__ import annotations

import enum
import hashlib
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from icedepot.core import (
    archive,
    catalog,
    config,
    deletions,
    marker,
    moves,
    rebuild,
    snapshot,
    storage,
)

STATE_FILE = "catalog-sync.json"
STATE_KIND = "catalog sync record"

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class SyncError(Exception):
    """The sync could not be done. The message says why; the local catalog is unchanged
    unless the message says otherwise."""


class NewerRecords(SyncError):
    """The bucket holds records that only a newer IceDepot can read."""


class LockLost(SyncError):
    """The archive lock was taken over or removed: no snapshot was saved."""


class Action(enum.Enum):
    UP_TO_DATE = "up to date"
    NOTHING = "nothing to sync"  # no catalog on either side
    DOWNLOADED = "downloaded"
    UPLOADED = "uploaded"
    MERGED = "merged"
    BUSY = "left for later"  # local changes, and another computer holds the lock


def _at(text: str) -> str:
    return f"at {marker.local_time(text)}"


@dataclass(frozen=True)
class Record:
    """What the local catalog last matched in one bucket."""

    generation: int
    snapshot: str
    sha256: str
    synced_at: str


@dataclass
class SyncResult:
    action: Action
    bucket: str
    # The snapshot downloaded or saved, and its generation and the computer that saved it.
    snapshot: str | None = None
    generation: int | None = None
    device: str = ""
    saved_at: str = ""
    lock: marker.Lock | None = None  # the other computer's lock, when BUSY
    kept: Path | None = None  # copy of the old local catalog, when MERGED
    objects: int = 0  # objects in the local catalog afterwards
    added: int = 0  # objects added by a merge (from manifests and recovered)
    moved: int = 0  # files shown elsewhere after following move records that were missing
    finished: archive.Recovered = field(default_factory=archive.Recovered)  # runs cut off
    missing: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def summary(self, when: Callable[[str], str] = _at) -> str:
        """One plain line on what the sync did. ``when`` puts the time of a saved catalog in
        words, with its "at" or "on"."""
        lines = [self._summary(when)]
        if self.moved:
            files = "1 moved file is" if self.moved == 1 else f"{self.moved} moved files are"
            lines.append(f"{files} back in the folder you chose.")
        return " ".join([*lines, *archive.recovered_lines(self.finished)])

    def _summary(self, when: Callable[[str], str]) -> str:
        if self.action is Action.UP_TO_DATE:
            return "Catalog up to date with the bucket."
        if self.action is Action.NOTHING:
            return "No catalog in the bucket or on this computer yet: nothing to sync."
        if self.action is Action.DOWNLOADED:
            who = f" by {self.device}" if self.device else ""
            since = f" {when(self.saved_at)}" if self.saved_at else ""
            saved = f" saved{who}{since}" if who or since else ""
            return f"Downloaded the catalog{saved} ({_count(self.objects)})."
        if self.action is Action.UPLOADED:
            return f"Uploaded this computer's catalog to the bucket ({_count(self.objects)})."
        if self.action is Action.MERGED:
            return (
                "This computer and the bucket both had changes: merged them "
                f"({_count(self.added)} added from the bucket, {_count(self.objects)} in all)."
            )
        holder = self.lock.device if self.lock else "another computer"
        return (
            f"Left for later: the archive is in use by {holder}. "
            "The next sync brings this computer's catalog and the bucket's together."
        )


def _count(number: int) -> str:
    return f"{number} object" if number == 1 else f"{number} objects"


# The sync record


def state_path(folder: Path | None = None) -> Path:
    return (folder or config.data_dir()) / STATE_FILE


def load_records(folder: Path | None = None) -> dict[str, Record]:
    """Every bucket's record. A missing or unreadable file, or a bad entry, counts as none."""
    path = state_path(folder)
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    if not isinstance(document, dict) or document.get("icedepot") != STATE_KIND:
        return {}
    buckets = document.get("buckets")
    if not isinstance(buckets, dict):
        return {}
    records: dict[str, Record] = {}
    for bucket, entry in buckets.items():
        record = _record(entry)
        if isinstance(bucket, str) and record is not None:
            records[bucket] = record
    return records


def staleness_line(
    bucket: str | None,
    folder: Path | None = None,
    when: Callable[[str], str] = _at,
) -> str:
    """When this computer's catalog last matched ``bucket``, and what that can mean. ``when``
    puts the time in words, with its "at" or "on"."""
    if not bucket:
        return "No bucket is known on this computer yet, so its catalog was never synced."
    record = load_records(folder).get(bucket)
    if record is None:
        known = f"This computer's catalog has never been synced with the bucket {bucket}."
    else:
        known = (
            f"This computer's catalog last matched the bucket {bucket} {when(record.synced_at)}."
        )
    return (
        f"{known} A file deleted from the archive on another computer since then may still be "
        "listed as safe to delete."
    )


def _record(entry: object) -> Record | None:
    if not isinstance(entry, dict):
        return None
    generation = entry.get("generation")
    texts = [entry.get(name) for name in ("snapshot", "sha256", "synced_at")]
    if not isinstance(generation, int) or isinstance(generation, bool) or generation < 0:
        return None
    if not all(isinstance(text, str) and text for text in texts):
        return None
    snap, digest, synced_at = (str(text) for text in texts)
    if not snapshot.is_snapshot_key(snap):
        return None
    return Record(generation, snap, digest, synced_at)


def save_record(bucket: str, record: Record, folder: Path | None = None) -> None:
    """Write the record for ``bucket``, keeping the others. Raises SyncError."""
    records = load_records(folder)
    records[bucket] = record
    document = {
        "icedepot": STATE_KIND,
        "buckets": {name: vars(entry) for name, entry in sorted(records.items())},
    }
    path = state_path(folder)
    # Written in place (no file is renamed, safety rule 2). A file cut short by a crash is
    # unreadable, which only makes the next sync merge instead of reporting up to date.
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    except OSError as error:
        raise SyncError(f"{path} cannot be written: {error.strerror or error}") from None


def catalog_digest(cat: catalog.Catalog, bucket: str) -> str:
    """The SHA-256 of the catalog's part for ``bucket``: what a snapshot of it holds."""
    return hashlib.sha256(cat.bucket_image(bucket)).hexdigest()


def _local_digest(folder: Path | None, bucket: str) -> tuple[str, bool]:
    """The SHA-256 of the local catalog's part for ``bucket``, and whether that part is empty.

    Opened for writing, so an older catalog is upgraded on disk first. With no catalog file
    yet, none is made: ("", True).
    """
    if not catalog.catalog_path(folder).exists():
        return "", True
    with catalog.open_catalog(folder) as local:
        return catalog_digest(local, bucket), not local.holds_bucket(bucket)


# Recording a snapshot this computer saved


def catalog_info(held: marker.Held, saved: snapshot.Saved | None) -> marker.CatalogInfo | None:
    """The catalog block for icedepot.json after a snapshot, or None to keep the current one."""
    if saved is None:
        return None
    current = held.marker.catalog
    if saved.unchanged and current is not None and current.snapshot == saved.key:
        return None
    generation = saved.generation if saved.generation is not None else held.marker.generation
    saved_at = datetime.fromisoformat(snapshot.Snapshot(saved.key, 0).saved_at)
    return marker.CatalogInfo(generation, saved.key, held.lock.device, marker.format_time(saved_at))


def note_released(
    bucket: str,
    held: marker.Held,
    saved: snapshot.Saved | None,
    *,
    folder: Path | None = None,
    clock: Clock = _utc_now,
) -> bool:
    """After a lock was released: record the snapshot when ``icedepot.json`` names it.

    Returns whether a record was written. Never raises: a record that cannot be written only
    makes the next sync merge instead of reporting up to date.
    """
    current = held.marker.catalog
    if saved is None or saved.sha256 is None or current is None or held.lost:
        return False
    if current.snapshot != saved.key:
        return False
    record = Record(current.generation, saved.key, saved.sha256, marker.format_time(clock()))
    try:
        save_record(bucket, record, folder)
    except SyncError:
        return False
    return True


# The bucket's side


def bucket_catalog(s3: Any, bucket: str, found: marker.Found) -> marker.CatalogInfo | None:
    """The catalog the marker names, or the newest snapshot when it names none.

    Raises SyncError when the snapshots cannot be listed.
    """
    if found.marker.catalog is not None:
        return found.marker.catalog
    try:
        newest = snapshot.newest(s3, bucket)
    except snapshot.SnapshotError as error:
        raise SyncError(str(error)) from None
    if newest is None:
        return None
    snap, generation = newest
    saved_at = datetime.fromisoformat(snap.saved_at)
    return marker.CatalogInfo(generation or 0, snap.key, "", marker.format_time(saved_at))


def _same(record: Record | None, info: marker.CatalogInfo) -> bool:
    return (
        record is not None
        and record.snapshot == info.snapshot
        and record.generation == info.generation
    )


def settle(
    s3: Any,
    bucket: str,
    held: marker.Held,
    cat: catalog.Catalog,
    *,
    folder: Path | None = None,
    clock: Clock = _utc_now,
) -> bool:
    """Under the archive lock, make sure that the local catalog ``cat`` knows every place that a
    computer recorded in the bucket: for work that cannot be undone.

    False when another computer saved a catalog that this one has not taken over yet: sync
    first. An archive run whose computer stopped before it saved its catalog is taken in from
    its manifest, a run of this computer that was cut off gets its manifest, and moves are
    followed. Raises SyncError when the bucket does not say, and NewerRecords when this IceDepot
    is too old to know.
    """
    info = bucket_catalog(s3, bucket, marker.Found(held.marker, None))
    if info is not None and not _same(load_records(folder).get(bucket), info):
        return False
    try:
        if rebuild.unknown_runs(s3, bucket, cat) or _missed_delete(s3, bucket, info):
            _merge(s3, bucket, folder, clock)
            if rebuild.unknown_runs(s3, bucket, cat):
                raise SyncError("an archive run recorded in the bucket could not be taken in")
        _written(archive.finish_unfinished(s3, bucket, cat, remind=True))
        followed = moves.catch_up(s3, bucket, cat)
    except (rebuild.RebuildError, catalog.CatalogError) as error:
        raise SyncError(str(error)) from None
    if followed.newer:
        raise NewerRecords("files were moved with a newer IceDepot: update this one")
    if followed.incomplete:
        raise SyncError("; ".join(followed.problems))
    return True


# Files that an interrupted delete left recorded as missing

LOOK_AGAIN = 200  # at most: a delete leaves 100. An audit lists more


def _still_there(s3: Any, bucket: str, folder: Path | None) -> list[int]:
    """The ids of files recorded missing that the bucket holds, unchanged. A delete records its
    files missing first, so one that lost the network leaves some that were not deleted.
    Raises CatalogError. A file that S3 does not answer for stays as it is."""
    if not catalog.catalog_path(folder).exists():
        return []
    with catalog.open_catalog(folder) as local:
        rows = local.query(
            "SELECT id, key, size, sha256 FROM objects WHERE bucket = ? AND status = ? LIMIT ?",
            (bucket, catalog.STATUS_MISSING, LOOK_AGAIN + 1),
        )
    if not rows or len(rows) > LOOK_AGAIN:
        return []

    def there(row: Any) -> bool:
        try:
            stored = storage.head(s3, bucket, row[1])
        except storage.StorageError:
            return False
        return stored is not None and (stored.size, stored.sha256) == (row[2], row[3])

    with ThreadPoolExecutor(10) as pool:
        return [
            int(row[0]) for row, found in zip(rows, pool.map(there, rows), strict=True) if found
        ]


def _show_again(s3: Any, bucket: str, folder: Path | None) -> None:
    """Under the lock, so that no delete is at work: record those files as archived again."""
    try:
        found = _still_there(s3, bucket, folder)
        if found:
            with catalog.open_catalog(folder) as local:
                for object_id in found:
                    local.set_status(object_id, catalog.STATUS_VERIFIED)
    except catalog.CatalogError as error:
        raise SyncError(str(error)) from None


def _cut_off(bucket: str, folder: Path | None) -> bool:
    """Whether the local catalog holds an archive run that was cut off. An older IceDepot saved
    such catalogs in the bucket too, so it can be the same as the one there."""
    if not catalog.catalog_path(folder).exists():
        return False
    with catalog.open_catalog(folder) as local:
        return bool(local.unfinished_batches(bucket))


def _finish_runs(
    s3: Any, bucket: str, folder: Path | None, *, remind: bool = False
) -> archive.Recovered:
    """Under the lock, before a catalog is saved: write the manifests of archive runs that were
    cut off. Raises SyncError when one cannot be written. A merge on another computer would not
    know the paths of that run, and this computer would then take over its catalog."""
    try:
        with catalog.open_catalog(folder) as local:
            finished = archive.finish_unfinished(s3, bucket, local, remind=remind)
            return _written(finished, SNAPSHOT_NOT_SAVED)
    except catalog.CatalogError as error:
        raise SyncError(str(error)) from None


def _written(finished: archive.Recovered, prefix: str = "") -> archive.Recovered:
    if finished.errors:
        raise SyncError(
            f"{prefix}an archive run that ended early is not in the bucket's records "
            f"yet ({'; '.join(finished.errors)})"
        )
    return finished


# Deletes that another computer did not finish


def _recorded(s3: Any, bucket: str) -> tuple[int, str]:
    try:
        return deletions.recorded(s3, bucket)
    except (ClientError, BotoCoreError) as error:
        raise SyncError(
            f"the deletion records could not be listed ({deletions.reason(error)})"
        ) from None


def _missed_delete(s3: Any, bucket: str, info: marker.CatalogInfo | None) -> bool:
    """Whether the bucket has a deletion record that its catalog ``info`` does not take in: the
    delete is under way on another computer, or was cut off before it saved a catalog. The files
    can be gone already. Raises SyncError."""
    count, newest = _recorded(s3, bucket)
    if not count or info is None:
        return count > 0
    try:
        stored = s3.head_object(Bucket=bucket, Key=info.snapshot)
    except (ClientError, BotoCoreError) as error:
        if deletions.reason(error) in ("404", "NoSuchKey", "NotFound"):
            return True  # removed by hand: nothing says what it took in. A merge saves a new one
        raise SyncError(f"the catalog could not be read ({deletions.reason(error)})") from None
    known = snapshot.taken_in(stored)
    if known is None:  # saved by an older IceDepot: only S3's times tell
        return newest >= deletions.received(stored)
    return known != count


def missed_delete(s3: Any, bucket: str, held: marker.Held) -> bool:
    """The same, for a run that holds the lock and is about to write a record of its own."""
    return _missed_delete(s3, bucket, bucket_catalog(s3, bucket, marker.Found(held.marker, None)))


# The sync


def look(s3: Any, bucket: str, *, folder: Path | None = None) -> bool:
    """Whether nothing was deleted elsewhere since this computer's catalog last matched the
    bucket: a few small requests, whatever the size of the archive. Raises SyncError."""
    try:
        found = marker.load(s3, bucket)
    except marker.MarkerError as error:
        raise SyncError(str(error)) from None
    info = bucket_catalog(s3, bucket, found)
    return (
        info is not None
        and _same(load_records(folder).get(bucket), info)
        and not _missed_delete(s3, bucket, info)
    )


def sync(
    s3: Any,
    bucket: str,
    *,
    folder: Path | None = None,
    device: str | None = None,
    clock: Clock = _utc_now,
) -> SyncResult:
    """Bring the local catalog and the bucket's catalog together. Raises SyncError."""
    looked = clock()
    try:
        found = marker.load(s3, bucket)
    except marker.MarkerError as error:
        raise SyncError(str(error)) from None
    info = bucket_catalog(s3, bucket, found)
    try:
        digest, empty = _local_digest(folder, bucket)
        interrupted = _cut_off(bucket, folder) or bool(_still_there(s3, bucket, folder))
    except catalog.CatalogError as error:
        raise SyncError(str(error)) from None
    record = load_records(folder).get(bucket)
    differs = record is None or digest != record.sha256
    # An empty local catalog never counts as changed, so it is never sent over a full one: a
    # lost catalog is downloaded again.
    local_changed = differs and not empty

    if info is None:
        # No catalog in the bucket yet (or no longer): send this computer's, if it has one.
        if empty:
            return SyncResult(Action.NOTHING, bucket)
        return _under_lock(s3, bucket, None, record, folder, device, clock)
    level = not differs and _same(record, info)
    missed = _missed_delete(s3, bucket, info)
    if interrupted or (missed and (level or local_changed)):
        return _under_lock(s3, bucket, info, record, folder, device, clock)
    if level:
        followed = _follow_moves(s3, bucket, folder)
        if followed.changed:
            return _under_lock(s3, bucket, info, record, folder, device, clock, followed)
        _matched_again(bucket, record, folder, looked)
        return SyncResult(
            Action.UP_TO_DATE,
            bucket,
            warnings=_move_warnings(followed),
            snapshot=info.snapshot,
            generation=info.generation,
            device=info.device,
            saved_at=info.saved_at,
            objects=_objects(folder, bucket),
        )
    if not local_changed:
        result = _download(s3, bucket, info, digest, folder, clock)
        if missed:  # now merge: without that catalog, the details of the other runs would be lost
            record = load_records(folder).get(bucket)
            return _under_lock(s3, bucket, info, record, folder, device, clock)
        followed = _follow_moves(s3, bucket, folder)
        if not followed.changed:
            result.warnings += _move_warnings(followed)
            return result
        # The catalog of the bucket misses moves: send this one, so no computer loses them.
        record = load_records(folder).get(bucket)
        sent = _under_lock(s3, bucket, info, record, folder, device, clock, followed)
        result.moved = sent.moved
        result.warnings += sent.warnings
        if sent.action is not Action.BUSY:  # else the next sync sends it
            result.snapshot, result.generation = sent.snapshot, sent.generation
        return result
    return _under_lock(s3, bucket, info, record, folder, device, clock)


def _matched_again(
    bucket: str, record: Record | None, folder: Path | None, looked: datetime
) -> None:
    """Record that the catalog still matched the bucket at ``looked``. Never raises: an older time
    only makes the pages more careful."""
    with suppress(SyncError):
        if record is not None and load_records(folder).get(bucket) == record:
            again = replace(record, synced_at=marker.format_time(looked))
            save_record(bucket, again, folder)


def _follow_moves(s3: Any, bucket: str, folder: Path | None) -> moves.Followed:
    """Show the files where the bucket's move records say, when the catalog misses one."""
    try:
        with catalog.open_catalog(folder) as local:
            return moves.catch_up(s3, bucket, local)
    except catalog.CatalogError as error:
        raise SyncError(str(error)) from None


def _move_warnings(followed: moves.Followed) -> list[str]:
    return [f"Moved files, not all followed: {line}" for line in followed.problems]


def _objects(folder: Path | None, bucket: str) -> int:
    with catalog.open_read_only(folder) as local:
        return local.object_count(bucket)


CHANGED_MEANWHILE = "the local catalog changed while syncing; it was not replaced. Sync again"


def _unchanged(local: catalog.Catalog, digest: str, bucket: str) -> bool:
    """Whether the local part for ``bucket`` is still the one seen at the start ("": none)."""
    if not digest:
        return not local.holds_bucket(bucket)
    return catalog_digest(local, bucket) == digest


def dropped_warnings(dropped: list[str]) -> list[str]:
    """Warnings for thumbnail records left out because their key is not the standard one."""
    return [f"Thumbnail record with an unexpected key, not kept: {line}" for line in dropped]


def _download(
    s3: Any,
    bucket: str,
    info: marker.CatalogInfo,
    digest: str,
    folder: Path | None,
    clock: Clock,
) -> SyncResult:
    try:
        downloaded = snapshot.read(s3, bucket, info.snapshot)
    except snapshot.SnapshotError as error:
        raise SyncError(
            f"the bucket's catalog snapshot cannot be used ({error}). The local catalog was "
            "not changed. Run `icedepot rebuild-catalog` to build it from the bucket"
        ) from None
    with downloaded:
        try:
            with catalog.open_catalog(folder) as local:

                def check() -> None:
                    if not _unchanged(local, digest, bucket):
                        raise SyncError(CHANGED_MEANWHILE)

                digests: list[str] = []  # of what was downloaded, without a move made since
                dropped = local.replace_bucket(
                    downloaded, bucket, check, lambda: digests.append(catalog_digest(local, bucket))
                )
                objects = local.object_count(bucket)
        except catalog.CatalogError as error:
            raise SyncError(str(error)) from None
    save_record(
        bucket,
        Record(info.generation, info.snapshot, digests[0], marker.format_time(clock())),
        folder,
    )
    return SyncResult(
        Action.DOWNLOADED,
        bucket,
        snapshot=info.snapshot,
        generation=info.generation,
        device=info.device,
        saved_at=info.saved_at,
        objects=objects,
        warnings=dropped_warnings(dropped),
    )


def _under_lock(
    s3: Any,
    bucket: str,
    seen: marker.CatalogInfo | None,
    record: Record | None,
    folder: Path | None,
    device: str | None,
    clock: Clock,
    followed: moves.Followed | None = None,
) -> SyncResult:
    """Upload or merge: both write to the bucket, so both take the archive lock.

    ``followed`` is what following the move records just did, when that was the reason.
    """
    try:
        held = marker.acquire(s3, bucket, device=device, clock=clock)
    except marker.LockBusy as error:
        moved = followed.moved if followed else 0
        return SyncResult(Action.BUSY, bucket, lock=error.lock, moved=moved)
    except marker.MarkerError as error:
        raise SyncError(str(error)) from None
    saved: snapshot.Saved | None = None
    result: SyncResult
    try:
        with held.keep_alive():
            _show_again(s3, bucket, folder)
            # The bucket may have changed between the first look and taking the lock.
            info = bucket_catalog(s3, bucket, marker.Found(held.marker, None)) or seen
            other = info is not None and not _same(record, info)
            if other or _missed_delete(s3, bucket, info):
                result = _merge(s3, bucket, folder, clock)
            else:
                followed = followed or _follow_moves(s3, bucket, folder)
                result = SyncResult(
                    Action.UPLOADED,
                    bucket,
                    moved=followed.moved,
                    warnings=_move_warnings(followed),
                )
            # After a merge: a path of a file deleted meanwhile must not get into a manifest.
            result.finished = _finish_runs(s3, bucket, folder, remind=True)
            saved = _save(s3, bucket, folder, held.marker.generation)
    finally:
        try:
            released = held.release(catalog_info(held, saved))
        except marker.MarkerError as error:
            released = False
            release_error = str(error)
        else:
            release_error = ""
    if held.renew_error:
        result.warnings.append(f"The archive lock could not always be renewed: {held.renew_error}")
    if release_error:
        result.warnings.append(
            f"The archive lock was not released ({release_error}). It clears by itself within "
            f"{int(marker.LOCK_DURATION.total_seconds() // 60)} minutes, or run `icedepot unlock`"
        )
    elif not released:
        result.warnings.append(
            "The archive lock was taken over or removed from another computer meanwhile; "
            "the next sync checks again"
        )
    elif not note_released(bucket, held, saved, folder=folder, clock=clock):
        result.warnings.append("The sync record could not be written; the next sync checks again")
    if saved is None:  # pragma: no cover - _save raises when it saves nothing
        raise SyncError("the catalog snapshot was not saved")
    if saved.removal_error:
        result.warnings.append(f"Older snapshots not all removed: {saved.removal_error}")
    result.snapshot = saved.key
    result.generation = held.marker.generation if released else saved.generation
    result.device = held.lock.device
    result.objects = _objects(folder, bucket)
    return result


def _save(s3: Any, bucket: str, folder: Path | None, generation_after: int) -> snapshot.Saved:
    """Under the lock, once the catalog takes in every deletion record of the bucket."""
    try:
        with catalog.open_read_only(folder) as local:
            return snapshot.save(
                s3,
                bucket,
                local,
                generation_after=generation_after,
                deleted=_recorded(s3, bucket)[0],
            )
    except (catalog.CatalogError, snapshot.SnapshotError) as error:
        raise SyncError(f"{SNAPSHOT_NOT_SAVED}{error}") from None


def _merge(s3: Any, bucket: str, folder: Path | None, clock: Clock) -> SyncResult:
    """Rebuild from the local part for ``bucket`` plus the bucket, keep a copy of the local
    catalog, then replace the local records of ``bucket`` with the result."""
    try:
        with catalog.open_read_only(folder) as local:
            before = catalog_digest(local, bucket)
            base = local.bucket_copy(bucket)
            count_before = local.object_count(bucket)
    except catalog.CatalogError as error:
        raise SyncError(str(error)) from None
    try:
        rebuilt = rebuild.rebuild(s3, bucket, base=base, base_name="the local catalog")
    except rebuild.RebuildError as error:
        base.close()
        raise SyncError(f"{error} The local catalog was not changed") from None
    with rebuilt.catalog as merged:
        try:
            with catalog.open_catalog(folder) as local:

                def check() -> None:
                    if catalog_digest(local, bucket) != before:
                        raise SyncError(CHANGED_MEANWHILE)

                check()
                kept = _keep_copy(local, clock)
                dropped = local.replace_bucket(merged, bucket, check)
                objects = local.object_count(bucket)
        except catalog.CatalogError as error:
            raise SyncError(str(error)) from None
    result = SyncResult(Action.MERGED, bucket, kept=kept, objects=objects)
    result.added = max(0, objects - count_before)
    result.missing = list(rebuilt.missing)
    result.warnings += [f"Could not be read, skipped: {line}" for line in rebuilt.problems]
    result.warnings += [
        f"In data/ without IceDepot metadata, not recorded: {key}" for key in rebuilt.unrecoverable
    ]
    result.warnings += dropped_warnings(dropped)
    return result


def _keep_copy(local: catalog.Catalog, clock: Clock) -> Path | None:
    if local.path is None:  # pragma: no cover - open_catalog always has a file
        return None
    moment = clock().astimezone(UTC)
    keep = local.path.parent / f"catalog-before-sync-{moment:%Y%m%dT%H%M%SZ}.sqlite"
    number = 2
    while keep.exists():
        keep = local.path.parent / f"catalog-before-sync-{moment:%Y%m%dT%H%M%SZ}-{number}.sqlite"
        number += 1
    local.copy_to(keep)
    return keep


# Snapshots saved by a run that holds the lock


LOCK_LOST = (
    "the archive lock was taken over or removed while this run worked, so no catalog "
    "snapshot was saved. The next sync brings the catalogs together"
)


@dataclass
class Settled:
    """What ``save_under_lock`` did: the snapshot, and the merge done first, if any."""

    saved: snapshot.Saved
    merged: SyncResult | None = None


def save_under_lock(
    s3: Any,
    bucket: str,
    held: marker.Held,
    *,
    folder: Path | None = None,
    clock: Clock = _utc_now,
    deleting: bool = False,
) -> Settled:
    """Save the catalog snapshot of a run that holds the archive lock. Raises SyncError.

    When the bucket's catalog is not the one this computer last matched (another computer
    saved one since), merge first, as a sync does when both sides changed, so the snapshot
    keeps that computer's batches. Raises LockLost, saving nothing, when the lock is no longer
    this run's. The caller releases the lock and records the snapshot (``catalog_info``,
    ``note_released``).
    """
    found = _still_held(s3, bucket, held)
    info = bucket_catalog(s3, bucket, marker.Found(found, None))
    merged: SyncResult | None = None
    # The records of a run that deletes are its own: ``settle`` took the others in.
    other = info is not None and not _same(load_records(folder).get(bucket), info)
    if other or (not deleting and _missed_delete(s3, bucket, info)):
        merged = _merge(s3, bucket, folder, clock)
        found = _still_held(s3, bucket, held)  # a merge reads the whole bucket: look again
    _finish_runs(s3, bucket, folder)
    saved = _save(s3, bucket, folder, max(found.generation, held.marker.generation))
    return Settled(saved, merged)


def _still_held(s3: Any, bucket: str, held: marker.Held) -> marker.Marker:
    """The marker in the bucket, after checking the lock in it is still this run's."""
    if held.lost:
        raise LockLost(LOCK_LOST)
    try:
        found = marker.load(s3, bucket)
    except marker.MarkerError as error:
        raise SyncError(f"{SNAPSHOT_NOT_SAVED}{error}") from None
    current = found.marker.lock
    if current is None or current.id != held.lock.id:
        raise LockLost(LOCK_LOST)
    return found.marker


SNAPSHOT_NOT_SAVED = "the catalog snapshot was not saved: "


def snapshot_problem(error: SyncError) -> str:
    """Why a snapshot was not saved, without repeating that it was not saved."""
    text = str(error)
    return text.removeprefix(SNAPSHOT_NOT_SAVED)


def merge_lines(result: SyncResult) -> list[str]:
    """Plain lines on a merge done before a snapshot, for the terminal or the page."""
    lines = [
        "Another computer saved a newer catalog in the bucket since this one last synced: "
        f"merged it first ({_count(result.added)} added from the bucket, "
        f"{_count(result.objects)} in all)."
    ]
    if result.kept is not None:
        lines.append(f"The previous local catalog is kept as {result.kept}.")
    if result.missing:
        lines.append(
            "Recorded as archived but no longer in the bucket, marked missing: "
            + ", ".join(result.missing)
            + "."
        )
    lines += [f"{line}." for line in result.warnings]
    return lines
