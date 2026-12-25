# SPDX-License-Identifier: Apache-2.0
"""The archive plan: S3 keys and what to do with each hashed file (SPEC 4.1, 5.1 and 7).

A plan is made for one bucket: only objects in that bucket count as archived, as duplicates
to alias, or as keys to avoid. Building a plan only reads the catalog. It changes no local
file, writes nothing and makes no network call. The upload piece carries out the same plan.
"""

from __future__ import annotations

import enum
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from icedepot.core.catalog import STATUS_VERIFIED, ArchivedObject, Catalog
from icedepot.core.destination import PlanError as PlanError
from icedepot.core.destination import place
from icedepot.core.scanner import HashedFile, HashResult

DATA_PREFIX = "data/"
MAX_KEY_BYTES = 1024


class Action(enum.Enum):
    UPLOAD = "upload"
    ALREADY_ARCHIVED = "already archived"
    DUPLICATE_OF_ARCHIVE = "duplicate of an archived file"
    DUPLICATE_IN_BATCH = "duplicate inside this folder"
    KEY_TOO_LONG = "key longer than 1,024 bytes"


@dataclass(frozen=True)
class PlanEntry:
    """One file of the plan.

    ``key`` is the key to upload to (UPLOAD), the key already holding this content
    (ALREADY_ARCHIVED, DUPLICATE_OF_ARCHIVE, DUPLICATE_IN_BATCH), or the key that was too long.
    ``object_id`` is the catalog object for ALREADY_ARCHIVED and DUPLICATE_OF_ARCHIVE.
    """

    file: HashedFile
    action: Action
    key: str
    renamed: bool = False
    object_id: int | None = None

    @property
    def rel_path(self) -> str:
        return self.file.file.rel_path


@dataclass
class ArchivePlan:
    """``into`` is the folder of the archive the files go to, and ``bucket`` the bucket the plan
    was made for; None when no bucket was known."""

    into: str
    entries: list[PlanEntry] = field(default_factory=list)
    bucket: str | None = None

    def with_action(self, action: Action) -> list[PlanEntry]:
        return [entry for entry in self.entries if entry.action is action]

    def count(self, action: Action) -> int:
        return len(self.with_action(action))

    def bytes(self, action: Action) -> int:
        return sum(entry.file.size for entry in self.with_action(action))

    def place(self, entry: PlanEntry) -> tuple[str, str]:
        """The collection of a file, and its path in it."""
        return place(self.into, entry.rel_path)

    @property
    def renamed(self) -> list[PlanEntry]:
        return [entry for entry in self.entries if entry.renamed]


def key_for(into: str, rel_path: str) -> str:
    """The key of the file ``rel_path`` saved in the folder ``into`` of the archive."""
    return unicodedata.normalize("NFC", f"{DATA_PREFIX}{into}/{rel_path}")


def too_long(key: str) -> bool:
    return len(key.encode("utf-8")) > MAX_KEY_BYTES


def _split(key: str) -> tuple[str, str]:
    """``data/c/IMG_1.jpg`` → (``data/c/IMG_1``, ``.jpg``). ``.bashrc`` has no extension."""
    suffix = PurePosixPath(key.rpartition("/")[2]).suffix
    return (key[: -len(suffix)], suffix) if suffix else (key, "")


def numbered_key(key: str, number: int) -> str:
    """``data/c/IMG_1.jpg`` → ``data/c/IMG_1 (2).jpg``; ``README`` → ``README (2)``."""
    stem, suffix = _split(key)
    return f"{stem} ({number}){suffix}"


def is_key_of(key: str, into: str, rel_path: str) -> bool:
    """Whether the archive stores the file at this path under ``key``, maybe with a number."""
    natural = key_for(into, rel_path)
    if key == natural:
        return True
    stem, suffix = _split(natural)
    return re.fullmatch(rf"{re.escape(stem)} \(\d+\){re.escape(suffix)}", key) is not None


def free_key(key: str, taken: set[str], catalog: Catalog, bucket: str | None) -> str:
    """The first numbered key (`` (2)``, `` (3)``...) not in ``taken`` nor in ``bucket``."""
    in_catalog = catalog.keys_with_prefix(f"{_split(key)[0]} (", bucket)
    number = 2
    while True:
        candidate = numbered_key(key, number)
        if candidate not in taken and candidate not in in_catalog:
            return candidate
        number += 1


def build_plan(hashes: HashResult, into: str, catalog: Catalog, bucket: str | None) -> ArchivePlan:
    """Decide, for each hashed file in scan order, what an archive to ``bucket`` will do.

    With no bucket known (None), nothing counts as archived: every file is planned for upload.
    """
    plan = ArchivePlan(into=into, bucket=bucket)
    natural = {item.file.rel_path: key_for(into, item.file.rel_path) for item in hashes.hashed}
    # Keys a renamed file must avoid: every natural key of this batch, and keys given out.
    taken: set[str] = set(natural.values())
    first_in_batch: dict[str, str] = {}
    for item in hashes.hashed:
        entry = _plan_one(item, natural[item.file.rel_path], plan, catalog, taken)
        if entry.action is Action.UPLOAD and item.size:
            if item.sha256 in first_in_batch:
                entry = PlanEntry(item, Action.DUPLICATE_IN_BATCH, first_in_batch[item.sha256])
            else:
                first_in_batch[item.sha256] = entry.key
        if entry.action is Action.UPLOAD:
            taken.add(entry.key)
        plan.entries.append(entry)
    return plan


def _taken_out(found: ArchivedObject, path: tuple[str, str], catalog: Catalog) -> bool:
    """Whether ``path``, which the file was archived from, may have been deleted while the file
    stayed at another place (``core.place_delete``). After a plain move it was not: the file then
    has no other recorded path, and stays where the person put it."""
    if found.place == path or catalog.has_alias(found.id, *path):
        return False
    return bool(catalog.alias_paths(found.id))


def _plan_one(
    item: HashedFile, key: str, plan: ArchivePlan, catalog: Catalog, taken: set[str]
) -> PlanEntry:
    if too_long(key):
        return PlanEntry(item, Action.KEY_TOO_LONG, key)
    bucket = plan.bucket
    here = place(plan.into, item.file.rel_path)
    at_path = catalog.objects_at_path(*here, bucket)
    for found in at_path:
        if found.sha256 == item.sha256 and found.status == STATUS_VERIFIED:
            action = Action.ALREADY_ARCHIVED
            if _taken_out(found, here, catalog):
                action = Action.DUPLICATE_OF_ARCHIVE  # so its path is recorded again
            return PlanEntry(item, action, found.key, object_id=found.id)
    if item.size:
        archived = catalog.verified_by_sha256(item.sha256, bucket)
        if archived is not None:
            return PlanEntry(item, Action.DUPLICATE_OF_ARCHIVE, archived.key, object_id=archived.id)
    # An unfinished (or missing) upload of this same file, possibly under a renamed key:
    # upload to that key again, so a retry never leaves another object behind.
    for found in at_path:
        if found.sha256 == item.sha256:
            return PlanEntry(item, Action.UPLOAD, found.key, renamed=found.key != key)
    existing = catalog.object_by_key(key, bucket)
    if existing is None or (existing.sha256 == item.sha256 and existing.status != STATUS_VERIFIED):
        return PlanEntry(item, Action.UPLOAD, key)
    new_key = free_key(key, taken, catalog, bucket)
    if too_long(new_key):
        return PlanEntry(item, Action.KEY_TOO_LONG, new_key)
    return PlanEntry(item, Action.UPLOAD, new_key, renamed=True)
