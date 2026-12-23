# SPDX-License-Identifier: Apache-2.0
"""Delete from the archive (SPEC 4.4, specs/archive-delete).

Deleting is the one exception to safety rule 3: it removes archived files under ``data/``. It
is done in three steps, so nothing is removed by mistake:

1. ``plan`` reads the catalog only and says what will be deleted: each file, the other paths
   recorded for its content, its thumbnails and previews, and the early-deletion charge for
   files stored less than the 180-day minimum of Deep Archive. The short video of a Live
   Photo is planned with its photo when the two are stored side by side: the pages show
   them as one item.
2. The person confirms, by typing ``delete`` (command line) or on the delete page.
3. ``delete`` refuses to run without that confirmation. It checks every file against the
   bucket, writes a deletion record under ``_deletions/``, then, through the ``IceDepotAdmin``
   role, removes every version of each file and of its thumbnails and previews, and then its
   catalog records.

Catalog rows can come from the bucket (a snapshot or a manifest), which a stolen everyday
sign-in can write. So the keys deleted are never taken from a row as they are: thumbnail and
preview keys are worked out from the file's SHA-256 (``storage.thumbnail_key``), any other
recorded key is only named in the plan, and before anything is written each file's key must
be under ``data/`` and its object must have the catalog's SHA-256 and size.

Every version is removed, so storage stops: a deleted file cannot be brought back. Thumbnails
and previews are named by content, so they stay when another file of the bucket has the same
content. The deletion record lets a catalog rebuild or merge leave a deleted file out instead
of listing it as missing. No local file is read, changed or deleted.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from icedepot.core import (
    catalog,
    cost,
    deletions,
    live_photos,
    marker,
    media,
    places,
    snapshot,
    storage,
    sync,
)
from icedepot.core.catalog import STATUS_MISSING, STATUS_UPLOADING, ArchivedObject, Catalog
from icedepot.core.plan import is_key_of

CONFIRM_WORD = "delete"
DATA_PREFIX = "data/"
DELETIONS_PREFIX = deletions.PREFIX
RECORD_KIND = deletions.KIND
RECORD_VERSION = 1
# S3 deletes at most 1,000 keys or versions per DeleteObjects request.
DELETE_BATCH = 1000

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class DeleteError(Exception):
    """Nothing more can be deleted; the text says why."""


class NotFound(DeleteError):
    """A key is not a file of the bucket that can be deleted."""


class NotConfirmed(DeleteError):
    """The delete was not confirmed: nothing was deleted."""


@dataclass(frozen=True)
class Planned:
    """One archived file to delete, with what goes with it."""

    object_id: int
    key: str
    path: str  # collection/rel_path
    size: int
    sha256: str
    in_bucket: bool  # False for a file the catalog records as missing from the bucket
    days_stored: int | None  # None when the upload time is not recorded
    remaining_days: int  # days short of the minimum storage time
    charge: Decimal | None  # the early-deletion charge; None without prices for the region
    aliases: tuple[str, ...] = ()
    thumbs: tuple[str, ...] = ()  # thumbnail and preview keys removed with it
    thumbs_kept: bool = False  # another file of the bucket has the same content
    refused: tuple[str, ...] = ()  # recorded keys that are not its standard ones: kept
    live_of: str = ""  # the path of its photo, for the video of a Live Photo planned with it
    shown_at: str = ""  # where IceDepot shows it, when it was moved there
    video_kept: str = ""  # the key of its Live Photo video, when that one is not deleted


@dataclass(frozen=True)
class DeletePlan:
    bucket: str
    items: tuple[Planned, ...]
    minimum_days: int
    priced: bool  # IceDepot has prices for the bucket's region

    @property
    def size(self) -> int:
        return sum(item.size for item in self.items)

    @property
    def charge(self) -> Decimal | None:
        if not self.priced:
            return None
        return sum((item.charge or Decimal(0) for item in self.items), Decimal(0))

    @property
    def thumb_count(self) -> int:
        return sum(len(item.thumbs) for item in self.items)

    def charge_text(self) -> str:
        """The early-deletion charge, in one sentence."""
        early = [item for item in self.items if item.in_bucket and item.remaining_days > 0]
        if not early:
            return (
                f"No early-deletion charge: every file has been stored at least "
                f"{self.minimum_days} days."
            )
        if self.charge is None:
            return (
                f"Deep Archive charges storage for at least {self.minimum_days} days: deleting "
                "sooner is billed as the storage of the days left. IceDepot has no prices for "
                "this region, so it cannot estimate the charge."
            )
        money = cost.format_money(self.charge)
        amount = money if money.startswith("under") else f"about {money}"
        return (
            f"Early-deletion charge: {amount}. Deep Archive charges "
            f"storage for at least {self.minimum_days} days, and "
            f"{_count(len(early), 'file')} {'was' if len(early) == 1 else 'were'} stored for less."
        )


@dataclass
class DeleteResult:
    record_key: str
    deleted: list[str] = field(default_factory=list)  # originals removed from the bucket
    thumbs_removed: int = 0
    failed: str | None = None  # the key and why the run stopped there
    not_done: list[str] = field(default_factory=list)
    leftovers: list[str] = field(default_factory=list)  # thumbnails not removed: "key: why"
    changed: bool = False  # the catalog was written: a snapshot is due
    partly: list[str] = field(default_factory=list)  # may be partly deleted, recorded missing


def _count(number: int, word: str) -> str:
    return f"{number} {word}" if number == 1 else f"{number} {word}s"


def things(number: int) -> str:
    """``1 thumbnail or preview``, ``3 thumbnails or previews``."""
    return f"{number} thumbnail or preview" if number == 1 else f"{number} thumbnails or previews"


def _parse_time(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text)
        if moment.tzinfo is None:  # recorded in UTC without an offset
            return datetime.combine(moment.date(), moment.time(), UTC)
        return moment.astimezone(UTC)
    except (ValueError, OverflowError):  # not a time, or one outside the calendar in UTC
        return None


def early_charge(size: int, remaining_days: int, prices: cost.Prices) -> Decimal:
    """The storage of the days left of the minimum, for one file (rounded later, up)."""
    if remaining_days <= 0:
        return Decimal(0)
    overhead = (prices.overhead_deep_archive_kb + prices.overhead_standard_kb) * cost.BYTES_PER_KB
    gigabytes = (Decimal(size) + overhead) / cost.BYTES_PER_GB
    return gigabytes * prices.deep_archive_storage_gb_month * remaining_days / cost.DAYS_PER_MONTH


def plan(
    cat: Catalog, bucket: str, keys: Iterable[str], *, now: datetime | None = None
) -> DeletePlan:
    """What deleting ``keys`` from ``bucket`` would remove and cost. Reads the catalog only.

    Raises NotFound for a key that is not a file of the bucket in the catalog, or one still
    being uploaded.
    """
    moment = now or _utc_now()
    wanted = list(dict.fromkeys(keys))
    if not wanted:
        raise NotFound("No file was named.")
    region = catalog.bucket_region(bucket)
    prices = cost.prices_for(region) if region else None
    minimum = int(prices.minimum_days) if prices else _minimum_days()
    found = []
    for key in wanted:
        obj = cat.object_by_key(key, bucket)
        if obj is None:
            raise NotFound(f"{key} is not an archived file of {bucket} in the catalog.")
        if obj.status == STATUS_UPLOADING:
            raise NotFound(
                f"{key} is still being uploaded. Finish the archive run first (archive the "
                "folder again), then delete it."
            )
        found.append(obj)
    videos = _live_videos(cat, found)
    found += [video for video, _photo in videos]
    live_of = {video.id: f"{photo.collection}/{photo.rel_path}" for video, photo in videos}
    ids = {obj.id for obj in found}
    kept_videos = _kept_videos(cat, ids)
    taken: set[str] = set()
    items = []
    for obj in found:
        in_bucket = obj.status != STATUS_MISSING
        uploaded = _parse_time(cat.upload_time(obj.id))
        days = None if uploaded is None else max(0, (moment - uploaded).days)
        # Without an upload time, count the whole minimum: the estimate errs high.
        remaining = 0 if not in_bucket else max(0, minimum - (days or 0))
        charge = early_charge(obj.size, remaining, prices) if prices else None
        kept = cat.content_kept_elsewhere(obj.sha256, bucket, ids)
        recorded = cat.thumbs_for(obj.id)
        standard = [
            storage.thumbnail_key(obj.sha256, thumb.variant)
            for thumb in recorded
            if storage.is_thumbnail_key(obj.sha256, thumb.variant, thumb.key)
        ]
        refused = tuple(
            thumb.key
            for thumb in recorded
            if not storage.is_thumbnail_key(obj.sha256, thumb.variant, thumb.key)
        )
        thumbs: tuple[str, ...] = ()
        if not kept:
            thumbs = tuple(key for key in standard if key not in taken)
            taken.update(thumbs)
        items.append(
            Planned(
                object_id=obj.id,
                key=obj.key,
                path=f"{obj.collection}/{obj.rel_path}",
                size=obj.size,
                sha256=obj.sha256,
                in_bucket=in_bucket,
                days_stored=days,
                remaining_days=remaining,
                charge=charge,
                aliases=tuple(cat.alias_paths(obj.id)),
                thumbs=thumbs,
                thumbs_kept=kept and bool(standard),
                refused=refused,
                live_of=live_of.get(obj.id, ""),
                shown_at="" if obj.shown_path is None else places.join(*obj.place),
                video_kept=kept_videos.get(obj.id, ""),
            )
        )
    return DeletePlan(bucket, tuple(items), minimum, prices is not None)


def fingerprint(deletion: DeletePlan) -> str:
    """Tells whether a plan holds exactly the files another one did: their keys and content."""
    files = [[item.key, item.sha256, item.size] for item in deletion.items]
    return hashlib.sha256(json.dumps([deletion.bucket, files]).encode()).hexdigest()


def _live_videos(
    cat: Catalog, found: list[ArchivedObject]
) -> list[tuple[ArchivedObject, ArchivedObject]]:
    """The videos of the Live Photos in ``found`` that are not in it, each with its photo."""
    by_id = {obj.id: obj for obj in found}
    videos = []
    for photo_id, video_id in live_photos.videos_of(cat, by_id).items():
        video = None if video_id in by_id else cat.object_by_id(video_id)
        if video is not None:
            videos.append((video, by_id[photo_id]))
    return videos


def _kept_videos(cat: Catalog, ids: set[int]) -> dict[int, str]:
    """The key of the video shown with each photo of ``ids`` that is not deleted with it: it is
    stored under another name, or is also another photo's."""
    kept = {}
    for own_id, other_id in live_photos.partners(cat, ids).items():
        details = None if other_id in ids else cat.media_for(other_id)
        other = cat.object_by_id(other_id)
        if other is not None and details is not None and details.kind == media.VIDEO:
            kept[own_id] = other.key
    return kept


