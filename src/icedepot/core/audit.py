# SPDX-License-Identifier: Apache-2.0
"""Integrity audit report (SPEC 4, specs/integrity-audit): objects vs catalog vs manifests.

The audit lists ``data/``, ``_manifests/`` and ``_thumbs/`` in the bucket, reads every
manifest, reads the local catalog's records of that bucket, and compares them. With the
object check on, it also sends one HeadObject per object under ``data/`` (metadata only,
never the content, so nothing is restored). It only reads: nothing in the bucket or the
catalog is written, and no local file other than the catalog is read.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from icedepot.core import deletions, rebuild, storage
from icedepot.core.catalog import STATUS_MISSING, STATUS_UPLOADING, STATUS_VERIFIED, Catalog

DATA_PREFIX = rebuild.DATA_PREFIX

_MANIFEST = re.compile(r"^_manifests/(.+)\.jsonl\.gz$")
_THUMB_SHA = re.compile(r"^_thumbs/[0-9a-f]{2}/([0-9a-f]{64})/")


@dataclass(frozen=True)
class Kind:
    name: str
    title: str
    problem: bool


# The kinds of findings, in the order they are shown.
NOT_IN_BUCKET = Kind("not_in_bucket", "Recorded as archived but not in the bucket", True)
NOT_IN_CATALOG = Kind("not_in_catalog", "In the bucket but not in the local catalog", True)
NOT_IN_MANIFEST = Kind("not_in_manifest", "In the bucket and the catalog but in no manifest", True)
MISMATCH = Kind("mismatch", "Details that differ", True)
MANIFEST = Kind("manifest", "Manifest problems", True)
ALIAS = Kind("alias", "Other paths (aliases) that differ", True)
OBJECT_CHECK = Kind("object_check", "Objects whose details could not be checked", True)
THUMB_MISSING = Kind(
    "thumbnail_missing", "Thumbnails and previews the catalog records but the bucket lacks", True
)
UNFINISHED = Kind(
    "unfinished", "Uploads of a run that did not finish (the next archive run finishes them)", False
)
RECOVERED = Kind(
    "recovered", "Recorded from object metadata after a stopped run, so no manifest lists it", False
)
KNOWN_MISSING = Kind("known_missing", "Already marked missing in the catalog", False)
MANIFEST_ONLY = Kind(
    "manifest_only",
    "Only listed in a manifest, as after a delete from the archive",
    False,
)
UNUSED_THUMB = Kind("unused_thumbnail", "Thumbnails and previews no catalog record uses", False)

KINDS: tuple[Kind, ...] = (
    NOT_IN_BUCKET,
    NOT_IN_CATALOG,
    NOT_IN_MANIFEST,
    MISMATCH,
    MANIFEST,
    ALIAS,
    OBJECT_CHECK,
    THUMB_MISSING,
    UNFINISHED,
    RECOVERED,
    KNOWN_MISSING,
    MANIFEST_ONLY,
    UNUSED_THUMB,
)
_ORDER = {kind.name: number for number, kind in enumerate(KINDS)}

HINT_SYNC = (
    "The local catalog lacks objects the bucket holds: run `icedepot sync`, or "
    "`icedepot rebuild-catalog` to rebuild it from the bucket."
)
HINT_MISSING = (
    "Objects recorded as archived are gone from the bucket: `icedepot rebuild-catalog` marks "
    "them missing. Check that nobody deleted them outside IceDepot."
)


class AuditError(Exception):
    """The audit could not run. Nothing was changed."""


@dataclass(frozen=True)
class Finding:
    kind: Kind
    key: str
    detail: str = ""

    def line(self) -> str:
        return f"{self.key}: {self.detail}" if self.detail else self.key

    def as_dict(self) -> dict[str, str]:
        return {"kind": self.kind.name, "key": self.key, "detail": self.detail}


@dataclass(frozen=True)
class Group:
    kind: Kind
    findings: list[Finding]


@dataclass
class AuditResult:
    bucket: str
    checked_objects: bool = False
    bucket_objects: int = 0
    catalog_objects: int = 0
    manifests: int = 0
    manifest_objects: int = 0
    thumbnails: int = 0
    objects_checked: int = 0
    findings: list[Finding] = field(default_factory=list)

    @property
    def problems(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.kind.problem]

    @property
    def notes(self) -> list[Finding]:
        return [finding for finding in self.findings if not finding.kind.problem]

    @property
    def clean(self) -> bool:
        return not self.problems

    def groups(self, problems: bool) -> list[Group]:
        found: dict[str, list[Finding]] = {}
        for finding in self.findings:
            if finding.kind.problem is problems:
                found.setdefault(finding.kind.name, []).append(finding)
        return [Group(kind, found[kind.name]) for kind in KINDS if kind.name in found]

    @property
    def hints(self) -> list[str]:
        names = {finding.kind.name for finding in self.findings}
        hints = []
        if NOT_IN_CATALOG.name in names:
            hints.append(HINT_SYNC)
        if NOT_IN_BUCKET.name in names:
            hints.append(HINT_MISSING)
        return hints

    def counts(self) -> dict[str, int]:
        counts = {
            "bucket_objects": self.bucket_objects,
            "catalog_objects": self.catalog_objects,
            "manifests": self.manifests,
            "manifest_objects": self.manifest_objects,
            "thumbnails": self.thumbnails,
        }
        if self.checked_objects:
            counts["objects_checked"] = self.objects_checked
        return counts

    def summary(self) -> str:
        problems, notes = len(self.problems), len(self.notes)
        if not problems and not notes:
            return "No problem found: the bucket, the catalog and the manifests agree."
        if not problems:
            return f"No problem found, {_plural(notes, 'note')}."
        return f"{_plural(problems, 'problem')} found, {_plural(notes, 'note')}."

    def as_dict(self) -> dict[str, Any]:
        return {
            "bucket": self.bucket,
            "checked_objects": self.checked_objects,
            "counts": self.counts(),
            "clean": self.clean,
            "summary": self.summary(),
            "problems": [finding.as_dict() for finding in self.problems],
            "notes": [finding.as_dict() for finding in self.notes],
            "hints": self.hints,
        }


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


@dataclass(frozen=True)
class _Listed:
    key: str
    size: int
    storage_class: str
    modified: str = ""  # when S3 received it


@dataclass(frozen=True)
class _Record:
    """An object of the audited bucket, as the local catalog records it."""

    key: str
    collection: str
    rel_path: str
    size: int
    sha256: str
    mtime_ns: int
    status: str
    batch_id: str | None
    storage_class: str | None
    s3_checksum: str | None


@dataclass(frozen=True)
class _Line:
    """An object line of a manifest."""

    manifest: str
    key: str
    collection: str
    rel_path: str
    size: int
    sha256: str
    mtime_ns: int
    crc64nvme: str | None


def _list(s3: Any, bucket: str, prefix: str) -> Iterator[_Listed]:
    try:
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
            for item in page.get("Contents", []):
                yield _Listed(
                    str(item["Key"]),
                    int(item.get("Size", 0)),
                    str(item.get("StorageClass") or storage.STANDARD),
                    deletions.received(item),
                )
    except (ClientError, BotoCoreError) as error:
        raise AuditError(f"The bucket could not be listed under {prefix}: {error}") from None


def audit(s3: Any, bucket: str, cat: Catalog, *, check_objects: bool = False) -> AuditResult:
    """Compare the bucket's objects, manifests and thumbnails with the catalog's records of
    ``bucket``. Raises AuditError when the bucket cannot be listed."""
    data = {item.key: item for item in _list(s3, bucket, DATA_PREFIX)}
    manifests = sorted(_list(s3, bucket, storage.MANIFEST_PREFIX), key=lambda item: item.key)
    thumbs = [item.key for item in _list(s3, bucket, storage.THUMBS_PREFIX)]
    deleted = deletions.read(s3, bucket)
    return _Audit(s3, bucket, cat, check_objects).run(data, manifests, thumbs, deleted)


class _Audit:
    def __init__(self, s3: Any, bucket: str, cat: Catalog, check_objects: bool) -> None:
        self.s3 = s3
        self.bucket = bucket
        self.cat = cat
        self.result = AuditResult(bucket, checked_objects=check_objects)
        self.lines: dict[str, _Line] = {}
        self.aliases: dict[tuple[str, str, str], str] = {}  # (key, collection, path): manifest
        self.manifest_batches: set[str] = set()
        # The lines of all manifests, each with its manifest, before ``_leave_out_deleted``.
        self.object_lines: list[tuple[_Listed, dict[str, Any]]] = []
        self.alias_lines: list[tuple[_Listed, dict[str, Any]]] = []

    def add(self, kind: Kind, key: str, detail: str = "") -> None:
        self.result.findings.append(Finding(kind, key, detail))

    def run(
        self,
        data: dict[str, _Listed],
        manifests: list[_Listed],
        thumbs: list[str],
        deleted: deletions.Records,
    ) -> AuditResult:
        records = self._records()
        result = self.result
        result.bucket_objects = len(data)
        result.catalog_objects = sum(1 for r in records.values() if r.status == STATUS_VERIFIED)
        result.thumbnails = len(thumbs)
        for manifest in manifests:
            self._manifest(manifest)
        self._lines(data, deleted)
        result.manifest_objects = len(self.lines)
        unfinished = {batch.id for batch in self.cat.unfinished_batches(self.bucket)}
        recovered = self._recovered_batches()
        self._objects(data, records, unfinished, recovered)
        self._aliases(records, unfinished, recovered)
        self._thumbnails(records, thumbs)
        if result.checked_objects:
            self._check_objects(data, records)
        result.findings.sort(key=lambda f: (_ORDER[f.kind.name], f.key, f.detail))
        return result

    # The catalog

    def _records(self) -> dict[str, _Record]:
        rows = self.cat.query(
            "SELECT key, collection, rel_path, size, sha256, mtime_ns, status, batch_id, "
            "storage_class, s3_checksum FROM objects WHERE bucket = ?",
            (self.bucket,),
        )
        return {str(row[0]): _Record(*row) for row in rows}

    def _recovered_batches(self) -> set[str]:
        """Batches a catalog rebuild recorded from object metadata: they have no manifest."""
        rows = self.cat.query(
            "SELECT id, report FROM batches WHERE bucket = ? AND report LIKE ?",
            (self.bucket, '%"rebuilt_from": "object metadata"%'),
        )
        return {str(row[0]) for row in rows}

    # Manifests

    def _manifest(self, listed: _Listed) -> None:
        self.result.manifests += 1
        match = _MANIFEST.match(listed.key)
        if match is None:
            self.add(MANIFEST, listed.key, "not a manifest name (<batch>.jsonl.gz)")
            return
        self.manifest_batches.add(match.group(1))
        try:
            body = self.s3.get_object(Bucket=self.bucket, Key=listed.key)["Body"].read()
            lines = storage.read_manifest(body)
        except (ClientError, BotoCoreError) as error:
            self.add(MANIFEST, listed.key, f"cannot be read ({error})")
            return
        except (OSError, EOFError, ValueError) as error:
            self.add(MANIFEST, listed.key, f"not a valid manifest ({error})")
            return
        for number, line in enumerate(lines, start=1):
            kind = line.get("type") if isinstance(line, dict) else None
            if kind == "object" and rebuild._valid_object(line):
                self.object_lines.append((listed, line))
            elif kind == "alias" and rebuild._valid_alias(line):
                self.alias_lines.append((listed, line))
            else:
                self.add(MANIFEST, listed.key, f"line {number}: missing or wrong field")

    def _lines(self, data: dict[str, _Listed], deleted: deletions.Records) -> None:
        """Take the lines that still count, as a rebuild does: not those about a file that was
        deleted when its key was used again since, and not the paths that were removed."""
        for problem in deleted.problems:
            name, _, why = problem.partition(": ")
            self.add(MANIFEST, name, why)
        newest = {key: item.modified for key, item in data.items() if key in deleted.keys}
        for listed, line in self.object_lines:
            if line["key"] in deleted.keys:
                newest[line["key"]] = max(newest.get(line["key"], ""), listed.modified)
        since = {key: deleted.since(key, when) for key, when in newest.items()}
        for listed, line in self.object_lines:
            if listed.modified >= since.get(line["key"], ""):
                self._object_line(listed.key, line)
        removed = deleted.removed()
        for listed, line in self.alias_lines:
            place = (line["key"], line["collection"], line["rel_path"])
            if listed.modified < since.get(line["key"], ""):
                continue
            started = rebuild.batch_moment(listed.key[len(storage.MANIFEST_PREFIX) :])
            if place in removed and removed[place].includes(listed.modified, started):
                continue
            self.aliases.setdefault(place, listed.key)

    def _object_line(self, manifest: str, line: dict[str, Any]) -> None:
        key = str(line["key"])
        earlier = self.lines.get(key)
        if earlier is not None:
            self.add(MANIFEST, key, f"listed as an object in {earlier.manifest} and {manifest}")
            return
        crc = line.get("crc64nvme")
        self.lines[key] = _Line(
            manifest,
            key,
            str(line["collection"]),
            str(line["rel_path"]),
            int(line["size"]),
            str(line["sha256"]),
            int(line["mtime_ns"]),
            crc if isinstance(crc, str) else None,
        )

    # Objects

    def _objects(
        self,
        data: dict[str, _Listed],
        records: dict[str, _Record],
        unfinished: set[str],
        recovered: set[str],
    ) -> None:
        for key, listed in data.items():
            record = records.get(key)
            line = self.lines.get(key)
            if record is None:
                where = f"listed in {line.manifest}" if line else "in no manifest"
                self.add(NOT_IN_CATALOG, key, where)
            elif record.status == STATUS_MISSING:
                self.add(MISMATCH, key, "the catalog marks it missing, but the bucket holds it")
            elif record.status == STATUS_UPLOADING or record.batch_id in unfinished:
                if line is None:
                    self.add(UNFINISHED, key, f"batch {record.batch_id}")
            elif line is None:
                if record.batch_id is None or (
                    record.batch_id in recovered and record.batch_id not in self.manifest_batches
                ):
                    self.add(RECOVERED, key, f"batch {record.batch_id or 'unknown'}")
                else:
                    self.add(NOT_IN_MANIFEST, key, f"batch {record.batch_id}")
            self._compare(key, listed, record, line)
        for key, record in records.items():
            if key in data:
                continue
            line = self.lines.get(key)
            if record.status == STATUS_VERIFIED:
                where = f"listed in {line.manifest}" if line else "in no manifest"
                self.add(NOT_IN_BUCKET, key, where)
            elif record.status == STATUS_UPLOADING:
                self.add(UNFINISHED, key, f"batch {record.batch_id}, not in the bucket")
            else:
                self.add(KNOWN_MISSING, key)
        for key, line in self.lines.items():
            if key in data or key in records:
                continue
            self.add(MANIFEST_ONLY, key, f"listed in {line.manifest}")

    def _compare(
        self, key: str, listed: _Listed, record: _Record | None, line: _Line | None
    ) -> None:
        found: list[str] = []
        if record is not None:
            if record.size != listed.size:
                found.append(f"size {record.size} in the catalog, {listed.size} in the bucket")
            if record.storage_class and record.storage_class != listed.storage_class:
                found.append(
                    f"storage class {record.storage_class} in the catalog, "
                    f"{listed.storage_class} in the bucket"
                )
        if line is not None and line.size != listed.size:
            found.append(f"size {line.size} in the manifest, {listed.size} in the bucket")
        if record is not None and line is not None:
            if record.sha256 != line.sha256:
                found.append("SHA-256 differs between the catalog and the manifest")
            if record.s3_checksum and line.crc64nvme and record.s3_checksum != line.crc64nvme:
                found.append("CRC64NVME checksum differs between the catalog and the manifest")
            if (record.collection, record.rel_path) != (line.collection, line.rel_path):
                found.append(
                    f"path {record.collection}/{record.rel_path} in the catalog, "
                    f"{line.collection}/{line.rel_path} in the manifest"
                )
            if record.mtime_ns != line.mtime_ns:
                found.append("modified time differs between the catalog and the manifest")
        if found:
            self.add(MISMATCH, key, "; ".join(found))

    # Aliases

    def _aliases(
        self,
        records: dict[str, _Record],
        unfinished: set[str],
        recovered: set[str],
    ) -> None:
        rows = self.cat.query(
            "SELECT o.key, a.collection, a.rel_path, a.batch_id FROM aliases a "
            "JOIN objects o ON o.id = a.object_id WHERE o.bucket = ?",
            (self.bucket,),
        )
        recorded = {(str(r[0]), str(r[1]), str(r[2])): r[3] for r in rows}
        for place, manifest in self.aliases.items():
            key, collection, rel_path = place
            if place in recorded:
                continue
            if key not in records:
                continue  # its object is already reported as not in the catalog or a note
            self.add(
                ALIAS,
                f"{collection}/{rel_path}",
                f"listed in {manifest} as another path of {key}, not in the catalog",
            )
        for place, batch_id in recorded.items():
            if place in self.aliases:
                continue
            key, collection, rel_path = place
            if batch_id in unfinished:
                continue  # its manifest is written when the run finishes
            if batch_id is None or (
                batch_id in recovered and batch_id not in self.manifest_batches
            ):
                continue
            self.add(
                ALIAS,
                f"{collection}/{rel_path}",
                f"recorded in the catalog as another path of {key}, in no manifest",
            )

    # Thumbnails

    def _thumbnails(self, records: dict[str, _Record], thumbs: list[str]) -> None:
        rows = self.cat.query(
            "SELECT t.key FROM thumbs t JOIN objects o ON o.id = t.object_id WHERE o.bucket = ?",
            (self.bucket,),
        )
        present = set(thumbs)
        for (key,) in rows:
            if key not in present:
                self.add(THUMB_MISSING, str(key))
        # Thumbnails of an object the catalog lacks belong to that finding, not to this one.
        hashes = {record.sha256 for record in records.values()}
        hashes |= {line.sha256 for line in self.lines.values()}
        for key in thumbs:
            match = _THUMB_SHA.match(key)
            if match is None or match.group(1) not in hashes:
                self.add(UNUSED_THUMB, key)

    # The object check

    def _check_objects(self, data: dict[str, _Listed], records: dict[str, _Record]) -> None:
        for key in data:
            try:
                stored = storage.head(self.s3, self.bucket, key)
            except storage.StorageError as error:
                self.add(OBJECT_CHECK, key, f"cannot be checked ({error})")
                continue
            if stored is None:
                self.add(OBJECT_CHECK, key, "gone from the bucket during the audit")
                continue
            self.result.objects_checked += 1
            record = records.get(key)
            line = self.lines.get(key)
            if not stored.sha256:
                self.add(OBJECT_CHECK, key, "has no icedepot-sha256 metadata")
            found: list[str] = []
            expected = record.sha256 if record else line.sha256 if line else None
            if stored.sha256 and expected and stored.sha256 != expected:
                where = "the catalog" if record else "the manifest"
                found.append(f"icedepot-sha256 of the object differs from {where}")
            recorded_crc = record.s3_checksum if record else line.crc64nvme if line else None
            if stored.crc64nvme and recorded_crc and stored.crc64nvme != recorded_crc:
                found.append("CRC64NVME checksum of the object differs from the records")
            if found:
                self.add(MISMATCH, key, "; ".join(found))
