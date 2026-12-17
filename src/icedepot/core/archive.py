# SPDX-License-Identifier: Apache-2.0
"""Carry out an archive plan: upload, verify, record in the catalog, write the manifest.

SPEC 5.1 steps 6 and 7. Files are handled one at a time, in scan order. A failed file never
stops the others. Nothing is written to the catalog for a file until S3 has stored it, so a
file that failed or changed leaves no record behind. Local files are only read.
"""

from __future__ import annotations

import enum
import json
import mimetypes
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from icedepot.core import storage
from icedepot.core.catalog import STATUS_VERIFIED, Catalog
from icedepot.core.plan import Action, ArchivePlan, PlanEntry, free_key, key_for, too_long

MAX_RENAMES = 20


class Outcome(enum.Enum):
    UPLOADED = "uploaded and verified"
    FOUND = "already in the bucket from an earlier run, verified"
    ALIAS = "recorded as another path of an archived file"
    CHANGED = "changed since it was hashed, not archived"
    FAILED = "not archived"
    NOT_VERIFIED = "uploaded but not verified"


FAILURES = frozenset({Outcome.CHANGED, Outcome.FAILED, Outcome.NOT_VERIFIED})


@dataclass(frozen=True)
class FileResult:
    rel_path: str
    outcome: Outcome
    key: str
    size: int
    detail: str = ""
    renamed: bool = False

    @property
    def failed(self) -> bool:
        return self.outcome in FAILURES


@dataclass
class ArchiveResult:
    batch_id: str | None
    results: list[FileResult] = field(default_factory=list)
    manifest_key: str | None = None
    manifest_error: str | None = None
    interrupted: bool = False

    def with_outcome(self, *outcomes: Outcome) -> list[FileResult]:
        return [result for result in self.results if result.outcome in outcomes]

    @property
    def archived(self) -> list[FileResult]:
        return self.with_outcome(Outcome.UPLOADED, Outcome.FOUND)

    @property
    def archived_bytes(self) -> int:
        return sum(result.size for result in self.archived)

    @property
    def failures(self) -> list[FileResult]:
        return [result for result in self.results if result.failed]

    @property
    def renamed(self) -> list[FileResult]:
        return [result for result in self.archived if result.renamed]

    @property
    def ok(self) -> bool:
        return not self.failures and self.manifest_error is None and not self.interrupted

    def report(self) -> str:
        """A short JSON summary, kept with the batch in the catalog."""
        counts = {outcome.name.lower(): len(self.with_outcome(outcome)) for outcome in Outcome}
        return json.dumps(
            {
                "counts": counts,
                "bytes": self.archived_bytes,
                "manifest": self.manifest_key,
                "manifest_error": self.manifest_error,
                "interrupted": self.interrupted,
            },
            sort_keys=True,
        )


def new_batch_id(now: datetime | None = None) -> str:
    """UTC time plus 6 random hex characters, such as ``20261217T064209Z-3f9a1c``."""
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    return f"{moment:%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}"


def needs_work(plan: ArchivePlan) -> bool:
    return any(
        entry.action in (Action.UPLOAD, Action.DUPLICATE_OF_ARCHIVE, Action.DUPLICATE_IN_BATCH)
        for entry in plan.entries
    )