def _minimum_days() -> int:
    try:
        first = next(iter(cost.load_prices().values()))
    except (cost.PriceError, StopIteration):
        return 180
    return int(first.minimum_days)


# Writing the deletion record


def record_key(moment: datetime) -> str:
    return f"{DELETIONS_PREFIX}{moment.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}.json"


def record_body(deletion: DeletePlan, moment: datetime, device: str) -> bytes:
    return json.dumps(
        {
            "kind": RECORD_KIND,
            "version": RECORD_VERSION,
            "deleted_at": moment.isoformat(timespec="seconds"),
            "device": device,
            "objects": [
                {"key": item.key, "sha256": item.sha256, "size": item.size}
                for item in deletion.items
            ],
        },
        indent=1,
        ensure_ascii=True,
    ).encode("ascii")


def _write_record(s3: Any, deletion: DeletePlan, moment: datetime, device: str) -> str:
    key = record_key(moment)
    try:
        s3.put_object(
            Bucket=deletion.bucket,
            Key=key,
            Body=record_body(deletion, moment, device),
            ContentType="application/json",
            IfNoneMatch="*",
        )
    except (ClientError, BotoCoreError) as error:
        raise DeleteError(
            f"The deletion record could not be written ({_reason(error)}); nothing was deleted."
        ) from None
    return key


