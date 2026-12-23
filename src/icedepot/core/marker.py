# SPDX-License-Identifier: Apache-2.0
"""``icedepot.json`` at the bucket root: layout version, catalog generation, write lock (SPEC 8.1).

One writer at a time: a command that changes the archive takes the lock first, with an S3
conditional write on the version of the file it read, so two computers can never both take
it. The lock lasts 15 minutes and is renewed every 5 minutes while the command runs, so it
clears by itself after a computer stops. It is released by writing the file again, never by
deleting it.
"""

from __future__ import annotations

import json
import logging
import platform
import re
import secrets
import threading
import weakref
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta, tzinfo
from importlib import metadata as package_metadata
from typing import Any

from icedepot.core import bucket_files, storage

log = logging.getLogger(__name__)

KIND = "bucket marker"
LAYOUT_VERSION = int(storage.LAYOUT_VERSION)
LOCK_DURATION = timedelta(minutes=15)
RENEW_EVERY = timedelta(minutes=5)
CONTENT_TYPE = "application/json"
TRIES = 3
UNKNOWN_DEVICE = "unknown computer"

_TIME = "%Y-%m-%dT%H:%M:%SZ"
_DEVICE_CHARS = re.compile(r"[^A-Za-z0-9 ._-]")

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class MarkerError(Exception):
    """``icedepot.json`` could not be read, written or used. The message says why."""


class Unreadable(MarkerError):
    """The file is there but is not an IceDepot marker IceDepot can read."""

    def __init__(self, reason: str, etag: str) -> None:
        super().__init__(
            f"{bucket_files.MARKER_KEY} in the bucket cannot be read ({reason}). "
            "Run `icedepot unlock` to replace it with a new one"
        )
        self.etag = etag
        self.reason = reason


class NewerLayout(MarkerError):
    """The bucket was set up by a newer IceDepot: nothing may be written to it."""

    def __init__(self, version: int) -> None:
        super().__init__(
            f"this bucket uses layout version {version}, made by a newer IceDepot "
            f"(this one knows version {LAYOUT_VERSION}). Update IceDepot first"
        )
        self.version = version


class LockChanged(MarkerError):
    """The lock in the bucket is not the one the person agreed to remove, so it stays."""

    def __init__(self, lock: Lock, renewed: bool) -> None:
        if renewed:
            text = (
                f"{lock.device} renewed its archive lock meanwhile, so IceDepot is still "
                "working there. The lock was not removed"
            )
        else:
            text = (
                f"another run on {lock.device} took the archive lock meanwhile. "
                "Its lock was not removed"
            )
        super().__init__(text)
        self.lock = lock
        self.renewed = renewed


class LockInUse(MarkerError):
    """The lock belongs to work this very process is doing."""

    def __init__(self) -> None:
        super().__init__("this IceDepot holds the archive lock for its own work")


class LockBusy(MarkerError):
    """Another run holds the lock."""

    def __init__(self, lock: Lock | None) -> None:
        if lock is None:
            text = "another computer changed the archive lock at the same time; try again"
        else:
            text = (
                f"the archive is in use by {lock.device} (since {local_time(lock.since)}, "
                f"until {local_time(lock.expires)} unless it is renewed)"
            )
        super().__init__(text)
        self.lock = lock