class _Run:
    def __init__(
        self,
        plan: ArchivePlan,
        s3: Any,
        bucket: str,
        catalog: Catalog,
        batch_id: str,
        part_size: int,
    ) -> None:
        self.plan = plan
        self.s3 = s3
        self.bucket = bucket
        self.catalog = catalog
        self.batch_id = batch_id
        self.part_size = part_size
        # Keys a renamed file must avoid: every key of this batch, natural or planned.
        self.taken: set[str] = {entry.key for entry in plan.entries} | {
            key_for(plan.collection, entry.rel_path) for entry in plan.entries
        }
        # SHA-256 of each file verified in this batch -> its object id and key.
        self.verified: dict[str, tuple[int, str]] = {}
        self.lines: list[dict[str, object]] = []

    # Objects

    def upload(self, entry: PlanEntry) -> FileResult:
        item = entry.file
        natural = key_for(self.plan.collection, entry.rel_path)
        key = entry.key
        for _ in range(MAX_RENAMES + 1):
            if too_long(key):
                return self._result(entry, Outcome.FAILED, key, "key longer than 1,024 bytes")
            if storage.needs_parts(item.size, self.part_size):
                # Look before a large upload, so it is not sent only to be refused at the end.
                found = self._head(entry, key)
                if isinstance(found, FileResult):
                    return found
                if found is not None:
                    done = self._taken(entry, key, found, None)
                    if done is not None:
                        return done
                    key = free_key(natural, self.taken, self.catalog)
                    continue
            try:
                sent = storage.upload(
                    self.s3,
                    self.bucket,
                    key,
                    item.file.path,
                    sha256=item.sha256,
                    size=item.size,
                    mtime_ns=item.mtime_ns,
                    batch_id=self.batch_id,
                    part_size=self.part_size,
                )
            except storage.KeyTaken as taken:
                found = self._head(entry, key)
                if isinstance(found, FileResult):
                    return found
                done = self._taken(entry, key, found, taken.crc64nvme)
                if done is not None:
                    return done
                key = free_key(natural, self.taken, self.catalog)
                continue
            except storage.FileChanged as error:
                return self._result(entry, Outcome.CHANGED, key, str(error))
            except storage.StorageError as error:
                return self._result(entry, Outcome.FAILED, key, str(error))
            return self._record(entry, key, sent.version_id, sent.crc64nvme, found=False)
        return self._result(
            entry, Outcome.FAILED, key, f"no free name found after {MAX_RENAMES} tries"
        )

    def _taken(
        self, entry: PlanEntry, key: str, found: storage.Stored | None, crc: str | None
    ) -> FileResult | None:
        """The key holds an object. Record it if it is this file; None means use another key.

        ``crc`` is the CRC64NVME of the file when it was just read for an upload; otherwise
        the file is read locally to get it, which is far cheaper than sending it again.
        """
        item = entry.file
        if found is not None and found.sha256 == item.sha256 and found.size == item.size:
            if crc is None:
                try:
                    crc = storage.file_crc64nvme(
                        item.file.path, sha256=item.sha256, size=item.size, mtime_ns=item.mtime_ns
                    )
                except storage.FileChanged as error:
                    return self._result(entry, Outcome.CHANGED, key, str(error))
                except storage.StorageError as error:
                    return self._result(entry, Outcome.FAILED, key, str(error))
            return self._record(entry, key, found.version_id, crc, found=True)
        self.taken.add(key)
        return None

    def _head(self, entry: PlanEntry, key: str) -> storage.Stored | FileResult | None:
        try:
            return storage.head(self.s3, self.bucket, key)
        except storage.StorageError as error:
            return self._result(entry, Outcome.FAILED, key, str(error))

    def _record(
        self, entry: PlanEntry, key: str, version_id: str | None, crc: str, *, found: bool
    ) -> FileResult:
        """Record the object S3 holds as ``uploading``, check it, then mark it verified."""
        item = entry.file
        reuse = self.catalog.object_by_key(entry.key)
        if reuse is not None and (reuse.sha256 != item.sha256 or reuse.status == STATUS_VERIFIED):
            reuse = None
        if reuse is not None:
            self.catalog.reuse_for_upload(
                reuse.id,
                key=key,
                mtime_ns=item.mtime_ns,
                batch_id=self.batch_id,
                source_path=str(item.file.path),
                version_id=version_id,
            )
            object_id = reuse.id
        else:
            object_id = self.catalog.add_object(
                key=key,
                collection=self.plan.collection,
                rel_path=entry.rel_path,
                size=item.size,
                sha256=item.sha256,
                mtime_ns=item.mtime_ns,
                batch_id=self.batch_id,
                source_path=str(item.file.path),
                version_id=version_id,
                mime=mimetypes.guess_type(entry.rel_path)[0],
            ).id
        renamed = key != key_for(self.plan.collection, entry.rel_path)
        stored = self._head(entry, key)
        if isinstance(stored, FileResult):
            return self._result(
                entry, Outcome.NOT_VERIFIED, key, f"cannot be checked: {stored.detail}", renamed
            )
        if stored is None:
            return self._result(
                entry, Outcome.NOT_VERIFIED, key, "S3 does not show the object", renamed
            )
        problems = storage.differences(stored, size=item.size, sha256=item.sha256, crc64nvme=crc)
        if problems:
            return self._result(entry, Outcome.NOT_VERIFIED, key, "; ".join(problems), renamed)
        self.catalog.mark_verified(
            object_id,
            storage_class=stored.storage_class,
            s3_checksum=crc,
            version_id=stored.version_id,
        )
        if item.size:
            self.verified.setdefault(item.sha256, (object_id, key))
        self.lines.append(
            {
                "type": "object",
                "key": key,
                "collection": self.plan.collection,
                "rel_path": entry.rel_path,
                "size": item.size,
                "sha256": item.sha256,
                "mtime_ns": item.mtime_ns,
                "crc64nvme": crc,
                "version_id": stored.version_id,
                "storage_class": stored.storage_class,
                "batch_id": self.batch_id,
                # The batch named in the object's own metadata: an earlier one when a run
                # stopped after S3 stored the file and before the catalog recorded it.
                "uploaded_in_batch": stored.batch_id,
            }
        )
        outcome = Outcome.FOUND if found else Outcome.UPLOADED
        return self._result(entry, outcome, key, "", renamed)

    # Aliases

    def alias(self, entry: PlanEntry) -> FileResult:
        if entry.action is Action.DUPLICATE_OF_ARCHIVE and entry.object_id is not None:
            target: tuple[int, str] | None = (entry.object_id, entry.key)
        else:
            target = self.verified.get(entry.file.sha256)
        if target is None:
            return self._result(
                entry,
                Outcome.FAILED,
                entry.key,
                f"same content as {entry.key}, which was not archived; archive again later",
            )
        object_id, key = target
        collection = self.plan.collection
        if not self.catalog.has_alias(object_id, collection, entry.rel_path):
            self.catalog.add_alias(
                object_id, collection, entry.rel_path, self.batch_id, entry.file.mtime_ns
            )
            self.lines.append(
                {
                    "type": "alias",
                    "key": key,
                    "collection": collection,
                    "rel_path": entry.rel_path,
                    "mtime_ns": entry.file.mtime_ns,
                    "batch_id": self.batch_id,
                }
            )
        return self._result(entry, Outcome.ALIAS, key)

    def _result(
        self,
        entry: PlanEntry,
        outcome: Outcome,
        key: str,
        detail: str = "",
        renamed: bool = False,
    ) -> FileResult:
        return FileResult(entry.rel_path, outcome, key, entry.file.size, detail, renamed)


