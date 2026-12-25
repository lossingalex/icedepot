# SPDX-License-Identifier: Apache-2.0
"""Carry out an archive plan: upload, verify, record in the catalog, write the manifest.

SPEC 5.1 steps 5 to 7. Files are handled one at a time, in scan order. A failed file never
stops the others. Nothing is written to the catalog for a file until S3 has stored it, so a
file that failed or changed leaves no record behind. A photo's or video's media metadata and
thumbnails are read just before its upload, and stored only once the original is verified; a
thumbnail problem never changes the file's outcome. Local files are only read. A plan is
carried out only in the bucket it was made for, and its objects are recorded in that bucket.
"""

from __future__ import annotations

import contextlib
import enum
import json
import mimetypes
import secrets
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from icedepot.core import media, pacing, photos_import, storage
from icedepot.core.catalog import STATUS_VERIFIED, Catalog
from icedepot.core.plan import Action, ArchivePlan, PlanEntry, free_key, key_for, too_long

MAX_RENAMES = 20

# The batches that a run of this process is still at work on. One can go on for a moment after
# it lost the archive lock, for example when the computer slept: its records are not final yet.
_running: set[str] = set()


class Outcome(enum.Enum):
    UPLOADED = "uploaded and verified"
    FOUND = "already in the bucket from an earlier run, verified"
    ALIAS = "recorded as another path of an archived file"
    CHANGED = "changed since it was hashed, not archived"
    FAILED = "not archived"
    NOT_VERIFIED = "uploaded but not verified"


FAILURES = frozenset({Outcome.CHANGED, Outcome.FAILED, Outcome.NOT_VERIFIED})


class WrongBucket(ValueError):
    """The plan was made for another bucket (or for none). Nothing was uploaded or recorded."""

    def __init__(self, planned: str | None, bucket: str) -> None:
        self.planned = planned
        self.bucket = bucket
        made_for = f"the bucket {planned}" if planned else "no bucket"
        super().__init__(
            f"The plan was made for {made_for}, but this archive uses the bucket {bucket}. "
            "Plan the folder again. Nothing was uploaded."
        )


@dataclass(frozen=True)
class FileResult:
    rel_path: str
    outcome: Outcome
    key: str
    size: int
    detail: str = ""
    renamed: bool = False
    thumbnails: tuple[str, ...] = ()
    thumbnail_problem: str = ""
    previews: tuple[str, ...] = ()
    preview_problem: str = ""

    @property
    def failed(self) -> bool:
        return self.outcome in FAILURES


@dataclass(frozen=True)
class Recovered:
    """Batches an earlier run left unfinished: those finished now, and why others are not."""

    batches: tuple[str, ...] = ()
    manifests: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()


@dataclass
class ArchiveResult:
    batch_id: str | None
    results: list[FileResult] = field(default_factory=list)
    manifest_key: str | None = None
    manifest_error: str | None = None
    interrupted: bool = False
    # Batches an earlier run left unfinished, finished at the start of this one.
    recovered: Recovered = field(default_factory=Recovered)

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
    def thumbnails_made(self) -> int:
        return sum(len(result.thumbnails) for result in self.results)

    @property
    def without_thumbnail(self) -> list[FileResult]:
        """Archived files whose thumbnail was not made or not stored, with the reason."""
        return [result for result in self.archived if result.thumbnail_problem]

    @property
    def previews_made(self) -> int:
        return sum(len(result.previews) for result in self.results)

    @property
    def without_preview(self) -> list[FileResult]:
        """Archived files with no preview, for a reason other than their thumbnail's."""
        return [
            result
            for result in self.archived
            if result.preview_problem and result.preview_problem != result.thumbnail_problem
        ]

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
                "thumbnails": self.thumbnails_made,
                "without_thumbnail": len(self.without_thumbnail),
                "previews": self.previews_made,
                "without_preview": len(self.without_preview),
            },
            sort_keys=True,
        )


