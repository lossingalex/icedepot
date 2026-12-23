# SPDX-License-Identifier: Apache-2.0
"""Deletion records under ``_deletions/`` (specs/archive-delete).

Deleting from the archive writes one small JSON file per run, before anything is removed,
naming the deleted files. Manifests under ``_manifests/`` are never replaced, so they still
list those files: a catalog rebuild or merge reads the records and leaves a file out instead
of listing it as missing, when the bucket no longer holds it.

Removing one other path of an archived file (``core.remove_path``) writes the same kind of
file, with no deleted object and the path under ``paths``. The path is then left out of a
rebuild or merge, unless an archive run after the removal recorded it again. Older IceDepot
versions read such a file as a deletion of nothing.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

PREFIX = "_deletions/"
KIND = "icedepot-deletion"
VERSION = 1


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
    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=json.dumps(document, indent=1, ensure_ascii=True).encode("ascii"),
        ContentType="application/json",
        IfNoneMatch="*",
    )
    return key


@dataclass(frozen=True)
class RemovedPath:
    """Another path of the file at ``key``, removed at ``removed_at``."""

    key: str
    collection: str
    rel_path: str
    removed_at: datetime


@dataclass
class Records:
    """What the bucket's deletion records say."""

    keys: set[str] = field(default_factory=set)
    paths: list[RemovedPath] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # records that cannot be read


def _moment(text: object) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(text))
        if moment.tzinfo is None:  # recorded in UTC without an offset
            return datetime.combine(moment.date(), moment.time(), UTC)
        return moment.astimezone(UTC)
    except (ValueError, OverflowError):  # not a time, or one outside the calendar in UTC
        return None


def _paths(found: dict[str, Any]) -> Iterable[RemovedPath]:
    removed_at = _moment(found.get("deleted_at"))
    listed = found.get("paths")
    if removed_at is None or not isinstance(listed, list):
        return
    for entry in listed:
        if not isinstance(entry, dict):
            continue
        key, collection, rel_path = (entry.get(n) for n in ("key", "collection", "rel_path"))
        if isinstance(key, str) and isinstance(collection, str) and isinstance(rel_path, str):
            yield RemovedPath(key, collection, rel_path, removed_at)


def read(s3: Any, bucket: str) -> Records:
    """Every deletion record of the bucket: deleted keys, removed paths and problems."""
    records = Records()
    try:
        pages = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=PREFIX)
        listed = [str(item["Key"]) for page in pages for item in page.get("Contents", [])]
    except (ClientError, BotoCoreError) as error:
        records.problems.append(f"{PREFIX}: cannot be listed ({reason(error)})")
        return records
    for key in listed:
        try:
            body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
            found = json.loads(body)
        except (ClientError, BotoCoreError) as error:
            records.problems.append(f"{key}: cannot be read ({reason(error)})")
            continue
        except ValueError:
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
        records.keys.update(
            str(entry["key"])
            for entry in objects
            if isinstance(entry, dict) and isinstance(entry.get("key"), str)
        )
        records.paths.extend(_paths(found))
    return records


def deleted_keys(s3: Any, bucket: str) -> tuple[set[str], list[str]]:
    """The keys named in the bucket's deletion records, and the records that cannot be read."""
    records = read(s3, bucket)
    return records.keys, records.problems