def format_time(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime(_TIME)


def local_time(text: str, zone: tzinfo | None = None) -> str:
    """An ISO time in UTC as ``2026-12-23 21:35`` in this computer's time zone, for the terminal
    and for messages that are kept, where "today" would not stay true."""
    try:
        return f"{datetime.fromisoformat(text).astimezone(zone):%Y-%m-%d %H:%M}"
    except (OverflowError, ValueError):
        return "an unknown time"


def parse_time(value: object) -> datetime:
    try:
        return datetime.strptime(f"{value}+0000", _TIME + "%z")
    except (TypeError, ValueError):
        raise ValueError(f"{value!r} is not a UTC time such as 2026-12-17T14:00:00Z") from None


_LOCK_ID = re.compile(r"[A-Za-z0-9]{1,64}", re.ASCII)


def plain_name(text: str) -> str:
    """A computer's name kept to at most 63 plain characters, or ``unknown computer``."""
    return _DEVICE_CHARS.sub("", text).strip()[:63].strip() or UNKNOWN_DEVICE


def device_name(node: str | None = None) -> str:
    """This computer's network name, as plain text."""
    return plain_name(platform.node() if node is None else node)


def _app_version() -> str:
    try:
        return f"IceDepot {package_metadata.version('icedepot')}"
    except package_metadata.PackageNotFoundError:  # pragma: no cover - always installed
        return "IceDepot"


@dataclass(frozen=True)
class CatalogInfo:
    """The newest catalog snapshot: its generation, key, the device that saved it, and when."""

    generation: int
    snapshot: str
    device: str
    saved_at: str


@dataclass(frozen=True)
class Lock:
    id: str
    device: str
    since: str
    expires: str

    def expired(self, now: datetime) -> bool:
        return parse_time(self.expires) <= now

    @property
    def renewed(self) -> str:
        """When its run last wrote it: a run at work renews it every 5 minutes."""
        return format_time(parse_time(self.expires) - LOCK_DURATION)


@dataclass(frozen=True)
class Marker:
    layout_version: int = LAYOUT_VERSION
    catalog: CatalogInfo | None = None
    lock: Lock | None = None
    updated_by: str = ""

    @property
    def generation(self) -> int:
        return self.catalog.generation if self.catalog else 0

    def to_bytes(self) -> bytes:
        document = {
            "icedepot": KIND,
            "layout_version": self.layout_version,
            "catalog": None if self.catalog is None else vars(self.catalog),
            "lock": None if self.lock is None else vars(self.lock),
            "updated_by": _app_version(),
        }
        return (json.dumps(document, indent=2, ensure_ascii=True) + "\n").encode("ascii")


def _text(block: dict[str, Any], name: str) -> str:
    value = block.get(name)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} is missing")
    return value


