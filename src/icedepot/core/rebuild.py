# SPDX-License-Identifier: Apache-2.0
"""Rebuild the catalog from the bucket (SPEC 7 and 8): `icedepot rebuild-catalog`.

The new catalog is built in memory: from the newest usable snapshot (or none), then every
manifest whose batch it does not hold yet, then objects under ``data/`` that are in no
manifest, recovered from their object metadata. Everything found is recorded in the bucket
being read. Objects of that bucket recorded as verified that it no longer holds become
``missing``, except those named in a deletion record under ``_deletions/`` (deleted from the
archive on purpose), whose records are removed. Objects of other buckets that a snapshot holds
keep their own bucket and status. Thumbnails are matched by content. Files moved in the Folders
page are shown where the records under ``_moves/`` say (``core.moves``). The bucket is only listed
and read: nothing in it is written or deleted.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from icedepot.core import catalog, deletions, media, moves, snapshot, storage
from icedepot.core.catalog import (
    STATUS_MISSING,
    STATUS_UPLOADING,
    STATUS_VERIFIED,
    ArchivedObject,
    Catalog,
)

DATA_PREFIX = "data/"
REBUILT_SOURCE = "(rebuilt from the bucket)"
THUMB_VARIANTS = storage.STORED_VARIANTS

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_BATCH_TIME = re.compile(r"^(\d{8}T\d{6}Z)-")
_MANIFEST = re.compile(r"^_manifests/(.+)\.jsonl\.gz$")
_THUMB = re.compile(
    r"^_thumbs/[0-9a-f]{2}/([0-9a-f]{64})/(" + "|".join(THUMB_VARIANTS) + r")\.(?:webp|mp4)$"
)
_MEDIA_KINDS = frozenset({media.PHOTO, media.VIDEO, media.OTHER})


class RebuildError(Exception):
    """The rebuild cannot be done. Nothing was changed."""


@dataclass(frozen=True)
class Listed:
    key: str
    size: int
    modified: str


@dataclass
class RebuildResult:
    catalog: Catalog
    base: str | None = None  # the snapshot key the rebuild started from
    unusable_snapshots: list[str] = field(default_factory=list)
    manifests_read: int = 0
    objects_from_manifests: int = 0
    aliases: int = 0
    paths_removed: int = 0  # left out: removed by the user
    recovered: int = 0
    thumbnails_matched: int = 0
    moved: int = 0  # shown in another place than the one they were archived from
    problems: list[str] = field(default_factory=list)
    unrecoverable: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)  # left out: deleted from the archive

    @property
    def clean(self) -> bool:
        return not (self.unusable_snapshots or self.problems or self.unrecoverable or self.missing)


def _list(s3: Any, bucket: str, prefix: str) -> Iterator[Listed]:
    try:
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
            for item in page.get("Contents", []):
                yield Listed(str(item["Key"]), int(item.get("Size", 0)), deletions.received(item))
    except (ClientError, BotoCoreError) as error:
        raise RebuildError(f"The bucket could not be listed under {prefix}: {error}") from None


def _batch_time(batch_id: str, fallback: str) -> str:
    match = _BATCH_TIME.match(batch_id)
    if match is None:
        return fallback or datetime.now(UTC).isoformat(timespec="seconds")
    moment = datetime.strptime(match.group(1) + "+0000", "%Y%m%dT%H%M%SZ%z")
    return moment.isoformat(timespec="seconds")


def batch_moment(batch_id: str | None) -> datetime | None:
    """When the run started, from its id. None when the id does not say."""
    match = _BATCH_TIME.match(batch_id or "")
    if match is None:
        return None
    return datetime.strptime(match.group(1) + "+0000", "%Y%m%dT%H%M%SZ%z")


def _base(
    s3: Any, bucket: str, result_problems: list[str], use_snapshots: bool, named: str | None
) -> tuple[Catalog, str | None]:
    if named is not None:
        try:
            return snapshot.read(s3, bucket, named), named
        except snapshot.SnapshotError as error:
            raise RebuildError(f"The snapshot {named} cannot be used: {error}") from None
    if use_snapshots:
        try:
            snapshots = snapshot.list_snapshots(s3, bucket)
        except snapshot.SnapshotError as error:
            raise RebuildError(str(error)) from None
        for snap in reversed(snapshots):
            try:
                return snapshot.read(s3, bucket, snap.key), snap.key
            except snapshot.SnapshotError as error:
                result_problems.append(f"{snap.key}: {error}")
    return catalog.open_in_memory(), None


def unknown_runs(s3: Any, bucket: str, cat: Catalog) -> list[str]:
    """The manifests of archive runs that ``cat`` does not know, or knows only from the details
    of their files. One that can never be read records nothing, so it is left out. Raises
    RebuildError when S3 does not answer."""
    known = cat.batch_ids() - cat.batches_without_manifest(bucket)
    found = []
    for listed in _list(s3, bucket, storage.MANIFEST_PREFIX):
        match = _MANIFEST.match(listed.key)
        if match is None or match.group(1) in known:
            continue
        try:
            storage.read_manifest(s3.get_object(Bucket=bucket, Key=listed.key)["Body"].read())
        except (ClientError, BotoCoreError) as error:
            raise RebuildError(f"{listed.key} could not be read: {error}") from None
        except (OSError, EOFError, ValueError):
            continue
        found.append(listed.key)
    return found


def rebuild(
    s3: Any,
    bucket: str,
    *,
    use_snapshots: bool = True,
    snapshot_key: str | None = None,
    base: Catalog | None = None,
    base_name: str | None = None,
) -> RebuildResult:
    """Build a new catalog from the bucket, in memory. Raises RebuildError when it cannot.

    ``base`` (an in-memory catalog, for example a copy of the local one) is used as the start
    instead of a snapshot; it is changed in place and returned in the result, named
    ``base_name``. The result of such a merge is saved for every computer, and nothing looks
    again later: so it stops when S3 does not hand over a manifest or a deletion record.
    """
    unusable: list[str] = []
    if base is not None:
        cat, start = base, base_name
    else:
        cat, start = _base(s3, bucket, unusable, use_snapshots, snapshot_key)
    result = RebuildResult(cat, start, unusable)
    try:
        data = {item.key: item for item in _list(s3, bucket, DATA_PREFIX)}
        manifests = sorted(_list(s3, bucket, storage.MANIFEST_PREFIX), key=lambda m: m.key)
        thumbs = list(_list(s3, bucket, storage.THUMBS_PREFIX))
        records = deletions.read(s3, bucket)
        if records.incomplete and base is not None:
            raise RebuildError(f"{'; '.join(records.problems)}.")
        result.problems += records.problems
        moved = moves.read(s3, bucket)
        result.problems += moved.problems
        _Builder(s3, bucket, cat, result, strict=base is not None).run(
            data, manifests, thumbs, records
        )
        moves.apply(cat, bucket, moved, {key: item.modified for key, item in data.items()})
        result.moved = cat.moved_count(bucket)
    except BaseException:
        cat.close()
        raise
    return result


class _Builder:
    def __init__(
        self, s3: Any, bucket: str, cat: Catalog, result: RebuildResult, *, strict: bool
    ) -> None:
        self.strict = strict
        self.s3 = s3
        self.bucket = bucket
        self.cat = cat
        self.result = result
        self.batches = cat.batch_ids()
        # Runs cut off before their manifest: when it is there now, it is still to be read.
        self.unread = cat.batches_without_manifest(bucket)
        # Paths the user removed, by (key, collection, path).
        self.removed: dict[tuple[str, str, str], deletions.RemovedPath] = {}
        self.left_out: set[tuple[str, str, str]] = set()
        # Keys that several runs uploaded: a file deleted from the archive, and archived again
        # later. The lines after the first one, with their runs.
        self.again: dict[str, list[tuple[dict[str, Any], str]]] = {}
        # Keys whose record may be the one of a deleted file: only the object can tell.
        self.unsure: set[str] = set()
        self.received: dict[str, str] = {}  # when S3 got the manifest of each run
        # What older manifests say of a key is about a file that is not there any more.
        self.since: dict[str, str] = {}
        self.deleted: dict[str, str] = {}  # when that file was deleted

    def run(
        self,
        data: dict[str, Listed],
        manifests: list[Listed],
        thumbs: list[Listed],
        records: deletions.Records | None = None,
    ) -> None:
        records = records or deletions.Records()
        aliases: list[dict[str, Any]] = []
        for manifest in manifests:
            if (match := _MANIFEST.match(manifest.key)) is not None:
                self.received[match.group(1)] = manifest.modified
        for manifest in manifests:
            aliases += self._manifest(manifest)
        # Before the other paths: they can be paths of these objects. Those are read only once, so
        # their object must be there then.
        named = {line["key"] for line in aliases}
        for item in data.values():
            if self.cat.object_by_key(item.key, self.bucket) is None:
                self._recover(item, needed=item.key in named)
        self._start_again(data, records)
        self._settle_contents(data)
        self.removed = records.removed()
        for removed in self.removed.values():
            self._drop_path(removed)
        for line in aliases:
            self._alias(line)
        self.result.paths_removed = len(self.left_out)
        for obj in self.cat.all_objects():
            if obj.bucket != self.bucket or obj.key in data:
                continue
            if obj.key in records.keys:
                self.cat.remove_object(obj.id)
                self.result.deleted.append(obj.key)
            elif obj.status == STATUS_VERIFIED:
                self.cat.set_status(obj.id, STATUS_MISSING)
                self.result.missing.append(obj.key)
        self._thumbnails(thumbs)

    # Manifests

    def _manifest(self, listed: Listed) -> list[dict[str, Any]]:
        match = _MANIFEST.match(listed.key)
        if match is None:
            return []
        batch_id = match.group(1)
        if batch_id in self.batches and batch_id not in self.unread:
            return []
        try:
            body = self.s3.get_object(Bucket=self.bucket, Key=listed.key)["Body"].read()
            lines = storage.read_manifest(body)
        except (ClientError, BotoCoreError) as error:
            if self.strict:
                raise RebuildError(f"{listed.key} could not be read: {error}.") from None
            self.result.problems.append(f"{listed.key}: cannot be read ({error})")
            return []
        except (OSError, EOFError, ValueError) as error:
            self.result.problems.append(f"{listed.key}: not a valid manifest ({error})")
            return []
        objects: list[dict[str, Any]] = []
        aliases: list[dict[str, Any]] = []
        for number, line in enumerate(lines, start=1):
            kind = line.get("type") if isinstance(line, dict) else None
            if kind == "object" and _valid_object(line):
                objects.append(line)
            elif kind == "alias" and _valid_alias(line):
                aliases.append(line)
            else:
                self.result.problems.append(f"{listed.key} line {number}: missing or wrong field")
        self.result.manifests_read += 1
        first = (objects or aliases or [{}])[0]
        self.cat.record_batch(
            batch_id,
            source=REBUILT_SOURCE,
            collection=str(first.get("collection", "")),
            started_at=_batch_time(batch_id, listed.modified),
            bucket=self.bucket,
            files=len(objects),
            size=sum(int(line["size"]) for line in objects),
            report=json.dumps({"rebuilt_from": listed.key}),
        )
        self.batches.add(batch_id)
        for line in objects:
            self._object(line, batch_id)
        self.unread.discard(batch_id)
        return [dict(line, batch_id=batch_id) for line in aliases]

    def _object(self, line: dict[str, Any], batch_id: str) -> None:
        found = self.cat.object_by_key(line["key"], self.bucket)
        if found is None:
            self._add(line, batch_id)
        elif found.sha256 == line["sha256"] and (
            found.batch_id in self.unread or found.status == STATUS_UPLOADING
        ):
            self._complete(found, line, batch_id)
        else:
            self.again.setdefault(line["key"], []).append((line, batch_id))

    def _complete(self, found: ArchivedObject, line: dict[str, Any], batch_id: str) -> None:
        """Replace what an object said of itself by the line of its manifest: that one has the
        name the file was found under, its camera and where it was taken."""
        others = self.cat.aliases_of(found.id)
        self.cat.remove_object(found.id)
        self._add(line, batch_id)
        again = self.cat.object_by_key(found.key, self.bucket)
        if again is None:  # pragma: no cover - just added
            return
        for other in others:
            self.cat.add_alias(again.id, *other)
        if found.shown_collection is not None:  # moved meanwhile
            self.cat.set_places(self.bucket, [(found.key, *found.place)])

    def _start_again(self, data: dict[str, Listed], records: deletions.Records) -> None:
        """For each key that was deleted, and archived again since: keep the newest record, and
        only the paths recorded since the delete."""
        for key in records.keys:
            found = self.cat.object_by_key(key, self.bucket)
            if key not in data or found is None:
                continue
            first = self.received.get(found.batch_id or "", "")
            lines = self.again.get(key, [])
            # When S3 got the object, not a manifest: the one of a run cut off can come much later.
            uploaded = data[key].modified
            deleted = records.since(key, uploaded)
            if not deleted:
                continue
            self.deleted[key] = deleted
            self.since[key] = uploaded  # what came earlier is about the file before
            if not first:
                self.unsure.add(key)
            if not first or first >= uploaded:
                continue
            kept = [
                (collection, path, batch_id, mtime_ns)
                for collection, path, batch_id, mtime_ns in self.cat.aliases_of(found.id)
                if self.received.get(batch_id or "", deleted) >= deleted
            ]
            self.cat.remove_object(found.id)
            newer = [one for one in lines if self.received[one[1]] >= uploaded]
            if newer:
                self._add(*max(newer, key=lambda one: self.received[one[1]]))
            else:  # its run ended before it wrote its manifest
                self._recover(data[key], needed=True)
            again = self.cat.object_by_key(key, self.bucket)
            if again is not None and again.sha256 == found.sha256:
                for alias in kept:
                    self.cat.add_alias(again.id, *alias)

    def _settle_contents(self, data: dict[str, Listed]) -> None:
        """For each key that was archived again with other content, keep the record of what the
        bucket holds now. The other one would call files archived that are not."""
        for key in dict.fromkeys([*self.again, *sorted(self.unsure)]):
            lines = self.again.get(key, [])
            found = self.cat.object_by_key(key, self.bucket)
            if key not in data or found is None:
                continue
            same_content = all(line["sha256"] == found.sha256 for line, _ in lines)
            if same_content and key not in self.unsure:
                continue
            try:
                stored = storage.head(self.s3, self.bucket, key)
            except storage.StorageError as error:
                raise RebuildError(f"{key} could not be checked: {error}.") from None
            sha256 = stored.sha256 if stored is not None else None
            same = [one for one in lines if one[0]["sha256"] == sha256]
            if found.sha256 != sha256:
                self.cat.remove_object(found.id)  # with its other paths: they had that content
                if same:
                    self._add(*same[-1])
                else:
                    self._recover(data[key], needed=True)
            self.since[key] = data[key].modified

    def _add(self, line: dict[str, Any], batch_id: str) -> None:
        added = self.cat.add_object(
            bucket=self.bucket,
            key=line["key"],
            collection=line["collection"],
            rel_path=line["rel_path"],
            size=line["size"],
            sha256=line["sha256"],
            mtime_ns=line["mtime_ns"],
            status=STATUS_VERIFIED,
            batch_id=batch_id,
            storage_class=_text(line.get("storage_class")),
            s3_checksum=_text(line.get("crc64nvme")),
            version_id=_text(line.get("version_id")),
            mime=None,
        )
        self.result.objects_from_manifests += 1
        found = _media(line.get("media"))
        if found is not None:
            self.cat.set_media(added.id, found)
        for thumb in line.get("thumbs") or []:
            if not (
                isinstance(thumb, dict)
                and isinstance(thumb.get("variant"), str)
                and isinstance(thumb.get("key"), str)
                and _is_int(thumb.get("bytes"))
            ):
                continue
            # A manifest is data a stolen everyday sign-in can write: only the standard key
            # of the object's own content is recorded (archive delete removes these keys).
            if not storage.is_thumbnail_key(line["sha256"], thumb["variant"], thumb["key"]):
                self.result.problems.append(
                    f"{line['key']}: thumbnail record with an unexpected key, not kept: "
                    f"{thumb['variant']} {thumb['key']}"
                )
                continue
            self.cat.add_thumb(added.id, thumb["variant"], thumb["key"], thumb["bytes"])

    def _alias(self, line: dict[str, Any]) -> None:
        target = self.cat.object_by_key(line["key"], self.bucket)
        if target is not None and not counts(
            line,
            target.sha256,
            self.received.get(line["batch_id"], ""),
            self.deleted.get(line["key"], ""),
            self.since.get(line["key"], ""),
        ):
            return
        if target is None:
            self.result.problems.append(
                f"alias {line['collection']}/{line['rel_path']}: its object {line['key']} "
                "is not in the bucket's records"
            )
            return
        if self.cat.has_alias(target.id, line["collection"], line["rel_path"]):
            return
        path = (line["key"], line["collection"], line["rel_path"])
        if path in self.removed and self._is_removed(line["batch_id"], self.removed[path]):
            self.left_out.add(path)
            return
        self.left_out.discard(path)
        self.cat.add_alias(
            target.id,
            line["collection"],
            line["rel_path"],
            line["batch_id"],
            line.get("mtime_ns"),
        )
        self.result.aliases += 1

    def _is_removed(self, batch_id: str | None, removed: deletions.RemovedPath) -> bool:
        return removed.includes(self.received.get(batch_id or "", ""), batch_moment(batch_id))

    def _drop_path(self, removed: deletions.RemovedPath) -> None:
        """Take a path the user removed out of the base catalog, unless a later archive run
        recorded it again."""
        target = self.cat.object_by_key(removed.key, self.bucket)
        if target is None:
            return
        batches = self.cat.alias_batches(target.id, removed.collection, removed.rel_path)
        if batches and all(self._is_removed(batch, removed) for batch in batches):
            self.cat.remove_alias(target.id, removed.collection, removed.rel_path)
            self.left_out.add(removed.path)

    # Objects in no manifest

    def _recover(self, item: Listed, needed: bool = False) -> None:
        """Record an object by its own details. When S3 does not give them, that is a problem of
        the result, or a RebuildError when they are ``needed``: an earlier record is wrong."""
        try:
            stored = storage.head(self.s3, self.bucket, item.key)
        except storage.StorageError as error:
            if needed:
                raise RebuildError(f"{item.key} could not be checked: {error}.") from None
            self.result.problems.append(f"{item.key}: cannot be checked ({error})")
            return
        parts = item.key[len(DATA_PREFIX) :].split("/", 1)
        sha256 = stored.sha256 if stored is not None else None
        mtime = (stored.mtime if stored is not None else None) or ""
        if (
            stored is None
            or sha256 is None
            or not _SHA256.match(sha256)
            or len(parts) != 2
            or not all(parts)
            or not mtime.isdigit()
        ):
            self.result.unrecoverable.append(item.key)
            return
        collection, rel_path = parts
        batch_id = stored.batch_id
        if batch_id is not None and batch_id not in self.batches:
            self.cat.record_batch(
                batch_id,
                source=REBUILT_SOURCE,
                collection=collection,
                started_at=_batch_time(batch_id, item.modified),
                bucket=self.bucket,
                report=catalog.FROM_METADATA,
            )
            self.batches.add(batch_id)
        added = self.cat.add_object(
            bucket=self.bucket,
            key=item.key,
            collection=collection,
            rel_path=rel_path,
            size=item.size,
            sha256=sha256,
            mtime_ns=int(mtime),
            status=STATUS_VERIFIED,
            batch_id=batch_id,
            storage_class=stored.storage_class,
            s3_checksum=stored.crc64nvme,
            version_id=stored.version_id,
        )
        self.result.recovered += 1
        kind = media.kind_of(rel_path)
        if kind == media.OTHER:
            if media.is_pdf(rel_path):
                # A PDF keeps its record of kind other with the file date, as the archive gave it.
                found_pdf = media.Media(
                    kind, captured_at=media.file_date(int(mtime)), captured_from=media.FROM_FILE
                )
                self.cat.set_media(added.id, found_pdf)
            return
        captured = stored.captured
        if captured:
            source = media.FROM_EXIF if kind == media.PHOTO else media.FROM_VIDEO
            found = media.Media(kind, captured_at=captured, captured_from=source)
        else:
            found = media.Media(
                kind, captured_at=media.file_date(int(mtime)), captured_from=media.FROM_FILE
            )
        self.cat.set_media(added.id, found)

    # Thumbnails

    def _thumbnails(self, thumbs: list[Listed]) -> None:
        by_sha: dict[str, list[tuple[str, Listed]]] = {}
        for item in thumbs:
            match = _THUMB.match(item.key)
            if match is not None and storage.is_thumbnail_key(
                match.group(1), match.group(2), item.key
            ):
                by_sha.setdefault(match.group(1), []).append((match.group(2), item))
        # Every variant found and not recorded yet, also for an object that has others: a
        # catalog synced by an older IceDepot left out the variants it did not know.
        recorded = self.cat.recorded_variants(self.bucket)
        for obj in self.cat.all_objects():
            if obj.id not in recorded:
                continue
            for variant, item in by_sha.get(obj.sha256, []):
                if variant not in recorded[obj.id]:
                    self.cat.add_thumb(obj.id, variant, item.key, item.size)
                    self.result.thumbnails_matched += 1


def counts(
    line: dict[str, Any], sha256: str | None, received: str, deleted: str, uploaded: str
) -> bool:
    """Whether the line for another path is about the file that is at its key now, and not about
    an earlier one.

    ``received`` is when S3 got the manifest. When there was an earlier file, ``deleted`` is when
    it was deleted ("": not known) and ``uploaded`` when S3 got the one of now. A computer that
    does not know of the delete yet can record a path between the two. Then the content tells,
    and a manifest of an IceDepot that did not record it does not count.
    """
    if line.get("sha256") is None:
        return received >= uploaded
    return bool(line["sha256"] == sha256) and received >= deleted


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _valid_object(line: dict[str, Any]) -> bool:
    return (
        isinstance(line.get("key"), str)
        and line["key"].startswith(DATA_PREFIX)
        and isinstance(line.get("collection"), str)
        and isinstance(line.get("rel_path"), str)
        and _is_int(line.get("size"))
        and line["size"] >= 0
        and isinstance(line.get("sha256"), str)
        and _SHA256.match(line["sha256"]) is not None
        and _is_int(line.get("mtime_ns"))
    )


def _valid_alias(line: dict[str, Any]) -> bool:
    mtime = line.get("mtime_ns")
    return (
        isinstance(line.get("key"), str)
        and isinstance(line.get("collection"), str)
        and isinstance(line.get("rel_path"), str)
        and (mtime is None or _is_int(mtime))
    )


def _media(value: object) -> media.Media | None:
    if not isinstance(value, dict) or value.get("kind") not in _MEDIA_KINDS:
        return None

    def number(name: str) -> float | None:
        found = value.get(name)
        if isinstance(found, bool) or not isinstance(found, int | float):
            return None
        return float(found)

    def whole(name: str) -> int | None:
        found = value.get(name)
        return found if _is_int(found) else None

    return media.Media(
        kind=str(value["kind"]),
        captured_at=_text(value.get("captured_at")),
        captured_from=_text(value.get("captured_from")),
        width=whole("width"),
        height=whole("height"),
        duration_s=number("duration_s"),
        camera=_text(value.get("camera")),
        lens=_text(value.get("lens")),
        lat=number("lat"),
        lon=number("lon"),
    )
