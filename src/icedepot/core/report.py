# SPDX-License-Identifier: Apache-2.0
"""Which local files and folders are safe to delete, and the "where did my files go" note.

SPEC 4.1 and 5.1 step 9. A file is safe only when the catalog holds a verified object for its
path and the file has not changed since. Any doubt keeps a file or folder off the list. This
module only reads names, sizes and modified times. The only local write is a new note file,
created where the user asks and never over an existing file. IceDepot never deletes local
files: the user does, outside the app.
"""

from __future__ import annotations

import enum
import os
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from icedepot.core.catalog import Catalog, PathRecord
from icedepot.core.plan import DATA_PREFIX
from icedepot.core.scanner import HashedFile, ScannedFile, ScanResult, name_matches

# System clutter a folder may hold and still be safe to delete: these are ignored by the scan
# and carry nothing of the user's. Any other ignored file keeps its folder off the list.
CLUTTER = (".DS_Store", "._*", "Thumbs.db", "desktop.ini")


class Reason(enum.Enum):
    NOT_ARCHIVED = "not archived"
    CHANGED = "changed since it was archived"
    CHANGED_SINCE_HASHED = "changed since it was hashed"
    NOT_CONFIRMED = (
        "archived, but its modified time was not recorded: run `icedepot archive` on the "
        "folder again to confirm it"
    )
    IGNORED = "ignored by a pattern, not archived"
    SKIPPED = "skipped"
    UNREADABLE = "cannot be read"


@dataclass(frozen=True)
class SafeFile:
    rel_path: str
    key: str
    size: int
    bucket: str | None


@dataclass(frozen=True)
class NotSafe:
    rel_path: str
    reason: Reason
    detail: str = ""

    @property
    def text(self) -> str:
        return f"{self.reason.value}: {self.detail}" if self.detail else self.reason.value


@dataclass
class Report:
    root: Path
    collection: str
    safe: list[SafeFile] = field(default_factory=list)
    not_safe: list[NotSafe] = field(default_factory=list)
    # Topmost safe folders, relative to the root; "" is the root itself.
    safe_folders: list[str] = field(default_factory=list)

    @property
    def whole_folder(self) -> bool:
        return "" in self.safe_folders

    @property
    def safe_bytes(self) -> int:
        return sum(item.size for item in self.safe)

    @property
    def loose_files(self) -> list[SafeFile]:
        """Safe files that are not inside a safe folder."""
        return [item for item in self.safe if not _inside_any(item.rel_path, self.safe_folders)]

    @property
    def buckets(self) -> list[str]:
        return sorted({item.bucket for item in self.safe if item.bucket})


class NoteError(Exception):
    """The note could not be written."""


def _parents(rel_path: str) -> list[str]:
    """``a/b/c.jpg`` → ``["", "a", "a/b"]``."""
    parts = rel_path.split("/")[:-1]
    return [""] + ["/".join(parts[: index + 1]) for index in range(len(parts))]


def _inside_any(rel_path: str, folders: list[str]) -> bool:
    return any(folder == "" or rel_path.startswith(folder + "/") for folder in folders)


def _decide(
    item: ScannedFile, records: list[PathRecord], hashed: HashedFile | None
) -> SafeFile | NotSafe:
    if hashed is not None:
        same = [r for r in records if r.sha256 == hashed.sha256 and r.size == hashed.size]
        if same:
            if (item.size, item.mtime_ns) == (hashed.size, hashed.mtime_ns):
                return SafeFile(item.rel_path, same[0].key, item.size, same[0].bucket)
            return NotSafe(item.rel_path, Reason.CHANGED_SINCE_HASHED)
        return NotSafe(item.rel_path, Reason.CHANGED if records else Reason.NOT_ARCHIVED)
    if not records:
        return NotSafe(item.rel_path, Reason.NOT_ARCHIVED)
    for record in records:
        if record.size == item.size and record.mtime_ns == item.mtime_ns:
            return SafeFile(item.rel_path, record.key, item.size, record.bucket)
    if any(r.mtime_ns is None and r.size == item.size for r in records):
        return NotSafe(item.rel_path, Reason.NOT_CONFIRMED)
    return NotSafe(item.rel_path, Reason.CHANGED)


