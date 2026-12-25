# SPDX-License-Identifier: Apache-2.0
"""Deletion records under ``_deletions/`` (specs/archive-delete).

Deleting from the archive writes one small JSON file per group of files, before they are
removed, naming them. Manifests under ``_manifests/`` are never replaced, so they still
list those files: a catalog rebuild or merge reads the records and leaves a file out instead
of listing it as missing, when the bucket no longer holds it. When the file was archived again
since, what older manifests say of it is left out too.

Removing one other path of an archived file (``core.remove_path``) writes the same kind of
file, with no deleted object and the path under ``paths``. The path is then left out of a
rebuild or merge, unless an archive run after the removal recorded it again. Older IceDepot
versions read such a file as a deletion of nothing.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

PREFIX = "_deletions/"
KIND = "icedepot-deletion"
VERSION = 1

READERS = 8  # records read at the same time

_KEY_TAKEN = frozenset({"PreconditionFailed", "412"})


def reason(error: Exception) -> str:
    """A short reason for an AWS error: its code, or the kind of error."""
    if isinstance(error, ClientError):
        return str(error.response.get("Error", {}).get("Code", "")) or "refused"
    return type(error).__name__


def write(
    s3: Any,
    bucket: str,
    moment: datetime,
    device: str,
    *,
    objects: Iterable[dict[str, object]] = (),
    paths: Iterable[tuple[str, str, str]] = (),
) -> str:
    """Write a record: the deleted ``objects``, and the ``paths`` taken out of the records, each
    as (key, collection, path). Its key. Raises ClientError or BotoCoreError."""
    document: dict[str, object] = {
        "kind": KIND,
        "version": VERSION,
        "deleted_at": moment.isoformat(timespec="seconds"),
        "device": device,
        "objects": list(objects),
    }
    listed = [
        {"key": key, "collection": collection, "rel_path": path} for key, collection, path in paths
    ]
    if listed:
        document["paths"] = listed
    key = f"{PREFIX}{moment.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}.json"
    try:
        s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=json.dumps(document, indent=1, ensure_ascii=True).encode("ascii"),
            ContentType="application/json",
            IfNoneMatch="*",
        )
    except (ClientError, BotoCoreError) as error:
        # S3 can have the record all the same: its answer was lost, and then sending the
        # record again is refused, as the key is taken. Nobody else writes to this key.
        if reason(error) not in _KEY_TAKEN and not _is_there(s3, bucket, key):
            raise
    return key


def _is_there(s3: Any, bucket: str, key: str) -> bool:
    try:
        s3.head_object(Bucket=bucket, Key=key)
    except (ClientError, BotoCoreError):
        return False
    return True


def received(item: dict[str, Any]) -> str:
    """When S3 received an object of a listing: text that sorts by time, or "" (not said)."""
    modified = item.get("LastModified")
    if not isinstance(modified, datetime):
        return ""
    return modified.astimezone(UTC).isoformat(timespec="seconds")


def recorded(s3: Any, bucket: str) -> tuple[int, str]:
    """How many records the bucket has, and when S3 received the newest one ("": there is none).
    Records are never removed. Raises ClientError or BotoCoreError."""
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=PREFIX)
    times = [received(item) for page in pages for item in page.get("Contents", [])]
    return len(times), max(times, default="")


@dataclass(frozen=True)
class RemovedPath:
    """Another path of the file at ``key``, removed at ``removed_at`` by the clock of the computer
    that did it. S3 received the record at ``received``."""

    key: str
    collection: str
    rel_path: str
    removed_at: datetime
    received: str = ""

    @property
    def path(self) -> tuple[str, str, str]:
        return self.key, self.collection, self.rel_path

    def includes(self, recorded: str, started: datetime | None) -> bool:
        """Whether an archive run recorded the path before it was removed, so that it is gone.

        ``recorded`` is when S3 received the manifest of the run, and ``started`` the run's own
        time. The clocks of two computers can differ, so S3's times decide. The others count
        only within one second, or when a time of S3 is not known.
        """
        if recorded and self.received and recorded != self.received:
            return recorded < self.received
        return started is None or started <= self.removed_at


@dataclass
class Records:
    """What the bucket's deletion records say."""

    # The deleted keys, each with the times S3 received a record that names it.
    keys: dict[str, list[str]] = field(default_factory=dict)
    paths: list[RemovedPath] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # records that cannot be read
    incomplete: bool = False  # S3 did not hand over some of them: it can the next time

    def since(self, key: str, newest: str) -> str:
        """When the file that was at ``key`` before the one of ``newest`` was deleted. What was
        recorded earlier is about that file. "" when none was deleted before ``newest``: a
        record can also name a file that the delete did not get to."""
        return max((when for when in self.keys.get(key, []) if when <= newest), default="")

    def removed(self) -> dict[tuple[str, str, str], RemovedPath]:
        """The last removal of each path."""
        found: dict[tuple[str, str, str], RemovedPath] = {}
        for one in sorted(self.paths, key=lambda one: (one.received, one.removed_at)):
            found[one.path] = one
        return found


def _moment(text: object) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(text))
        if moment.tzinfo is None:  # recorded in UTC without an offset
            return datetime.combine(moment.date(), moment.time(), UTC)
        return moment.astimezone(UTC)
    except (ValueError, OverflowError):  # not a time, or one outside the calendar in UTC
        return None


def _paths(found: dict[str, Any], when: str) -> Iterable[RemovedPath]:
    removed_at = _moment(found.get("deleted_at"))
    listed = found.get("paths")
    if removed_at is None or not isinstance(listed, list):
        return
    for entry in listed:
        if not isinstance(entry, dict):
            continue
        key, collection, rel_path = (entry.get(n) for n in ("key", "collection", "rel_path"))
        if isinstance(key, str) and isinstance(collection, str) and isinstance(rel_path, str):
            yield RemovedPath(key, collection, rel_path, removed_at, when)


def read(s3: Any, bucket: str) -> Records:
    """Every deletion record of the bucket: deleted keys, removed paths and problems."""
    records = Records()
    try:
        pages = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=PREFIX)
        listed = [
            (str(item["Key"]), received(item))
            for page in pages
            for item in page.get("Contents", [])
        ]
    except (ClientError, BotoCoreError) as error:
        records.problems.append(f"{PREFIX}: cannot be listed ({reason(error)})")
        records.incomplete = True
        return records

    def one(key: str) -> Any:
        try:
            return json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
        except (ClientError, BotoCoreError, ValueError) as error:
            return error

    with ThreadPoolExecutor(READERS) as pool:
        read_now = list(pool.map(one, [key for key, _ in listed]))
    for (key, when), found in zip(listed, read_now, strict=True):
        if isinstance(found, (ClientError, BotoCoreError)):
            records.problems.append(f"{key}: cannot be read ({reason(found)})")
            records.incomplete = True
            continue
        if isinstance(found, ValueError):
            records.problems.append(f"{key}: not a valid deletion record")
            continue
        objects = found.get("objects") if isinstance(found, dict) else None
        if (
            not isinstance(found, dict)
            or found.get("kind") != KIND
            or not isinstance(objects, list)
        ):
            records.problems.append(f"{key}: not a valid deletion record")
            continue
        for entry in objects:
            if isinstance(entry, dict) and isinstance(entry.get("key"), str):
                records.keys.setdefault(str(entry["key"]), []).append(when)
        records.paths.extend(_paths(found, when))
    return records


def deleted_keys(s3: Any, bucket: str) -> tuple[set[str], list[str]]:
    """The keys named in the bucket's deletion records, and the records that cannot be read."""
    records = read(s3, bucket)
    return set(records.keys), records.problems