# Deleting


_reason = deletions.reason


def _versions(s3: Any, bucket: str, key: str) -> list[dict[str, str]]:
    """Every version and delete marker at exactly ``key``."""
    found: list[dict[str, str]] = []
    for page in s3.get_paginator("list_object_versions").paginate(Bucket=bucket, Prefix=key):
        for entry in page.get("Versions", []) + page.get("DeleteMarkers", []):
            if entry.get("Key") == key:
                found.append({"Key": key, "VersionId": str(entry.get("VersionId") or "null")})
    return found


def remove_every_version(admin_s3: Any, bucket: str, key: str) -> int:
    """Remove every version of ``key``, then check that none is left. Raises DeleteError."""
    try:
        versions = _versions(admin_s3, bucket, key)
        for start in range(0, len(versions), DELETE_BATCH):
            answer = admin_s3.delete_objects(
                Bucket=bucket,
                Delete={"Objects": versions[start : start + DELETE_BATCH], "Quiet": True},
            )
            errors = answer.get("Errors") or []
            if errors:
                raise DeleteError(f"S3 refused to delete it ({errors[0].get('Code', 'refused')})")
        if _versions(admin_s3, bucket, key):
            raise DeleteError("S3 still holds a version of it")
    except (ClientError, BotoCoreError) as error:
        raise DeleteError(f"S3 refused to delete it ({_reason(error)})") from None
    return len(versions)