def not_done(report: str | None) -> tuple[int, bool]:
    """How many files a finished run could not archive, and whether it was stopped, from the
    summary kept with it (``ArchiveResult.report``). (0, False) when it does not say."""
    try:
        found = json.loads(report or "{}")
        counts = found.get("counts") or {}
        failed = sum(int(counts.get(outcome.name.lower(), 0)) for outcome in FAILURES)
        return failed, found.get("interrupted") is True
    # Not a summary of ours: the file came from the bucket, so it can hold anything.
    except (AttributeError, TypeError, ValueError, OverflowError, RecursionError):
        return 0, False


def finish_unfinished(s3: Any, bucket: str, catalog: Catalog, *, remind: bool = False) -> Recovered:
    """Finish the batches of ``bucket`` that an earlier run started and never finished.

    Such a run was ended without its last step (the program was closed or crashed): its
    verified files are in the catalog, but its manifest may be missing. The manifest is
    written from the catalog, unless the bucket already holds it, then the batch is finished
    and marked as stopped. A batch whose manifest cannot be written stays unfinished and is
    tried again next time, and so does one that a run of this process is still at work on.
    ``remind`` keeps the reminder that the upload ended early, until the folder is archived
    again: the user has not asked to go on with it yet. Call it while holding the archive
    lock. Never raises for S3.
    """
    batches: list[str] = []
    manifests: list[str] = []
    errors: list[str] = []
    for batch in catalog.unfinished_batches(bucket):
        if batch.id in _running:
            errors.append(f"batch {batch.id}: its run has not ended yet")
            continue
        lines = manifest_lines(catalog, batch.id)
        manifest: str | None = None
        if lines:
            try:
                manifest = storage.put_manifest(s3, bucket, batch.id, lines)
            except storage.KeyTaken:
                manifest = storage.manifest_key(batch.id)  # written before the run ended
            except storage.StorageError as error:
                errors.append(f"batch {batch.id}: manifest not written: {error}")
                continue
            manifests.append(manifest)
        objects = catalog.verified_in_batch(batch.id)
        catalog.finish_batch(
            batch.id,
            files=len(objects),
            size=sum(item.size for item in objects),
            report=json.dumps(
                {
                    "interrupted": True,
                    "manifest": manifest,
                    "recovered": True,
                    "remind": remind,
                    "objects": len(objects),
                },
                sort_keys=True,
            ),
        )
        batches.append(batch.id)
    return Recovered(tuple(batches), tuple(manifests), tuple(errors))


def go_on(s3: Any, bucket: str, catalog: Catalog, source: str, collection: str) -> Recovered:
    """Finish the runs that were cut off, as a new run of the folder ``source`` begins. The
    reminder that an upload ended early stays for the other folders. The Photos import exports
    to a new folder each time, so it goes on with its earlier ones of the same collection."""
    recovered = finish_unfinished(s3, bucket, catalog, remind=True)
    imports = photos_import.is_chunk_folder
    for batch in catalog.ended_early(bucket):
        again = batch.collection == collection and imports(batch.source) and imports(source)
        if batch.report and (batch.source == source or again):
            catalog.went_on(batch.id)
    return recovered


def recovered_lines(recovered: Recovered) -> list[str]:
    """What to tell the user about the unfinished runs found, one sentence each."""
    lines: list[str] = []
    count = len(recovered.batches)
    if count:
        runs = "1 earlier run" if count == 1 else f"{count} earlier runs"
        lines.append(
            f"Finished the records of {runs} that stopped before the end "
            "(IceDepot was closed, lost the connection or was signed out): "
            f"{', '.join(recovered.batches)}."
        )
    lines += [
        f"An earlier unfinished run is tried again next time: {error}."
        for error in recovered.errors
    ]
    return lines


