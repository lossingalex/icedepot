# SPDX-License-Identifier: Apache-2.0
"""Remove one recorded path of an archived file (specs/remove-path).

A file found again at another place is not uploaded twice: the archive records the other path
beside the first one. This module takes one of those other paths out of the records. The
archived file, its thumbnails and its remaining paths stay, and no local file is touched.

Archive run manifests still list the path and are never replaced, so a small record under
``_deletions/`` says that it was removed (``core.deletions``): a rebuild, or a merge with
another computer, then leaves it out. Archiving the file at that path again records it again.
The path the file is stored under cannot be removed on its own: it is the file's name in the
bucket, and only deleting the file from the archive takes it away.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from icedepot.core import archive_delete, catalog, deletions, marker, snapshot, sync
from icedepot.core.catalog import Catalog

Clock = Callable[[], datetime]


class RemovePathError(Exception):
    """The path was not removed; the text says why."""


@dataclass(frozen=True)
class PathPlan:
    """One path to remove, and what stays."""

    bucket: str
    key: str
    sha256: str
    size: int
    stored_path: str  # the path the file is stored under, as collection/rel_path
    collection: str
    rel_path: str
    other_paths: tuple[str, ...]  # further recorded paths, which stay

    @property
    def path(self) -> str:
        return f"{self.collection}/{self.rel_path}"


@dataclass
class Outcome:
    record_key: str
    saved: snapshot.Saved | None = None
    merged: sync.SyncResult | None = None
    warnings: list[str] = field(default_factory=list)


def plan(cat: Catalog, bucket: str, key: str, path: str) -> PathPlan:
    """What removing ``path`` (``collection/path in the folder``) of the file at ``key`` does.

    Reads the catalog only. Raises RemovePathError.
    """
    obj = cat.object_by_key(key, bucket)
    if obj is None:
        raise RemovePathError(f"{key} is not an archived file of {bucket} in the catalog.")
    stored = f"{obj.collection}/{obj.rel_path}"
    if path == stored:
        raise RemovePathError(
            f"{path} is the path the file is stored under in the archive, so it cannot be "
            "removed on its own. Deleting the file from the archive removes it, with every "
            "other path."
        )
    others = list(dict.fromkeys(cat.alias_paths(obj.id)))
    if path not in others:
        raise RemovePathError(f"{path} is not a recorded path of {key}.")
    collection, _, rel_path = path.partition("/")
    others.remove(path)
    return PathPlan(bucket, key, obj.sha256, obj.size, stored, collection, rel_path, tuple(others))


def record_body(removal: PathPlan, moment: datetime, device: str) -> bytes:
    """A deletion record that deletes no file (``objects`` is empty) and names the path."""
    return json.dumps(
        {
            "kind": deletions.KIND,
            "version": archive_delete.RECORD_VERSION,
            "deleted_at": moment.isoformat(timespec="seconds"),
            "device": device,
            "objects": [],
            "paths": [
                {
                    "key": removal.key,
                    "collection": removal.collection,
                    "rel_path": removal.rel_path,
                }
            ],
        },
        indent=1,
        ensure_ascii=True,
    ).encode("ascii")


def _write_record(s3: Any, removal: PathPlan, moment: datetime, device: str) -> str:
    key = f"{deletions.PREFIX}{moment.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}.json"
    try:
        s3.put_object(
            Bucket=removal.bucket,
            Key=key,
            Body=record_body(removal, moment, device),
            ContentType="application/json",
            IfNoneMatch="*",
        )
    except (ClientError, BotoCoreError) as error:
        raise RemovePathError(
            f"The record of the removal could not be written ({deletions.reason(error)}); "
            "nothing was changed."
        ) from None
    return key


def run(
    removal: PathPlan,
    *,
    s3: Any,
    open_catalog: Callable[[], Catalog] = catalog.open_catalog,
    device: str | None = None,
    clock: Clock = lambda: datetime.now(UTC),
) -> Outcome:
    """Take the archive lock, write the record, remove the path and save a snapshot.

    The path is looked up again under the lock. Raises MarkerError when the lock cannot be
    taken, RemovePathError with nothing changed when the path is no longer recorded or the
    record cannot be written, and CatalogError when the catalog cannot be written. Snapshot
    and lock problems afterwards are returned as warnings.
    """
    held = marker.acquire(s3, removal.bucket)
    try:
        with held.keep_alive():
            with open_catalog() as cat:
                plan(cat, removal.bucket, removal.key, removal.path)
                obj = cat.object_by_key(removal.key, removal.bucket)
                if obj is None:  # pragma: no cover - plan() just found it
                    raise RemovePathError(f"{removal.key} is no longer in the catalog.")
                record = _write_record(s3, removal, clock(), device or marker.device_name())
                cat.remove_alias(obj.id, removal.collection, removal.rel_path)
            outcome = Outcome(record)
            try:
                settled = sync.save_under_lock(s3, removal.bucket, held)
                outcome.saved, outcome.merged = settled.saved, settled.merged
            except sync.SyncError as error:
                outcome.warnings.append(
                    f"Catalog snapshot not saved: {sync.snapshot_problem(error)}. "
                    "Run `icedepot snapshot` to save one."
                )
    except BaseException:
        archive_delete.release_lock(held, None, removal.bucket)
        raise
    warning = archive_delete.release_lock(held, outcome.saved, removal.bucket)
    if warning:
        outcome.warnings.append(warning)
    return outcome