def check(deletion: DeletePlan, s3: Any) -> None:
    """Check every planned file against the bucket. Raises DeleteError at the first problem.

    Each key must be under ``data/`` and each thumbnail or preview key in the file's own
    ``_thumbs/<sha[0:2]>/<sha>/`` folder; the object at the key, when there is one, must have
    the catalog's SHA-256 and size. Only reads (HeadObject, with the everyday role).
    """
    for item in deletion.items:
        if not item.key.startswith(DATA_PREFIX) or len(item.key) == len(DATA_PREFIX):
            raise DeleteError(f"{item.key} is not an archived file under {DATA_PREFIX}.")
        folder = storage.thumbnail_folder(item.sha256)
        for thumb in item.thumbs:
            if not thumb.startswith(folder) or "/" in thumb[len(folder) :]:
                raise DeleteError(
                    f"{thumb} is not a thumbnail or preview of {item.key} ({folder})."
                )
        try:
            stored = storage.head(s3, deletion.bucket, item.key)
        except storage.StorageError as error:
            raise DeleteError(f"{item.key} could not be checked in the bucket ({error}).") from None
        if stored is None:
            continue  # nothing current at the key: only versions left, if any, and records
        if stored.sha256 != item.sha256 or stored.size != item.size:
            raise DeleteError(
                f"{item.key} in the bucket does not match the catalog (other content or size). "
                "Sync the catalog, or rebuild it with `icedepot rebuild-catalog`, and try again."
            )


def as_recorded_now(deletion: DeletePlan, cat: Catalog) -> DeletePlan:
    """The plan with each file's current catalog id. Raises DeleteError if the catalog changed.

    A sync between the plan and the delete (while the person confirms) can replace the
    bucket's records, and their ids, with another computer's. So each file is looked up again
    by key and must still have the planned SHA-256 and size. Thumbnails that another file of
    the bucket now shares are kept.
    """
    found = []
    for item in deletion.items:
        obj = cat.object_by_key(item.key, deletion.bucket)
        if obj is None or obj.sha256 != item.sha256 or obj.size != item.size:
            raise DeleteError(
                f"{item.key}: the catalog changed since the plan (a sync or another run). "
                "Make the plan again."
            )
        found.append(obj.id)
    items = []
    for item, object_id in zip(deletion.items, found, strict=True):
        thumbs = item.thumbs
        if thumbs and cat.content_kept_elsewhere(item.sha256, deletion.bucket, found):
            thumbs = ()
        items.append(replace(item, object_id=object_id, thumbs=thumbs))
    return replace(deletion, items=tuple(items))