def build(
    scan: ScanResult,
    collection: str,
    catalog: Catalog,
    hashed: Mapping[str, HashedFile] | None = None,
) -> Report:
    """The report for a scanned folder.

    Without ``hashed``, each file is matched to the catalog by size and modified time. With
    ``hashed`` (an archive run's hashes by relative path), a file hashed in that run is matched
    by SHA-256 and size, and must still have the size and modified time read when it was hashed.
    """
    report = Report(root=scan.root, collection=collection)
    folders: set[str] = set()
    blocked: set[str] = set()
    has_safe: set[str] = set()

    def block(rel_path: str) -> None:
        blocked.update(_parents(rel_path))

    for item in scan.files:
        folders.update(_parents(item.rel_path))
        records = catalog.records_at_path(collection, item.rel_path)
        decided = _decide(item, records, (hashed or {}).get(item.rel_path))
        if isinstance(decided, SafeFile):
            report.safe.append(decided)
            has_safe.update(_parents(item.rel_path))
        else:
            report.not_safe.append(decided)
            block(item.rel_path)
    for rel_path in scan.ignored:
        folders.update(_parents(rel_path))
        if not name_matches(rel_path.rpartition("/")[2], CLUTTER):
            report.not_safe.append(NotSafe(rel_path, Reason.IGNORED))
            block(rel_path)
    for skipped in scan.skipped:
        folders.update(_parents(skipped.rel_path))
        report.not_safe.append(NotSafe(skipped.rel_path, Reason.SKIPPED, skipped.reason.value))
        block(skipped.rel_path)
    for problem in scan.unreadable:
        folders.update(_parents(problem.rel_path))
        report.not_safe.append(NotSafe(problem.rel_path, Reason.UNREADABLE, problem.reason))
        # The entry may be a folder that could not be listed: it is not safe either.
        block(problem.rel_path)
        blocked.add(problem.rel_path)
    safe = {folder for folder in folders - blocked if folder in has_safe}
    report.safe_folders = sorted(
        folder for folder in safe if not folder or folder.rpartition("/")[0] not in safe
    )
    report.not_safe.sort(key=lambda item: item.rel_path)
    return report


def _printable(text: str) -> str:
    """Show control characters (such as a line break in a file name) as escapes."""
    return "".join(
        char.encode("unicode_escape").decode("ascii")
        if unicodedata.category(char) == "Cc"
        else char
        for char in text
    )


def note_text(report: Report, version: str, now: datetime | None = None) -> str:
    """The plain-text "where did my files go" note, listing only safe files."""
    moment = (now or datetime.now().astimezone()).astimezone()
    buckets = report.buckets
    if buckets:
        bucket = ", ".join(buckets)
    else:
        bucket = "the IceDepot bucket of your AWS account (icedepot-<account-id>-<region>)"
    size = report.safe_bytes
    lines = [
        "IceDepot: where did my files go",
        "===============================",
        "",
        f"Written on {moment:%Y-%m-%d %H:%M} (UTC{moment:%z}) by IceDepot {version}.",
        "",
        "The files listed below were copied to Amazon S3 Glacier Deep Archive by IceDepot,",
        "checked after upload (size and checksums), and had not changed since. IceDepot did",
        "not delete them: if they are gone from this computer, you removed them yourself.",
        "",
        f"Folder on this computer: {_printable(str(report.root))}",
        f"Collection: {_printable(report.collection)}",
        f"Bucket: {bucket}",
        f"Key prefix: {_printable(DATA_PREFIX + report.collection)}/",
        f"Files listed: {len(report.safe)} ({size:,} bytes)",
        f"Files left out because they were not safe to delete: {len(report.not_safe)}",
        "",
        "How to get files back",
        "- With IceDepot: restoring from IceDepot is planned for a later version. Until then,",
        "  use the AWS console as below.",
        "- Without IceDepot, in the AWS console (S3, then the bucket):",
        "  1. Find the file under its key, listed below.",
        "  2. Choose Actions, then Initiate restore. Choose Bulk retrieval and a number of days.",
        "  3. Wait up to 48 hours, then choose Download.",
        "  Restoring and downloading cost money: check the price before restoring many files.",
        "- The bucket's _manifests/ folder lists every archived file with its SHA-256 checksum.",
        "",
        "Files (path in the folder -> key in the bucket)",
    ]
    lines += [f"{_printable(item.rel_path)} -> {_printable(item.key)}" for item in report.safe]
    return "\n".join(lines) + "\n"


def write_note(text: str, path: Path) -> None:
    """Create ``path`` with ``text``. Never replaces or changes an existing file or folder."""
    taken = f"{path} already exists. IceDepot never replaces a file: choose a new name."
    if os.path.lexists(path):
        raise NoteError(taken)
    try:
        handle = open(path, "x", encoding="utf-8", newline="\n")  # noqa: SIM115
    except FileExistsError:
        raise NoteError(taken) from None
    except OSError as error:
        raise NoteError(f"{path} cannot be created: {error.strerror or error}.") from None
    try:
        with handle:
            handle.write(text)
    except OSError as error:
        raise NoteError(
            f"{path} could not be written in full ({error.strerror or error}); "
            "it may be incomplete. Write the note again under a new name."
        ) from None