def manifest_lines(catalog: Catalog, batch_id: str) -> list[dict[str, object]]:
    """The manifest lines of a batch, as the catalog records it.

    The same lines a run writes, except ``uploaded_in_batch``, which the catalog does not
    keep: it is the batch itself.
    """
    lines: list[dict[str, object]] = []
    for item in catalog.verified_in_batch(batch_id):
        line: dict[str, object] = {
            "type": "object",
            "key": item.key,
            "collection": item.collection,
            "rel_path": item.rel_path,
            "size": item.size,
            "sha256": item.sha256,
            "mtime_ns": item.mtime_ns,
            "crc64nvme": item.s3_checksum,
            "version_id": item.version_id,
            "storage_class": item.storage_class,
            "batch_id": batch_id,
            "uploaded_in_batch": batch_id,
        }
        found = catalog.media_for(item.id)
        if found is not None:
            values = {
                "kind": found.kind,
                "captured_at": found.captured_at,
                "captured_from": found.captured_from,
                "width": found.width,
                "height": found.height,
                "duration_s": found.duration_s,
                "camera": found.camera,
                "lens": found.lens,
                "lat": found.lat,
                "lon": found.lon,
            }
            line["media"] = {name: value for name, value in values.items() if value is not None}
        thumbs = [
            {"variant": thumb.variant, "key": thumb.key, "bytes": thumb.bytes}
            for thumb in catalog.thumbs_for(item.id)
        ]
        if thumbs:
            line["thumbs"] = thumbs
        lines.append(line)
    for alias in catalog.aliases_in_batch(batch_id):
        lines.append(
            {
                "type": "alias",
                "key": alias.key,
                "collection": alias.collection,
                "rel_path": alias.rel_path,
                "sha256": alias.sha256,
                "mtime_ns": alias.mtime_ns,
                "batch_id": batch_id,
            }
        )
    return lines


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
        prepare: Callable[..., media.Prepared] = media.prepare,
        previews: media.Previews = media.ALL_PREVIEWS,
        pacer: pacing.Pacer | None = None,
    ) -> None:
        self.plan = plan
        self.pacer = pacer
        self.previews = previews
        self.s3 = s3
        self.bucket = bucket
        self.catalog = catalog
        self.batch_id = batch_id
        self.part_size = part_size
        self.prepare = prepare
        # Media and thumbnails of the file being uploaded, made before its upload.
        self.prepared: media.Prepared = media.Prepared(media=None)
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
        try:
            self.prepared = self.prepare(
                item.file.io_path, size=item.size, mtime_ns=item.mtime_ns, previews=self.previews
            )
        except Exception as error:  # a thumbnail never stops an archive
            self.prepared = media.Prepared(media=None, problem=f"media not read: {error}")
        captured = self.prepared.media.own_capture_date if self.prepared.media else None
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
                    key = free_key(natural, self.taken, self.catalog, self.bucket)
                    continue
            try:
                sent = storage.upload(
                    self.s3,
                    self.bucket,
                    key,
                    item.file.io_path,
                    sha256=item.sha256,
                    size=item.size,
                    mtime_ns=item.mtime_ns,
                    batch_id=self.batch_id,
                    part_size=self.part_size,
                    captured=captured,
                    pacer=self.pacer,
                )
            except storage.KeyTaken as taken:
                found = self._head(entry, key)
                if isinstance(found, FileResult):
                    return found
                done = self._taken(entry, key, found, taken.crc64nvme)
                if done is not None:
                    return done
                key = free_key(natural, self.taken, self.catalog, self.bucket)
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
                        item.file.io_path,
                        sha256=item.sha256,
                        size=item.size,
                        mtime_ns=item.mtime_ns,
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
        reuse = self.catalog.object_by_key(entry.key, self.bucket)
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
                bucket=self.bucket,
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
        line: dict[str, object] = {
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
        # The line goes in first: a run stopped during the thumbnails still lists the file.
        self.lines.append(line)
        made = self._thumbnails(object_id, item.sha256, line)
        outcome = Outcome.FOUND if found else Outcome.UPLOADED
        return FileResult(entry.rel_path, outcome, key, item.size, "", renamed, *made)

    def _thumbnails(
        self, object_id: int, sha256: str, line: dict[str, object]
    ) -> tuple[tuple[str, ...], str, tuple[str, ...], str]:
        """Store the verified file's thumbnails and previews and record its media.

        Returns the thumbnails stored and why one is missing, then the same for previews.
        Never raises for S3: a thumbnail or preview never changes the file's outcome.
        """
        prepared = self.prepared
        if prepared.media is None:
            return (), prepared.problem, (), ""
        self.catalog.set_media(object_id, prepared.media)
        line["media"] = prepared.media.as_dict()
        made: list[str] = []
        previews: list[str] = []
        thumbs: list[dict[str, object]] = []
        problem = prepared.problem
        preview_problem = prepared.preview_problem
        for variant in media.VARIANTS:
            data = prepared.thumbnails.get(variant)
            if data is None:
                continue
            is_preview = variant in media.PREVIEW_VARIANTS
            try:
                key, size = storage.put_thumbnail(self.s3, self.bucket, sha256, variant, data)
            except storage.StorageError as error:
                if is_preview:
                    preview_problem = f"preview not stored: {error}"
                else:
                    problem = f"thumbnail not stored: {error}"
                continue
            self.catalog.add_thumb(object_id, variant, key, size)
            (previews if is_preview else made).append(variant)
            thumbs.append({"variant": variant, "key": key, "bytes": size})
        if thumbs:
            line["thumbs"] = thumbs
        return tuple(made), problem, tuple(previews), preview_problem

    # Aliases

    def alias(self, entry: PlanEntry) -> FileResult:
        target: tuple[int, str] | None = None
        if entry.action is Action.DUPLICATE_OF_ARCHIVE:
            found = self.catalog.object_by_key(entry.key, self.bucket)
            if (
                found is not None
                and found.status == STATUS_VERIFIED
                and found.sha256 == entry.file.sha256
            ):
                target = (found.id, found.key)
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
                    "sha256": entry.file.sha256,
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


def plan_fits(plan: ArchivePlan, bucket: str, catalog: Catalog) -> bool:
    """Whether the plan can be carried out in ``bucket``.

    It can when it was made for that bucket, or made with no bucket known while the catalog
    holds nothing in that bucket: every lookup in it then finds nothing, as with no bucket.
    """
    if plan.bucket == bucket:
        return True
    return plan.bucket is None and not catalog.has_objects(bucket)


@contextlib.contextmanager
def _at_work(batch_id: str) -> Iterator[None]:
    _running.add(batch_id)
    try:
        yield
    finally:
        _running.discard(batch_id)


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
    prepare: Callable[..., media.Prepared] = media.prepare,
    stop: Callable[[], bool] | None = None,
    previews: media.Previews = media.ALL_PREVIEWS,
    pacer: pacing.Pacer | None = None,
) -> ArchiveResult:
    """Upload, verify and record every file of the plan that needs it.

    Raises WrongBucket, before writing anything, when the plan was made for another bucket.
    Then batches an earlier run left unfinished are finished (``finish_unfinished``), also one
    whose manifest could not be written. A
    plan with nothing to upload or record then starts no batch and writes nothing more.
    Ctrl+C stops the run after the current file's step: what is verified keeps its manifest,
    the batch is finished, and the result says ``interrupted``. Running the same archive
    again carries on. ``stop`` is checked before each file; when it returns True the run ends
    the same way. An unexpected error ends it the same way too, then is raised again.
    ``previews`` says which previews to make besides the thumbnails. A ``pacer`` holds the
    uploads to its speed limit, and while it is paused the run waits before the next file
    (or the next part of a large file); a caller that stops a paused run resumes it first.
    """
    if not plan_fits(plan, bucket, catalog):
        raise WrongBucket(plan.bucket, bucket)
    recovered = go_on(s3, bucket, catalog, str(source), plan.collection)
    if not needs_work(plan):
        return ArchiveResult(batch_id=None, recovered=recovered)
    batch_id = batch_id or new_batch_id()
    with _at_work(batch_id):
        catalog.start_batch(batch_id, str(source), plan.collection, bucket)
        run = _Run(plan, s3, bucket, catalog, batch_id, part_size, prepare, previews, pacer)
        result = ArchiveResult(batch_id=batch_id, recovered=recovered)
        try:
            for entry in plan.entries:
                if pacer is not None:
                    pacer.wait()
                if stop is not None and stop():
                    result.interrupted = True
                    break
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
        except BaseException:
            # An unexpected error: still write the manifest of what is verified and finish the
            # batch when possible, so nothing verified is left without its record in the bucket.
            result.interrupted = True
            with contextlib.suppress(Exception):
                _close(result, run, s3, bucket, catalog, batch_id)
            raise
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
            return  # the batch stays unfinished: the next run writes its manifest
    catalog.finish_batch(
        batch_id,
        files=len(result.archived),
        size=result.archived_bytes,
        report=result.report(),
    )
