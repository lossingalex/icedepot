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
   role, removes every version of each file, then its catalog records, then its thumbnails
   and previews. Files go in groups, with several requests at the same time; the first group
   is one file. ``core.place_delete`` deletes folders, and files from one folder only.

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

import contextlib
import hashlib
import json
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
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
    moves,
    photos_import,
    places,
    restore,
    snapshot,
    storage,
    sync,
)
from icedepot.core.catalog import (
    STATUS_MISSING,
    STATUS_UPLOADING,
    STATUS_VERIFIED,
    ArchivedObject,
    Catalog,
)
from icedepot.core.plan import is_key_of

CONFIRM_WORD = "delete"
DATA_PREFIX = "data/"
DELETIONS_PREFIX = deletions.PREFIX
# S3 deletes at most 1,000 keys or versions per DeleteObjects request.
DELETE_BATCH = 1000
GROUP = 100  # files deleted together, after a first one alone
CHECKED_TOGETHER = 500
WORKERS = 10  # requests at the same time: as many connections as a boto3 client keeps

Clock = Callable[[], datetime]
# Told how far a run is: whether it deletes (else it checks), the files done, and all of them.
Progress = Callable[[bool, int, int], None]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class DeleteError(Exception):
    """Nothing more can be deleted; the text says why."""


class NotFound(DeleteError):
    """A key is not a file of the bucket that can be deleted."""


class Untouched(DeleteError):
    """A file was not deleted, and nothing of it was: the bucket was not asked to."""


class Changed(DeleteError):
    """The archive is not the one the person saw. Nothing was deleted."""


class NotCertain(DeleteError):
    """The bucket did not say what the other computers recorded. Nothing was deleted."""


class NewerRecords(NotCertain):
    """The bucket holds records that only a newer IceDepot can read. Nothing was deleted."""


CHANGED = "The archive changed since the plan was made. Nothing was deleted. Look at it again."


class Stopped(DeleteError):
    """The person asked to stop before anything was deleted."""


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
    from_photos: bool = False  # the Apple Photos import archived it

    @property
    def place(self) -> str:
        """Where IceDepot shows it."""
        return self.shown_at or self.path

    @property
    def other_places(self) -> tuple[str, ...]:
        """The other paths recorded for it, without the one where it is shown."""
        return tuple(path for path in self.aliases if path != self.place)

    @property
    def elsewhere(self) -> tuple[str, ...]:
        """Its other places that are in other folders than the one where it is shown."""
        folder = self.place.rpartition("/")[0]
        return tuple(path for path in self.other_places if path.rpartition("/")[0] != folder)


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

    def photos_text(self, keys: Collection[str] | None = None) -> str:
        """What to do in Apple Photos about the files that came from there (only those of ``keys``
        when given), or "" when there are none."""
        count = sum(item.from_photos and (keys is None or item.key in keys) for item in self.items)
        if not count:
            return ""
        photos, them = ("this photo is", "it") if count == 1 else ("these photos are", "them")
        return (
            f"{_count(count, 'file')} came from Apple Photos. If {photos} still in Photos, take "
            f'{them} out of the album "{photos_import.ARCHIVED_ALBUM}" there. A photo in that '
            "album looks archived and safe to delete, and the import leaves it out."
        )


@dataclass
class DeleteResult:
    records: list[str] = field(default_factory=list)  # the keys of the deletion records
    deleted: list[str] = field(default_factory=list)  # originals removed from the bucket
    thumbs_removed: int = 0
    failed: str | None = None  # the key and why the run stopped there
    not_done: list[str] = field(default_factory=list)
    leftovers: list[str] = field(default_factory=list)  # thumbnails not removed: "key: why"
    moved: list[str] = field(default_factory=list)  # moved elsewhere meanwhile: they stay
    changed: bool = False  # the catalog was written: a snapshot is due
    partly: list[str] = field(default_factory=list)  # may be partly deleted, recorded missing
    stopped: bool = False  # the person asked to stop, or the lock was lost

    @property
    def gone(self) -> set[str]:
        """The files that are not whole in the archive any more."""
        return {*self.deleted, *self.partly}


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
    wanted = list(dict.fromkeys(keys))
    if not wanted:
        raise NotFound("No file was named.")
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
    videos = live_videos(cat, found)
    found += [video for video, _photo in videos]
    live_of = {video.id: f"{photo.collection}/{photo.rel_path}" for video, photo in videos}
    kept = videos_kept(cat, {obj.id for obj in found})
    return plan_objects(cat, bucket, found, live_of=live_of, kept_videos=kept, now=now)