def delete(
    deletion: DeletePlan,
    *,
    s3: Any,
    admin_s3: Any,
    cat: Catalog,
    confirmed: bool,
    device: str | None = None,
    clock: Clock = _utc_now,
) -> DeleteResult:
    """Delete the planned files. Raises NotConfirmed, without any call, unless ``confirmed``.

    ``s3`` (the everyday role) checks every file (``check``) and writes the deletion record
    first. Then, for each file: its record is marked missing, ``admin_s3`` (IceDepotAdmin)
    removes every version of the original, its catalog records go, and then its thumbnails
    and previews. So whatever stops the run (an error or Ctrl+C), an original that may be gone
    is never recorded as verified. A thumbnail that cannot be removed is listed in
    ``leftovers`` and the run goes on. The run stops at the first original that cannot be
    removed, or the first catalog write that fails, and says which files were not done.
    Each file is first looked up again in the catalog (``as_recorded_now``). Raises
    DeleteError, with nothing written or deleted, when the catalog changed since the plan or a
    check fails, and with nothing deleted when the record cannot be written.
    """
    if not confirmed:
        raise NotConfirmed("The delete was not confirmed, so nothing was deleted.")
    try:
        deletion = as_recorded_now(deletion, cat)
        check(deletion, s3)
    except DeleteError as error:
        raise DeleteError(f"{error} Nothing was deleted.") from None
    key = _write_record(s3, deletion, clock(), device or marker.device_name())
    result = DeleteResult(key)
    for number, item in enumerate(deletion.items):
        if not _delete_one(item, deletion.bucket, s3, admin_s3, cat, result):
            result.not_done = [later.key for later in deletion.items[number + 1 :]]
            break
    return result


def _delete_one(
    item: Planned, bucket: str, s3: Any, admin_s3: Any, cat: Catalog, result: DeleteResult
) -> bool:
    """Delete one planned file. Returns False when the run must stop (``result.failed``)."""
    obj = cat.object_by_key(item.key, bucket)
    before = obj.status if obj is not None else STATUS_MISSING
    try:
        if before != STATUS_MISSING:
            cat.set_status(item.object_id, STATUS_MISSING)
            result.changed = True
    except catalog.CatalogError as error:
        result.failed = f"{item.key}: the catalog could not be updated ({error}); not deleted"
        return False
    try:
        remove_every_version(admin_s3, bucket, item.key)
    except DeleteError as error:
        if _restored(item, bucket, s3, cat, before):
            result.failed = f"{item.key}: {error}; it is still archived"
        else:
            result.partly.append(item.key)
            result.failed = (
                f"{item.key}: {error}; it may be partly deleted, and stays recorded as missing"
            )
        return False
    result.deleted.append(item.key)
    result.changed = True
    try:
        cat.remove_object(item.object_id)
    except catalog.CatalogError as error:
        result.failed = (
            f"{item.key}: deleted from the bucket, but its catalog records could not be removed "
            f"({error}); they stay, marked missing"
        )
        result.leftovers.extend(
            f"{thumb}: not deleted, because the records of {item.key} could not be removed"
            for thumb in item.thumbs
        )
        return False
    for thumb in item.thumbs:
        try:
            remove_every_version(admin_s3, bucket, thumb)
        except DeleteError as error:
            result.leftovers.append(f"{thumb}: {error}")
            continue
        result.thumbs_removed += 1
    return True


def _restored(item: Planned, bucket: str, s3: Any, cat: Catalog, before: str) -> bool:
    """Put the earlier status back when the original is still in the bucket, unchanged.

    Returns whether the file is still archived and recorded so. A file recorded missing
    before the delete stays missing."""
    if before == STATUS_MISSING:
        return False
    try:
        stored = storage.head(s3, bucket, item.key)
    except storage.StorageError:
        return False
    if stored is None or stored.sha256 != item.sha256 or stored.size != item.size:
        return False
    try:
        cat.set_status(item.object_id, before)
    except catalog.CatalogError:
        return False
    return True


# The whole run: lock, delete, snapshot


