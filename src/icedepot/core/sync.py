# SPDX-License-Identifier: Apache-2.0
"""Catalog sync between computers (SPEC 8.1).

Each computer keeps its own local catalog. ``icedepot.json`` in the bucket names the newest
catalog snapshot and its generation. Each computer remembers, per bucket, the snapshot its
catalog last matched and the SHA-256 of its catalog file at that moment (``catalog-sync.json``
in the app data folder, no secrets). A sync compares both sides:

- nothing changed: up to date;
- only the bucket changed: download its snapshot (no lock needed, reading only);
- only the local catalog changed: save a snapshot under the archive lock;
- both changed: under the lock, rebuild from the local catalog plus the bucket's manifests,
  keep a copy of the old local catalog, and save the result as a new snapshot.

Nothing under ``data/`` or ``_manifests/`` is written or deleted, and no local file is touched
besides the catalog, its kept copy and ``catalog-sync.json``.
"""

from __future__ import annotations

import enum
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from icedepot.core import catalog, config, marker, rebuild, snapshot

STATE_FILE = "catalog-sync.json"
STATE_KIND = "catalog sync record"

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class SyncError(Exception):
    """The sync could not be done. The message says why; the local catalog is unchanged
    unless the message says otherwise."""


class Action(enum.Enum):
    UP_TO_DATE = "up to date"
    NOTHING = "nothing to sync"  # no catalog on either side
    DOWNLOADED = "downloaded"
    UPLOADED = "uploaded"
    MERGED = "merged"
    BUSY = "left for later"  # local changes, and another computer holds the lock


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
    missing: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> str:
        """One plain line on what the sync did."""
        if self.action is Action.UP_TO_DATE:
            return "Catalog up to date with the bucket."
        if self.action is Action.NOTHING:
            return "No catalog in the bucket or on this computer yet: nothing to sync."
        if self.action is Action.DOWNLOADED:
            who = f" saved by {self.device}" if self.device else ""
            when = f" on {self.saved_at}" if self.saved_at else ""
            return f"Downloaded the catalog{who}{when} ({_count(self.objects)})."
        if self.action is Action.UPLOADED:
            return f"Uploaded this computer's catalog to the bucket ({_count(self.objects)})."
        if self.action is Action.MERGED:
            return (
                "This computer and the bucket both had changes: merged them "
                f"({_count(self.added)} added from the bucket, {_count(self.objects)} in all)."
            )
        holder = self.lock.device if self.lock else "another computer"
        return (
            f"This computer's catalog has changes, but the archive is in use by {holder}: "
            "they are sent at the next sync."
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


def catalog_digest(cat: catalog.Catalog) -> str:
    return hashlib.sha256(cat.image()).hexdigest()


def _local_digest(folder: Path | None) -> tuple[str, bool]:
    """The SHA-256 of the local catalog file, and whether it holds nothing.

    Opened for writing, so an older catalog is upgraded on disk first and the digest is the
    one the next snapshot will hold. With no catalog file yet, none is made: ("", True).
    """
    if not catalog.catalog_path(folder).exists():
        return "", True
    with catalog.open_catalog(folder) as local:
        empty = local.object_count() == 0 and local.batch_count() == 0
        return catalog_digest(local), empty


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


# The sync


def sync(
    s3: Any,
    bucket: str,
    *,
    folder: Path | None = None,
    device: str | None = None,
    clock: Clock = _utc_now,
) -> SyncResult:
    """Bring the local catalog and the bucket's catalog together. Raises SyncError."""
    try:
        found = marker.load(s3, bucket)
    except marker.MarkerError as error:
        raise SyncError(str(error)) from None
    info = bucket_catalog(s3, bucket, found)
    try:
        digest, empty = _local_digest(folder)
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
    if not differs and _same(record, info):
        return SyncResult(
            Action.UP_TO_DATE,
            bucket,
            snapshot=info.snapshot,
            generation=info.generation,
            device=info.device,
            saved_at=info.saved_at,
            objects=_objects(folder),
        )
    if not local_changed:
        return _download(s3, bucket, info, digest, folder, clock)
    return _under_lock(s3, bucket, info, record, folder, device, clock)


def _objects(folder: Path | None) -> int:
    with catalog.open_read_only(folder) as local:
        return local.object_count()


def _unchanged(local: catalog.Catalog, digest: str) -> bool:
    """Whether the local catalog is still the one seen at the start ("": none, so empty)."""
    if not digest:
        return local.object_count() == 0 and local.batch_count() == 0
    return catalog_digest(local) == digest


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
                if not _unchanged(local, digest):
                    raise SyncError(
                        "the local catalog changed while syncing; it was not replaced. Sync again"
                    )
                local.load_from(downloaded)
                new_digest = catalog_digest(local)
                objects = local.object_count()
        except catalog.CatalogError as error:
            raise SyncError(str(error)) from None
    save_record(
        bucket,
        Record(info.generation, info.snapshot, new_digest, marker.format_time(clock())),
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
    )


def _under_lock(
    s3: Any,
    bucket: str,
    seen: marker.CatalogInfo | None,
    record: Record | None,
    folder: Path | None,
    device: str | None,
    clock: Clock,
) -> SyncResult:
    """Upload or merge: both write to the bucket, so both take the archive lock."""
    try:
        held = marker.acquire(s3, bucket, device=device, clock=clock)
    except marker.LockBusy as error:
        return SyncResult(Action.BUSY, bucket, lock=error.lock)
    except marker.MarkerError as error:
        raise SyncError(str(error)) from None
    saved: snapshot.Saved | None = None
    result: SyncResult
    try:
        with held.keep_alive():
            # The bucket may have changed between the first look and taking the lock.
            info = bucket_catalog(s3, bucket, marker.Found(held.marker, None)) or seen
            if info is not None and not _same(record, info):
                result = _merge(s3, bucket, folder, clock)
            else:
                result = SyncResult(Action.UPLOADED, bucket)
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
            "The archive lock was taken over by another computer meanwhile; "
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
    result.objects = _objects(folder)
    return result


def _save(s3: Any, bucket: str, folder: Path | None, generation_after: int) -> snapshot.Saved:
    try:
        with catalog.open_read_only(folder) as local:
            return snapshot.save(s3, bucket, local, generation_after=generation_after)
    except (catalog.CatalogError, snapshot.SnapshotError) as error:
        raise SyncError(f"the catalog snapshot was not saved: {error}") from None


def _merge(s3: Any, bucket: str, folder: Path | None, clock: Clock) -> SyncResult:
    """Rebuild from the local catalog plus the bucket, keep a copy, replace the local one."""
    try:
        with catalog.open_read_only(folder) as local:
            before = catalog_digest(local)
            base = catalog.from_image(local.image(), "the local catalog")
            count_before = local.object_count()
    except catalog.CatalogError as error:
        raise SyncError(str(error)) from None
    try:
        rebuilt = rebuild.rebuild(s3, bucket, base=base, base_name="the local catalog")
    except rebuild.RebuildError as error:
        raise SyncError(f"{error} The local catalog was not changed") from None
    with rebuilt.catalog as merged:
        try:
            with catalog.open_catalog(folder) as local:
                if catalog_digest(local) != before:
                    raise SyncError(
                        "the local catalog changed while syncing; it was not replaced. Sync again"
                    )
                kept = _keep_copy(local, clock)
                local.load_from(merged)
                objects = local.object_count()
        except catalog.CatalogError as error:
            raise SyncError(str(error)) from None
    result = SyncResult(Action.MERGED, bucket, kept=kept, objects=objects)
    result.added = max(0, objects - count_before)
    result.missing = list(rebuilt.missing)
    result.warnings += [f"Could not be read, skipped: {line}" for line in rebuilt.problems]
    result.warnings += [
        f"In data/ without IceDepot metadata, not recorded: {key}" for key in rebuilt.unrecoverable
    ]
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