def plan_objects(
    cat: Catalog,
    bucket: str,
    found: Sequence[ArchivedObject],
    *,
    live_of: Mapping[int, str] | None = None,
    kept_videos: Mapping[int, str] | None = None,
    now: datetime | None = None,
) -> DeletePlan:
    """The plan that deletes exactly ``found``, objects of ``bucket``. Reads the catalog only.

    ``live_of`` gives the photo of a video that goes with it, and ``kept_videos`` the key of
    the video that stays when its photo goes, both by object id.
    """
    moment = now or _utc_now()
    region = catalog.bucket_region(bucket)
    prices = cost.prices_for(region) if region else None
    minimum = int(prices.minimum_days) if prices else _minimum_days()
    live_of, kept_videos = live_of or {}, kept_videos or {}
    shared = cat.contents_kept(bucket, (obj.id for obj in found))
    from_photos = photos_import.imported(cat, bucket, found)
    taken: set[str] = set()
    items = []
    for obj in found:
        in_bucket = obj.status != STATUS_MISSING
        uploaded = _parse_time(cat.upload_time(obj.id))
        days = None if uploaded is None else max(0, (moment - uploaded).days)
        # Without an upload time, count the whole minimum: the estimate errs high.
        remaining = 0 if not in_bucket else max(0, minimum - (days or 0))
        charge = early_charge(obj.size, remaining, prices) if prices else None
        kept = obj.sha256 in shared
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
                from_photos=obj.id in from_photos,
            )
        )
    return DeletePlan(bucket, tuple(items), minimum, prices is not None)


def fingerprint(deletion: DeletePlan) -> str:
    """Tells whether a plan holds exactly the files another one did: their keys, their content,
    every place recorded for them and whether the bucket holds them."""
    files = [
        [item.key, item.sha256, item.size, item.place, item.aliases, item.in_bucket]
        for item in deletion.items
    ]
    return hashlib.sha256(json.dumps([deletion.bucket, files]).encode()).hexdigest()