def parse(data: bytes, etag: str = "") -> Marker:
    """Read the file. Raises Unreadable or NewerLayout."""
    try:
        document = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise Unreadable("not valid JSON", etag) from None
    if not isinstance(document, dict) or document.get("icedepot") != KIND:
        raise Unreadable("not an IceDepot bucket marker", etag)
    version = document.get("layout_version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise Unreadable("no layout version", etag)
    if version > LAYOUT_VERSION:
        raise NewerLayout(version)
    try:
        catalog = _catalog(document.get("catalog"))
        lock = _lock(document.get("lock"))
    except ValueError as error:
        raise Unreadable(str(error), etag) from None
    updated_by = document.get("updated_by")
    return Marker(version, catalog, lock, updated_by if isinstance(updated_by, str) else "")


def _catalog(block: object) -> CatalogInfo | None:
    if block is None:
        return None
    if not isinstance(block, dict):
        raise ValueError("catalog is not an object")
    generation = block.get("generation")
    if not isinstance(generation, int) or isinstance(generation, bool) or generation < 0:
        raise ValueError("catalog generation is not a whole number")
    saved_at = _text(block, "saved_at")
    parse_time(saved_at)
    device = plain_name(_text(block, "device"))
    return CatalogInfo(generation, _text(block, "snapshot"), device, saved_at)


def _lock(block: object) -> Lock | None:
    if block is None:
        return None
    if not isinstance(block, dict):
        raise ValueError("lock is not an object")
    # Whoever can write to the bucket chose this name, and it is printed in terminals.
    device = plain_name(_text(block, "device"))
    number = _text(block, "id")
    if not _LOCK_ID.fullmatch(number):
        raise ValueError("lock id is not one IceDepot makes")
    lock = Lock(number, device, _text(block, "since"), _text(block, "expires"))
    parse_time(lock.since)
    parse_time(lock.expires)
    return lock


@dataclass(frozen=True)
class Found:
    """The marker as read, and the ETag to replace it (None: there is no file yet)."""

    marker: Marker
    etag: str | None


def _translate(error: bucket_files.BucketFileError) -> MarkerError:
    return MarkerError(str(error))


def load(s3: Any, bucket: str) -> Found:
    """Read ``icedepot.json``; an empty marker when there is none. Raises MarkerError."""
    try:
        found = bucket_files.read(s3, bucket, bucket_files.MARKER_KEY)
    except bucket_files.BucketFileError as error:
        raise _translate(error) from None
    if found is None:
        return Found(Marker(), None)
    return Found(parse(found.body, found.etag), found.etag)


def _write(s3: Any, bucket: str, marker: Marker, etag: str | None) -> str:
    """Raises bucket_files.Conflict or MarkerError."""
    try:
        return bucket_files.write(
            s3,
            bucket,
            bucket_files.MARKER_KEY,
            marker.to_bytes(),
            content_type=CONTENT_TYPE,
            metadata={storage.META_SCHEMA: storage.LAYOUT_VERSION},
            replacing=etag,
        )
    except bucket_files.Conflict:
        raise
    except bucket_files.BucketFileError as error:
        raise _translate(error) from None


def check(s3: Any, bucket: str, *, now: datetime | None = None) -> Found:
    """A read-only look before a command starts work.

    Raises LockBusy when another run holds a lock that has not expired, Unreadable or
    NewerLayout when nothing may be written, MarkerError when the file cannot be read.
    """
    found = load(s3, bucket)
    lock = found.marker.lock
    if lock is not None and not lock.expired(now or _utc_now()):
        raise LockBusy(lock)
    return found


# The locks this process took, less those it could not give back: a lock that a failed release
# left in the bucket belongs to no work any more, and may be removed like any other.
_OURS: set[str] = set()


def is_ours(lock: Lock) -> bool:
    """Whether this process took the lock, for work it is doing or has just ended."""
    return lock.id in _OURS


class _AtWork:
    """The locks this process holds now, and those it is just asking the bucket for."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._held: weakref.WeakSet[Held] = weakref.WeakSet()  # work that is gone needs no lock
        self._taking = 0

    @contextmanager
    def taking(self) -> Iterator[None]:
        with self._guard:
            self._taking += 1
        try:
            yield
        finally:
            with self._guard:
                self._taking -= 1

    def add(self, held: Held) -> None:
        with self._guard:
            self._held.add(held)

    def remove(self, held: Held) -> None:
        with self._guard:
            self._held.discard(held)

    def held(self) -> list[Held]:
        with self._guard:
            return list(self._held)

    def any(self) -> bool:
        with self._guard:
            return self._taking > 0 or len(self._held) > 0


_AT_WORK = _AtWork()


def at_work() -> bool:
    """Whether this process holds the archive lock for any work, or is just taking it."""
    return _AT_WORK.any()


def give_back() -> None:
    """Release every lock this process holds, in the middle of the work: it is about to lose its
    keys and could not do that itself any more. Never raises."""
    for held in _AT_WORK.held():
        try:
            held.release()
        except MarkerError as error:
            log.warning("The archive lock was not released: %s", error)


LOST_LOCK = (
    "Stopped: the archive lock was taken over by another run, or removed from another computer, "
    "so this one uploads nothing more. What it verified is kept. Archive the folder again to "
    "carry on, once no other run is at work."
)


class Held:
    """A lock this run holds. Renew it while working; release it when done."""

    def __init__(
        self,
        s3: Any,
        bucket: str,
        marker: Marker,
        etag: str,
        *,
        lock: Lock,
        took_over: Lock | None,
        clock: Clock,
    ) -> None:
        self._own = lock
        self._s3 = s3
        self._bucket = bucket
        self._marker = marker
        self._etag = etag
        self._clock = clock
        self._guard = threading.Lock()
        self.took_over = took_over
        self.lost = False
        self.released = False
        self.renew_error: str | None = None

    @property
    def lock(self) -> Lock:
        """This run's lock, as last written."""
        return self._own

    @property
    def marker(self) -> Marker:
        return self._marker

    def _rewrite(self, change: Callable[[Marker], Marker]) -> bool:
        """Write ``change(marker)`` on the version held. On a conflict, read again and go on
        only while the lock in the bucket is still this run's. False when it is not."""
        for _ in range(TRIES):
            new = change(self._marker)
            try:
                self._etag = _write(self._s3, self._bucket, new, self._etag)
            except bucket_files.Conflict:
                found = load(self._s3, self._bucket)
                current = found.marker.lock
                if current is None or current.id != self.lock.id or found.etag is None:
                    self.lost = True
                    return False
                self._marker = found.marker
                self._etag = found.etag
                continue
            self._marker = new
            return True
        raise MarkerError("icedepot.json kept changing in the bucket; it was not updated")

    def renew(self) -> bool:
        """Push the expiry 15 minutes from now. False when the lock is no longer this run's."""
        with self._guard:
            if self.lost or self.released:
                return False
            renewed = replace(self._own, expires=format_time(self._clock() + LOCK_DURATION))
            if not self._rewrite(lambda marker: replace(marker, lock=renewed)):
                return False
            self._own = renewed
            return True

    def release(self, catalog: CatalogInfo | None = None) -> bool:
        """Write the marker without the lock, and with ``catalog`` when given.

        False when the lock was no longer this run's: then nothing is written. Raises
        MarkerError when the file cannot be written.
        """
        with self._guard:
            if self.released:
                return not self.lost
            self.released = True
            try:
                if self.lost:
                    return False
                return self._rewrite(
                    lambda marker: replace(
                        marker,
                        lock=None,
                        catalog=catalog if catalog is not None else marker.catalog,
                    )
                )
            except MarkerError:
                _OURS.discard(self._own.id)
                raise
            finally:
                _AT_WORK.remove(self)  # only now: a sign-out waits until the lock is given back

    @contextmanager
    def keep_alive(self, every: timedelta = RENEW_EVERY) -> Iterator[Held]:
        """Renew the lock in a background thread while the block runs."""
        stop = threading.Event()

        def run() -> None:
            while not stop.wait(every.total_seconds()):
                try:
                    if not self.renew():
                        return
                except MarkerError as error:
                    self.renew_error = str(error)

        thread = threading.Thread(target=run, name="icedepot-lock", daemon=True)
        thread.start()
        try:
            yield self
        finally:
            stop.set()
            thread.join()


def acquire(s3: Any, bucket: str, *, device: str | None = None, clock: Clock = _utc_now) -> Held:
    """Take the lock. Raises LockBusy, Unreadable, NewerLayout or MarkerError."""
    with _AT_WORK.taking():
        held = _acquire(s3, bucket, device or device_name(), clock)
        _AT_WORK.add(held)
        return held


def _acquire(s3: Any, bucket: str, name: str, clock: Clock) -> Held:
    for _ in range(TRIES):
        found = load(s3, bucket)
        now = clock()
        current = found.marker.lock
        if current is not None and not current.expired(now):
            raise LockBusy(current)
        lock = Lock(secrets.token_hex(4), name, format_time(now), format_time(now + LOCK_DURATION))
        marker = replace(found.marker, lock=lock)
        try:
            etag = _write(s3, bucket, marker, found.etag)
        except bucket_files.Conflict:
            continue
        _OURS.add(lock.id)
        return Held(s3, bucket, marker, etag, lock=lock, took_over=current, clock=clock)
    raise LockBusy(None)


def remove_lock(s3: Any, bucket: str, lock_id: str, expires: str) -> bool:
    """Remove the lock the person was shown, and only that one, keeping the rest of the file.

    False when the bucket has no lock any more. Raises LockChanged when the lock is another
    one or was renewed since it was shown, LockInUse when this process works under it, and
    MarkerError when the file cannot be read or written.
    """
    for _ in range(TRIES):
        found = load(s3, bucket)
        lock = found.marker.lock
        if lock is None:
            return False
        if is_ours(lock):
            raise LockInUse()
        if (lock.id, lock.expires) != (lock_id, expires):
            raise LockChanged(lock, renewed=lock.id == lock_id)
        try:
            _write(s3, bucket, replace(found.marker, lock=None), found.etag)
        except bucket_files.Conflict:
            continue
        return True
    raise MarkerError("icedepot.json kept changing in the bucket; it was not updated")


def replace_unreadable(s3: Any, bucket: str, etag: str) -> None:
    """Replace an unreadable marker with a new one without catalog or lock."""
    try:
        _write(s3, bucket, Marker(), etag)
    except bucket_files.Conflict:
        raise MarkerError("icedepot.json changed meanwhile; run `icedepot unlock` again") from None