@dataclass
class Outcome:
    result: DeleteResult
    saved: snapshot.Saved | None = None
    merged: sync.SyncResult | None = None
    warnings: list[str] = field(default_factory=list)


def run(
    deletion: DeletePlan,
    *,
    s3: Any,
    admin_s3: Any,
    open_catalog: Callable[[], Catalog] = catalog.open_catalog,
    confirmed: bool,
) -> Outcome:
    """Take the archive lock, delete, save a catalog snapshot and give the lock back.

    Raises NotConfirmed or MarkerError (the lock cannot be taken) before anything is deleted,
    and DeleteError when the deletion record cannot be written. Snapshot and lock problems
    after the delete are returned as warnings.
    """
    if not confirmed:
        raise NotConfirmed("The delete was not confirmed, so nothing was deleted.")
    held = marker.acquire(s3, deletion.bucket)
    try:
        with held.keep_alive():
            outcome = _delete_and_save(deletion, held, s3, admin_s3, open_catalog)
    except BaseException:
        release_lock(held, None, deletion.bucket)
        raise
    warning = release_lock(held, outcome.saved, deletion.bucket)
    if warning:
        outcome.warnings.append(warning)
    return outcome


def _delete_and_save(
    deletion: DeletePlan,
    held: marker.Held,
    s3: Any,
    admin_s3: Any,
    open_catalog: Callable[[], Catalog],
) -> Outcome:
    with open_catalog() as cat:
        outcome = Outcome(delete(deletion, s3=s3, admin_s3=admin_s3, cat=cat, confirmed=True))
    if not outcome.result.changed:
        return outcome
    try:
        settled = sync.save_under_lock(s3, deletion.bucket, held)
    except sync.SyncError as error:
        outcome.warnings.append(
            f"Catalog snapshot not saved: {sync.snapshot_problem(error)}. "
            "Run `icedepot snapshot` to save one."
        )
        return outcome
    outcome.saved = settled.saved
    outcome.merged = settled.merged
    return outcome


def release_lock(held: marker.Held, saved: snapshot.Saved | None, bucket: str) -> str | None:
    """Give the lock back. Returns a warning, or None. Never raises."""
    try:
        released = held.release(sync.catalog_info(held, saved))
    except marker.MarkerError as error:
        minutes = int(marker.LOCK_DURATION.total_seconds() // 60)
        return (
            f"Archive lock not released: {error}. It clears by itself within {minutes} "
            "minutes, or run `icedepot unlock`."
        )
    if not released:
        return "The archive lock was taken over or removed meanwhile; it was left as it is."
    sync.note_released(bucket, held, saved)
    return None


def summary_lines(deletion: DeletePlan) -> list[str]:
    """What will be deleted, in plain lines (the terminal and the delete page)."""
    lines = []
    for item in deletion.items:
        detail = f"{item.path} ({item.key})"
        if not item.in_bucket:
            detail += ": not in the bucket any more, only its records go"
        elif item.days_stored is None:
            detail += ": upload date not recorded"
        else:
            detail += f": stored {_count(item.days_stored, 'day')}"
        lines.append(detail)
        collection, _, rel_path = item.path.partition("/")
        if not is_key_of(item.key, collection, rel_path):
            lines.append(
                f"  check that this is the file you mean: the bucket holds it as {item.key}"
            )
        if item.shown_at:
            lines.append(f"  you moved it: IceDepot shows it as {item.shown_at}")
        if item.live_of:
            lines.append(f"  the video of the Live Photo {item.live_of}, deleted with it")
        if item.video_kept:
            lines.append(
                f"  its short video, {item.video_kept}, is not deleted: it stays in the archive"
            )
        lines.extend(f"  also recorded at {alias}" for alias in item.aliases)
        if item.thumbs:
            lines.append(f"  with its {things(len(item.thumbs))}")
        elif item.thumbs_kept:
            lines.append("  its thumbnails stay: another archived file has the same content")
        lines.extend(
            f"  not deleted: {key} is recorded as its thumbnail but is not one"
            for key in item.refused
        )
    return lines