def live_videos(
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


def videos_kept(cat: Catalog, ids: set[int]) -> dict[int, str]:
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


def _write_record(s3: Any, bucket: str, group: list[Planned], moment: datetime, device: str) -> str:
    objects: list[dict[str, object]] = [
        {"key": item.key, "sha256": item.sha256, "size": item.size} for item in group
    ]
    try:
        return deletions.write(s3, bucket, moment, device, objects=objects)
    except (ClientError, BotoCoreError) as error:
        raise DeleteError(f"the deletion record could not be written ({_reason(error)})") from None


# Deleting


_reason = deletions.reason


def _versions(s3: Any, bucket: str, prefix: str, keys: Iterable[str]) -> list[dict[str, str]]:
    """Every version and delete marker at exactly ``keys``, which all start with ``prefix``."""
    wanted = set(keys)
    found: list[dict[str, str]] = []
    for page in s3.get_paginator("list_object_versions").paginate(Bucket=bucket, Prefix=prefix):
        for entry in page.get("Versions", []) + page.get("DeleteMarkers", []):
            if entry.get("Key") in wanted:
                version = str(entry.get("VersionId") or "null")
                found.append({"Key": str(entry["Key"]), "VersionId": version})
    return found


def _delete_versions(
    admin_s3: Any, bucket: str, versions: list[dict[str, str]]
) -> list[dict[str, Any]]:
    """Delete these versions. What S3 refused, as it says it."""
    errors: list[dict[str, Any]] = []
    for start in range(0, len(versions), DELETE_BATCH):
        answer = admin_s3.delete_objects(
            Bucket=bucket,
            Delete={"Objects": versions[start : start + DELETE_BATCH], "Quiet": True},
        )
        errors += answer.get("Errors") or []
    return errors


def remove_every_version(admin_s3: Any, bucket: str, key: str) -> int:
    """Remove every version of ``key``, then check that none is left. Raises DeleteError, and
    Untouched when nothing was removed for sure."""
    try:
        versions = _versions(admin_s3, bucket, key, [key])
    except (ClientError, BotoCoreError) as error:
        raise Untouched(f"its versions could not be listed ({_reason(error)})") from None
    try:
        errors = _delete_versions(admin_s3, bucket, versions)
        if errors:
            raise DeleteError(f"S3 refused to delete it ({errors[0].get('Code', 'refused')})")
        if _versions(admin_s3, bucket, key, [key]):
            raise DeleteError("S3 still holds a version of it")
    except (ClientError, BotoCoreError) as error:
        raise DeleteError(f"S3 refused to delete it ({_reason(error)})") from None
    return len(versions)


def _remove_thumbs(admin_s3: Any, bucket: str, item: Planned) -> list[str]:
    """Remove the planned thumbnails and previews of one file, with one list and one delete.
    Those not removed, as ``<key>: <why>``. Never raises for an answer of S3."""
    if not item.thumbs:
        return []
    try:
        folder = storage.thumbnail_folder(item.sha256)
        versions = _versions(admin_s3, bucket, folder, item.thumbs)
        errors = _delete_versions(admin_s3, bucket, versions)
    except (ClientError, BotoCoreError) as error:
        return [f"{key}: S3 refused to delete it ({_reason(error)})" for key in item.thumbs]
    refused = {str(one.get("Key")): one.get("Code", "refused") for one in errors}
    if not refused.keys() <= set(item.thumbs):  # it does not say which one
        refused = dict.fromkeys(item.thumbs, errors[0].get("Code", "refused"))
    return [
        f"{key}: S3 refused to delete it ({refused[key]})" for key in item.thumbs if key in refused
    ]


def check(
    deletion: DeletePlan,
    s3: Any,
    *,
    progress: Progress | None = None,
    stopped: Callable[[], bool] | None = None,
) -> list[Planned]:
    """Check every planned file against the bucket. Raises DeleteError at the first problem.
    Returns the files that the bucket holds, though the catalog recorded them missing.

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
    total = len(deletion.items)
    there = []
    with ThreadPoolExecutor(WORKERS) as pool:
        for start in range(0, total, CHECKED_TOGETHER):
            if stopped is not None and stopped():
                raise Stopped("Stopped.")
            if progress is not None:
                progress(False, start, total)
            group = deletion.items[start : start + CHECKED_TOGETHER]
            held = pool.map(lambda item: _is_held(item, deletion.bucket, s3), group)
            there += [item for item, is_held in zip(group, held, strict=True) if is_held]
    return [item for item in there if not item.in_bucket]


def _is_held(item: Planned, bucket: str, s3: Any) -> bool:
    """Whether the bucket holds the file. False when only versions are left at the key, if any,
    and records. Raises DeleteError when another file is there, or S3 does not say."""
    try:
        stored = storage.head(s3, bucket, item.key)
    except storage.StorageError as error:
        raise DeleteError(f"{item.key} could not be checked in the bucket ({error}).") from None
    if stored is None:
        return False
    if stored.sha256 != item.sha256 or stored.size != item.size:
        raise DeleteError(
            f"{item.key} in the bucket does not match the catalog (other content or size). "
            "Sync the catalog, or rebuild it with `icedepot rebuild-catalog`, and try again."
        )
    return True


def as_recorded_now(deletion: DeletePlan, cat: Catalog) -> DeletePlan:
    """The plan with each file's current catalog id. Raises DeleteError if the catalog changed.

    A sync between the plan and the delete (while the person confirms) can replace the
    bucket's records, and their ids, with another computer's. So each file is looked up again
    by key and must still have the planned SHA-256 and size, and the planned places. Thumbnails
    that another file of the bucket now shares are kept.
    """
    found = []
    for item in deletion.items:
        obj = cat.object_by_key(item.key, deletion.bucket)
        if (
            obj is None
            or (obj.sha256, obj.size) != (item.sha256, item.size)
            or places.join(*obj.place) != item.place
            or tuple(cat.alias_paths(obj.id)) != item.aliases
            or (obj.status != STATUS_MISSING) is not item.in_bucket
        ):
            raise Changed(
                f"{item.key}: the catalog changed since the plan (a sync or another run). "
                "Make the plan again."
            )
        found.append(obj.id)
    items = []
    shared = cat.contents_kept(deletion.bucket, found)
    for item, object_id in zip(deletion.items, found, strict=True):
        thumbs = () if item.sha256 in shared else item.thumbs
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
    progress: Progress | None = None,
    stopped: Callable[[], bool] | None = None,
) -> DeleteResult:
    """Delete the planned files. Raises NotConfirmed, without any call, unless ``confirmed``.

    ``s3`` (the everyday role) checks every file first (``check``). Then, for each group of
    files: their records are marked missing, those that were moved to another place meanwhile
    are left out, a deletion record names the others, ``admin_s3`` (IceDepotAdmin) removes
    every version of each original, the catalog records of those that are gone go, and then
    their thumbnails and previews. So whatever stops the run (an error or Ctrl+C), an original
    that may be gone is never recorded as verified. A thumbnail that cannot be removed is
    listed in ``leftovers`` and the run goes on. The run stops after the first group with an
    original that cannot be removed, or at the first catalog write that fails, and says which
    files were not done. ``stopped`` is asked before each group.
    Each file is first looked up again in the catalog (``as_recorded_now``). Raises
    DeleteError, with nothing written or deleted, when the catalog changed since the plan or a
    check fails, and with nothing deleted when the first record cannot be written.
    """
    if not confirmed:
        raise NotConfirmed("The delete was not confirmed, so nothing was deleted.")
    try:
        deletion = as_recorded_now(deletion, cat)
        there = check(deletion, s3, progress=progress, stopped=stopped)
    except DeleteError as error:
        raise type(error)(f"{error} Nothing was deleted.") from None
    if there:  # a delete that was cut off left them so: the plan calls them gone
        with contextlib.suppress(catalog.CatalogError):
            for item in there:
                cat.set_status(item.object_id, STATUS_VERIFIED)
        raise Changed(CHANGED)
    by = device or marker.device_name()
    result = DeleteResult()
    left = list(deletion.items)

    def record(group: list[Planned]) -> None:
        result.records.append(_write_record(s3, deletion.bucket, group, clock(), by))

    def tell(done: int) -> None:
        if progress is not None:
            progress(True, done, len(deletion.items))

    tell(0)
    with ThreadPoolExecutor(WORKERS) as pool:
        together = 1  # when S3 refuses the first file, nothing else is tried
        while left:
            if stopped is not None and stopped():
                result.stopped = True
                break
            group, left = left[:together], left[together:]
            if not _delete_group(
                group, deletion.bucket, s3, admin_s3, cat, result, pool, record, tell
            ):
                break
            together = GROUP
    result.not_done += [item.key for item in left]
    restore.forget_deleted(deletion.bucket, result.gone)
    return result


def _delete_group(
    group: list[Planned],
    bucket: str,
    s3: Any,
    admin_s3: Any,
    cat: Catalog,
    result: DeleteResult,
    pool: ThreadPoolExecutor,
    record: Callable[[list[Planned]], None],
    tell: Callable[[int], None],
) -> bool:
    """Delete some planned files. Returns False when the run must stop (``result.failed``).
    Raises DeleteError when the first record of the run cannot be written."""
    before = {}
    for item in group:
        obj = cat.object_by_key(item.key, bucket)
        before[item.key] = obj.status if obj is not None else STATUS_MISSING
    recorded = [item.object_id for item in group if before[item.key] != STATUS_MISSING]
    try:
        if recorded:
            cat.set_missing(recorded)
            result.changed = True
    except catalog.CatalogError as error:
        result.failed = f"{group[0].key}: the catalog could not be updated ({error}); not deleted"
        result.not_done += [item.key for item in group[1:]]
        return False

    # A move needs no lock. One made on this computer is refused from now on, as the files are
    # recorded missing; one of another computer shows in the bucket.
    try:
        moved = _moved_away(group, bucket, s3, cat)
    except DeleteError as error:
        _put_back(group, before, cat)
        result.failed = f"{group[0].key}: {error}; not deleted"
        result.not_done += [item.key for item in group[1:]]
        return False
    if moved:
        _put_back([item for item in group if item.key in moved], before, cat)
        result.moved += moved
        group = [item for item in group if item.key not in moved]
    if not group:
        return True
    try:
        record(group)
    except DeleteError as error:
        _put_back(group, before, cat)
        if not result.records:
            raise DeleteError(f"Nothing was deleted: {error}.") from None
        result.failed = f"{group[0].key}: {error}; not deleted"
        result.not_done += [item.key for item in group[1:]]
        return False

    def remove(item: Planned) -> DeleteError | None:
        try:
            remove_every_version(admin_s3, bucket, item.key)
        except DeleteError as error:
            return error
        return None

    gone = []
    for item, problem in zip(group, pool.map(remove, group), strict=True):
        if problem is None:
            gone.append(item)
            tell(len(result.deleted) + len(gone))
            continue
        if isinstance(problem, Untouched):
            _put_back([item], before, cat)
            text = f"{item.key}: {problem}; it was not deleted"
        elif _restored(item, bucket, s3, cat, before[item.key]):
            text = f"{item.key}: {problem}; it is still archived"
        else:
            result.partly.append(item.key)
            text = f"{item.key}: {problem}; it may be partly deleted, and stays recorded as missing"
        if result.failed is None:
            result.failed = text
        elif item.key not in result.partly:
            result.not_done.append(item.key)
    if not gone:
        return False
    result.deleted += [item.key for item in gone]
    result.changed = True
    try:
        cat.remove_objects(item.object_id for item in gone)
    except catalog.CatalogError as error:
        result.failed = (
            f"{gone[0].key}: deleted from the bucket, but its catalog records could not be removed "
            f"({error}); they stay, marked missing"
        )
        result.leftovers.extend(
            f"{thumb}: not deleted, because the records of {item.key} could not be removed"
            for item in gone
            for thumb in item.thumbs
        )
        return False
    for item, leftovers in zip(
        gone, pool.map(lambda item: _remove_thumbs(admin_s3, bucket, item), gone), strict=True
    ):
        result.leftovers += leftovers
        result.thumbs_removed += len(item.thumbs) - len(leftovers)
    return result.failed is None


def _moved_away(group: list[Planned], bucket: str, s3: Any, cat: Catalog) -> list[str]:
    """The keys of the files that are not shown any more where the person saw them. Raises
    DeleteError when that cannot be told."""
    try:
        followed = moves.catch_up(s3, bucket, cat)
    except catalog.CatalogError as error:
        raise DeleteError(f"the catalog could not be updated ({error})") from None
    if followed.incomplete:
        raise DeleteError(f"moves could not be read ({'; '.join(followed.problems)})")
    found = [(item, cat.object_by_key(item.key, bucket)) for item in group]
    return [
        item.key for item, obj in found if obj is not None and places.join(*obj.place) != item.place
    ]


def _put_back(group: list[Planned], before: dict[str, str], cat: Catalog) -> None:
    """Give files that were not touched their status back."""
    for item in group:
        if before[item.key] != STATUS_MISSING:
            with contextlib.suppress(catalog.CatalogError):
                cat.set_status(item.object_id, before[item.key])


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

    Raises NotConfirmed, MarkerError (the lock cannot be taken), Changed or NotCertain (see
    ``settle``) before anything is deleted, and DeleteError when a check fails or the deletion
    record cannot be written. Snapshot and lock problems
    after the delete are returned as warnings.
    """
    if not confirmed:
        raise NotConfirmed("The delete was not confirmed, so nothing was deleted.")
    held = marker.acquire(s3, deletion.bucket)
    try:
        with held.keep_alive():
            with open_catalog() as cat:
                settle(s3, deletion.bucket, held, cat)
            outcome = _delete_and_save(deletion, held, s3, admin_s3, open_catalog)
    except BaseException:
        release_lock(held, None, deletion.bucket)
        raise
    warning = release_lock(held, outcome.saved, deletion.bucket)
    if warning:
        outcome.warnings.append(warning)
    return outcome


def settle(s3: Any, bucket: str, held: marker.Held, cat: Catalog) -> None:
    """Under the archive lock, make sure ``cat`` knows every place that a computer recorded: one
    that is not known would not keep a file. Raises Changed or NotCertain."""
    try:
        if not sync.settle(s3, bucket, held, cat):
            raise Changed(CHANGED)
    except sync.NewerRecords as error:
        raise NewerRecords(f"Nothing was deleted: {error}.") from None
    except sync.SyncError as error:
        raise NotCertain(f"The bucket could not be read: {error}. Nothing was deleted.") from None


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
        settled = sync.save_under_lock(s3, deletion.bucket, held, deleting=True)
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
            lines.append(f"  IceDepot shows it as {item.shown_at}")
        if item.live_of:
            lines.append(f"  the video of the Live Photo {item.live_of}, deleted with it")
        if item.video_kept:
            lines.append(
                f"  its short video, {item.video_kept}, is not deleted: it stays in the archive"
            )
        lines.extend(f"  also recorded at {other}" for other in item.other_places)
        if item.thumbs:
            lines.append(f"  with its {things(len(item.thumbs))}")
        elif item.thumbs_kept:
            lines.append("  its thumbnails stay: another archived file has the same content")
        lines.extend(
            f"  not deleted: {key} is recorded as its thumbnail but is not one"
            for key in item.refused
        )
    return lines
