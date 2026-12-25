# SPDX-License-Identifier: Apache-2.0
"""Catalog snapshots in the bucket (SPEC 7 and 8).

A snapshot is a gzip copy of the catalog's part for one bucket (``Catalog.bucket_copy``: that
bucket's records only) under ``_catalog/`` of that bucket, in STANDARD, written
only where no object exists (safety rule 3). The newest 10 are kept. Only keys that match the
snapshot name are ever removed, and only under ``_catalog/``: nothing under ``data/`` is
written or deleted here.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import zlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from icedepot.core import auth, catalog, storage

PREFIX = "_catalog/"
KEEP = 10
MAX_IMAGE_BYTES = 4 * 1000**3
META_CATALOG_VERSION = "icedepot-catalog-version"
META_OBJECTS = "icedepot-objects"
META_GENERATION = "icedepot-generation"
META_DELETIONS = "icedepot-deletions"  # how many deletion records the catalog takes in
GZIP = "application/gzip"

_NAME = re.compile(r"^_catalog/catalog-(\d{8}T\d{6}Z)-[0-9a-f]{6}\.sqlite\.gz$")


class SnapshotError(Exception):
    """A snapshot could not be saved, listed or read. The message says why."""


@dataclass(frozen=True)
class Snapshot:
    key: str
    size: int

    @property
    def saved_at(self) -> str:
        """The UTC time in the name, as ISO 8601 text."""
        match = _NAME.match(self.key)
        if match is None:  # pragma: no cover - listed snapshots always match
            return ""
        moment = datetime.strptime(match.group(1) + "+0000", "%Y%m%dT%H%M%SZ%z")
        return moment.isoformat(timespec="seconds")


@dataclass
class Saved:
    """What a save did. ``unchanged`` means the newest snapshot already holds this catalog."""

    key: str
    unchanged: bool = False
    generation: int | None = None
    sha256: str | None = None  # of the uncompressed catalog the snapshot holds
    removed: list[str] = field(default_factory=list)
    removal_error: str | None = None


def is_snapshot_key(key: str) -> bool:
    return _NAME.match(key) is not None


def snapshot_key(now: datetime | None = None) -> str:
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    return f"{PREFIX}catalog-{moment:%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}.sqlite.gz"


def _explain(error: ClientError | BotoCoreError, what: str) -> str:
    if isinstance(error, BotoCoreError):
        return auth.no_answer(error)
    code = str(error.response.get("Error", {}).get("Code", ""))
    if code in ("AccessDenied", "403"):
        return f"S3 refused to {what} (AccessDenied)"
    return f"S3 refused to {what} ({code or 'unknown error'})"


def list_snapshots(s3: Any, bucket: str) -> list[Snapshot]:
    """Every snapshot in the bucket, oldest first. Other keys under ``_catalog/`` are left out."""
    found: list[Snapshot] = []
    try:
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=PREFIX):
            for item in page.get("Contents", []):
                key = str(item["Key"])
                if is_snapshot_key(key):
                    found.append(Snapshot(key, int(item.get("Size", 0))))
    except (ClientError, BotoCoreError) as error:
        raise SnapshotError(_explain(error, "list the catalog snapshots")) from None
    return sorted(found, key=lambda snap: snap.key)


def _stored(s3: Any, bucket: str, key: str) -> tuple[str | None, int | None, int | None]:
    """The snapshot's ``icedepot-sha256``, ``icedepot-generation`` and ``icedepot-deletions``,
    when it has them."""
    try:
        answer = s3.head_object(Bucket=bucket, Key=key)
    except (ClientError, BotoCoreError):
        return None, None, None
    meta = {str(k).lower(): str(v) for k, v in (answer.get("Metadata") or {}).items()}
    return meta.get(storage.META_SHA256), _number(meta, META_GENERATION), taken_in(answer)


def _number(meta: dict[str, str], name: str) -> int | None:
    value = meta.get(name, "")
    return int(value) if value.isdigit() else None


def taken_in(answer: dict[str, Any]) -> int | None:
    """How many deletion records the snapshot of this HeadObject answer takes in. None when an
    older IceDepot saved it."""
    meta = {str(k).lower(): str(v) for k, v in (answer.get("Metadata") or {}).items()}
    return _number(meta, META_DELETIONS)


def save(
    s3: Any,
    bucket: str,
    cat: catalog.Catalog,
    *,
    keep: int = KEEP,
    now: datetime | None = None,
    generation_after: int = 0,
    deleted: int = 0,
) -> Saved:
    """Save a snapshot of the catalog's part for ``bucket``, unless the newest one holds it.

    A new snapshot gets the generation one above the highest of ``generation_after`` (the
    generation in ``icedepot.json``) and the newest snapshot's. Then the snapshots older than
    the newest ``keep`` are removed. ``deleted`` is the number of deletion records that the
    catalog takes in. Raises SnapshotError when the snapshot cannot be saved;
    a failed removal is only reported in the result.
    """
    image = cat.bucket_image(bucket)
    digest = hashlib.sha256(image).hexdigest()
    existing = list_snapshots(s3, bucket)
    newest_sha, newest_generation, newest_deleted = (
        _stored(s3, bucket, existing[-1].key) if existing else (None, None, None)
    )
    if existing and newest_sha == digest and (newest_deleted or 0) == deleted:
        saved = Saved(existing[-1].key, unchanged=True, generation=newest_generation, sha256=digest)
    else:
        generation = max(generation_after, newest_generation or 0) + 1
        key = snapshot_key(now)
        data = storage.gzip_bytes(image)
        try:
            s3.put_object(
                Bucket=bucket,
                Key=key,
                Body=data,
                StorageClass=storage.STANDARD,
                ContentType=GZIP,
                Metadata={
                    storage.META_SHA256: digest,
                    META_CATALOG_VERSION: str(catalog.SCHEMA_VERSION),
                    META_OBJECTS: str(cat.object_count(bucket)),
                    META_GENERATION: str(generation),
                    META_DELETIONS: str(deleted),
                    storage.META_SCHEMA: storage.LAYOUT_VERSION,
                },
                ChecksumCRC64NVME=storage.crc64nvme_b64(storage.crc64nvme(data)),
                IfNoneMatch="*",
            )
        except (ClientError, BotoCoreError) as error:
            raise SnapshotError(_explain(error, "store the catalog snapshot")) from None
        saved = Saved(key, generation=generation, sha256=digest)
        existing.append(Snapshot(key, len(data)))
    saved.removed, saved.removal_error = _remove_old(s3, bucket, existing, keep)
    return saved


def newest(s3: Any, bucket: str) -> tuple[Snapshot, int | None] | None:
    """The newest snapshot and its ``icedepot-generation`` (None when it has none), or None.

    Raises SnapshotError when the snapshots cannot be listed.
    """
    existing = list_snapshots(s3, bucket)
    if not existing:
        return None
    return existing[-1], _stored(s3, bucket, existing[-1].key)[1]


def _remove_old(
    s3: Any, bucket: str, snapshots: list[Snapshot], keep: int
) -> tuple[list[str], str | None]:
    old = sorted(snapshots, key=lambda snap: snap.key)[: max(0, len(snapshots) - keep)]
    removed: list[str] = []
    for snap in old:
        try:
            delete_snapshot(s3, bucket, snap.key)
        except SnapshotError as error:
            return removed, str(error)
        removed.append(snap.key)
    return removed, None


def delete_snapshot(s3: Any, bucket: str, key: str) -> None:
    """Remove one old snapshot. Refuses any key that is not a snapshot under ``_catalog/``."""
    if not is_snapshot_key(key):
        raise SnapshotError(f"{key} is not a catalog snapshot; it was not removed.")
    try:
        s3.delete_object(Bucket=bucket, Key=key)
    except (ClientError, BotoCoreError) as error:
        raise SnapshotError(_explain(error, f"remove the old snapshot {key}")) from None


def read(s3: Any, bucket: str, key: str) -> catalog.Catalog:
    """Download a snapshot and open it as an in-memory catalog, after checking it.

    Raises SnapshotError when it cannot be read, is not gzip, or is not a usable catalog.
    """
    if not is_snapshot_key(key):
        raise SnapshotError(f"{key} is not a catalog snapshot name (_catalog/catalog-….sqlite.gz).")
    try:
        body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    except (ClientError, BotoCoreError) as error:
        raise SnapshotError(_explain(error, f"read {key}")) from None
    image = _gunzip(body, key)
    try:
        return catalog.from_image(image, key)
    except catalog.CatalogError as error:
        raise SnapshotError(str(error)) from None


def _gunzip(data: bytes, key: str) -> bytes:
    unzip = zlib.decompressobj(wbits=31)
    try:
        image = unzip.decompress(data, MAX_IMAGE_BYTES)
    except zlib.error:
        raise SnapshotError(f"{key} is not a gzip file.") from None
    if unzip.unconsumed_tail:
        raise SnapshotError(f"{key} is larger than {MAX_IMAGE_BYTES} bytes once unzipped.")
    if not unzip.eof:
        raise SnapshotError(f"{key} is cut short (incomplete gzip file).")
    return image