def carry_out(
    plan: ArchivePlan,
    s3: Any,
    bucket: str,
    catalog: Catalog,
    *,
    source: Path,
    batch_id: str | None = None,
    part_size: int = storage.PART_SIZE,
    progress: Callable[[FileResult], None] | None = None,
) -> ArchiveResult:
    """Upload, verify and record every file of the plan that needs it.

    A plan with nothing to upload or record starts no batch and writes nothing. Ctrl+C stops
    the run after the current file's step: what is verified keeps its manifest, the batch is
    finished, and the result says ``interrupted``. Running the same archive again carries on.
    """
    if not needs_work(plan):
        return ArchiveResult(batch_id=None)
    batch_id = batch_id or new_batch_id()
    catalog.start_batch(batch_id, str(source), plan.collection, bucket)
    run = _Run(plan, s3, bucket, catalog, batch_id, part_size)
    result = ArchiveResult(batch_id=batch_id)
    try:
        for entry in plan.entries:
            if entry.action is Action.UPLOAD:
                done = run.upload(entry)
            elif entry.action in (Action.DUPLICATE_OF_ARCHIVE, Action.DUPLICATE_IN_BATCH):
                done = run.alias(entry)
            else:
                continue
            result.results.append(done)
            if progress is not None:
                progress(done)
    except KeyboardInterrupt:
        # Stopped by the user: keep what is verified, write its manifest, finish the batch.
        # The next run carries on, as the catalog and the bucket already show what is done.
        # The caller sees ``interrupted`` and reports that the run stopped.
        result.interrupted = True
    _close(result, run, s3, bucket, catalog, batch_id)
    return result


def _close(
    result: ArchiveResult, run: _Run, s3: Any, bucket: str, catalog: Catalog, batch_id: str
) -> None:
    if run.lines:
        try:
            result.manifest_key = storage.put_manifest(s3, bucket, batch_id, run.lines)
        except storage.StorageError as error:
            result.manifest_error = str(error)
    catalog.finish_batch(
        batch_id,
        files=len(result.archived),
        size=result.archived_bytes,
        report=result.report(),
    )
