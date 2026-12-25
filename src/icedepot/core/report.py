# SPDX-License-Identifier: Apache-2.0
"""Which local files and folders are safe to delete, and the "where did my files go" note.

SPEC 4.1 and 5.1 step 9. A file is safe only when the catalog holds a verified object for its
path in the current bucket and the file has not changed since; a copy in another bucket, or
in a bucket the catalog did not record, does not count. Any doubt keeps a file or folder off
the list. This module only reads names, sizes and modified times. The only local write is a
new note file, created where the user asks and never over an existing file. IceDepot never
deletes local files: the user does, outside the app.
"""

from __future__ import annotations

import enum
import os
import stat
import sys
import textwrap
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from icedepot.core.catalog import Catalog, PathRecord
from icedepot.core.destination import place
from icedepot.core.plan import DATA_PREFIX
from icedepot.core.rules import name_matches
from icedepot.core.scanner import HashedFile, ScannedFile, ScanResult

# System clutter a folder may hold and still be safe to delete: these are ignored by the scan
# and carry nothing of the user's. Any other ignored file keeps its folder off the list.
CLUTTER = (".DS_Store", "._*", "Thumbs.db", "desktop.ini")


class Reason(enum.Enum):
    NOT_ARCHIVED = "not archived"
    CHANGED = (
        "changed since it was archived (if only its modified time changed, run "
        "`icedepot archive` on the folder again to check its content)"
    )
    CHANGED_SINCE_HASHED = "changed since it was hashed"
    NOT_CONFIRMED = (
        "archived, but its modified time was not recorded: run `icedepot archive` on the "
        "folder again to confirm it"
    )
    OTHER_BUCKET = (
        "archived only in another bucket, not in the current one (run `icedepot archive` on "
        "the folder to archive it in the current bucket)"
    )
    IGNORED = "ignored by a pattern, not archived"
    LEFT_OUT = "left out by your rules, and not known to be in the archive as it is now"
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
    into: str  # the folder of the archive its files are looked for in
    # The bucket checked; None when no bucket is known, and then no file is safe.
    bucket: str | None = None
    safe: list[SafeFile] = field(default_factory=list)
    not_safe: list[NotSafe] = field(default_factory=list)
    # Topmost safe folders, relative to the root; "" is the root itself.
    safe_folders: list[str] = field(default_factory=list)
    # Paths confirmed by this run's hashes whose modified time the catalog does not hold yet:
    # (record, modified time). ``record_confirmations`` saves them, so a later report
    # from the catalog alone also finds these files safe.
    confirmations: list[tuple[PathRecord, int]] = field(default_factory=list)
    # When the files were looked at. What changed since is not known.
    checked: datetime = field(default_factory=lambda: datetime.now(UTC))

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

    @property
    def key_prefixes(self) -> list[str]:
        """The folders of the listed keys: the one the files were saved in, and for a copy that is
        stored elsewhere the first folder of its key."""
        own = f"{DATA_PREFIX}{self.into}/"
        return sorted(
            {
                own if item.key.startswith(own) else "/".join(item.key.split("/", 2)[:2]) + "/"
                for item in self.safe
            }
        )

    @property
    def files_not_safe(self) -> int:
        return sum(1 for item in self.not_safe if item.reason in FILE_REASONS)


FILE_REASONS = frozenset(
    {
        Reason.NOT_ARCHIVED,
        Reason.LEFT_OUT,
        Reason.OTHER_BUCKET,
        Reason.CHANGED,
        Reason.CHANGED_SINCE_HASHED,
        Reason.NOT_CONFIRMED,
    }
)

NOT_RECORDED = "a bucket the catalog did not record"


class NoteError(Exception):
    """The note could not be written."""


def _parents(rel_path: str) -> list[str]:
    """``a/b/c.jpg`` → ``["", "a", "a/b"]``."""
    parts = rel_path.split("/")[:-1]
    return [""] + ["/".join(parts[: index + 1]) for index in range(len(parts))]


def _inside_any(rel_path: str, folders: list[str]) -> bool:
    return any(folder == "" or rel_path.startswith(folder + "/") for folder in folders)


def _unchanged(item: ScannedFile, size: int, mtime_ns: int) -> bool:
    """Read the file's details again, straight from the file.

    The scan's values can come from the folder listing, which on Windows can lag behind a
    file that is open for writing. Any doubt (gone, no longer a regular file) means changed.
    """
    try:
        now = os.stat(item.io_path, follow_symlinks=False)
    except OSError:
        return False
    return stat.S_ISREG(now.st_mode) and (now.st_size, now.st_mtime_ns) == (size, mtime_ns)


Decision = tuple[SafeFile | NotSafe, tuple[PathRecord, int] | None]


def _decide(item: ScannedFile, records: list[PathRecord], hashed: HashedFile | None) -> Decision:
    """The decision for a file with at least one record, and a confirmation when one is due."""
    if hashed is not None:
        same = [r for r in records if r.sha256 == hashed.sha256 and r.size == hashed.size]
        if not same:
            return NotSafe(item.rel_path, Reason.CHANGED), None
        if not _unchanged(item, hashed.size, hashed.mtime_ns):
            return NotSafe(item.rel_path, Reason.CHANGED_SINCE_HASHED), None
        known = [r for r in same if hashed.mtime_ns in r.recorded_times()]
        record = (known or same)[0]
        confirm = None if known else (record, hashed.mtime_ns)
        return SafeFile(item.rel_path, record.key, hashed.size, record.bucket), confirm
    for record in records:
        if record.size == item.size and item.mtime_ns in record.recorded_times():
            if not _unchanged(item, item.size, item.mtime_ns):
                return NotSafe(item.rel_path, Reason.CHANGED), None
            return SafeFile(item.rel_path, record.key, item.size, record.bucket), None
    if any(r.mtime_ns is None and r.size == item.size for r in records):
        return NotSafe(item.rel_path, Reason.NOT_CONFIRMED), None
    return NotSafe(item.rel_path, Reason.CHANGED), None


def _elsewhere(catalog: Catalog, into: str, rel_path: str, bucket: str | None) -> NotSafe:
    """Not archived in ``bucket``: say so, naming the other buckets that hold it, if any."""
    others = catalog.other_buckets_at_path(*place(into, rel_path), bucket)
    if not others:
        return NotSafe(rel_path, Reason.NOT_ARCHIVED)
    names = ", ".join(NOT_RECORDED if name is None else name for name in others)
    return NotSafe(rel_path, Reason.OTHER_BUCKET, f"in {names}")


def build(
    scan: ScanResult,
    into: str,
    catalog: Catalog,
    bucket: str | None,
    hashed: Mapping[str, HashedFile] | None = None,
) -> Report:
    """The report for a scanned folder, against ``bucket`` (None: no bucket known, none safe).
    ``into`` is the folder of the archive that its files were saved in.

    Only objects in ``bucket`` count. Without ``hashed``, each file is matched to the catalog
    by size and modified time. With ``hashed`` (an archive run's hashes by relative path), a
    file hashed in that run is matched by SHA-256 and size, and must still have the size and
    modified time read when it was hashed. When the scan listed chosen files only, no folder is
    ever called safe: its other files were not checked. A file that the person's rules leave
    out can have been archived before the rule: without ``hashed`` it is looked up like the
    others. With it, every safe file was read by a run, and a file left out was not: it is
    never safe then.
    """
    report = Report(root=scan.root, into=into, bucket=bucket)
    folders: set[str] = set()
    blocked: set[str] = set()
    has_safe: set[str] = set()

    def block(rel_path: str) -> None:
        blocked.update(_parents(rel_path))

    ruled_out = {item.file.rel_path: item.why for item in scan.ruled_out}
    for item in [*scan.files, *(item.file for item in scan.ruled_out)]:
        folders.update(_parents(item.rel_path))
        records = catalog.records_at_path(*place(into, item.rel_path), bucket)
        decided: SafeFile | NotSafe
        confirm = None
        if item.rel_path in ruled_out and hashed is not None:
            decided = NotSafe(item.rel_path, Reason.LEFT_OUT)
        elif records:
            decided, confirm = _decide(item, records, (hashed or {}).get(item.rel_path))
        else:
            decided = _elsewhere(catalog, into, item.rel_path, bucket)
        if item.rel_path in ruled_out and isinstance(decided, NotSafe):
            decided = NotSafe(item.rel_path, Reason.LEFT_OUT, ruled_out[item.rel_path])
        if confirm is not None:
            report.confirmations.append(confirm)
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
    if not scan.chosen_only:
        report.safe_folders = sorted(
            folder for folder in safe if not folder or folder.rpartition("/")[0] not in safe
        )
    report.not_safe.sort(key=lambda item: item.rel_path)
    if ruled_out:
        report.safe.sort(key=lambda item: item.rel_path)
    return report


def record_confirmations(report: Report, catalog: Catalog) -> int:
    """Save the modified times this run confirmed by hash. Returns how many were saved."""
    for record, mtime_ns in report.confirmations:
        catalog.record_seen(record, mtime_ns)
    return len(report.confirmations)


def printable(text: str) -> str:
    """Show control characters (such as a line break in a file name) as escapes.

    Used for every file name or key shown in a note or a terminal: names can come from other
    computers through sync or a rebuild, and a control character could rewrite the terminal.
    """
    return "".join(
        char.encode("unicode_escape").decode("ascii")
        if unicodedata.category(char) == "Cc"
        else char
        for char in text
    )


def note_text(
    report: Report, version: str, now: datetime | None = None, *, old_catalog: str = ""
) -> str:
    """The plain-text "where did my files go" note, listing only safe files. ``old_catalog``
    says how old the catalog is, when it was not synced with the bucket first."""
    moment = (now or datetime.now().astimezone()).astimezone()
    looked = report.checked.astimezone()
    buckets = [report.bucket] if report.bucket else report.buckets
    if buckets:
        bucket = ", ".join(buckets)
    else:
        bucket = "the IceDepot bucket of your AWS account (icedepot-<account-id>-<region>)"
    size = report.safe_bytes
    prefixes = ", ".join(printable(p) for p in report.key_prefixes) or printable(
        f"{DATA_PREFIX}{report.into}/"
    )
    lines = [
        "IceDepot: where did my files go",
        "===============================",
        "",
        f"Written on {moment:%Y-%m-%d %H:%M} (UTC{moment:%z}) by IceDepot {version}.",
        "",
        "The files listed below were copied to Amazon S3 Glacier Deep Archive by IceDepot,",
        "checked after upload (size and checksums). On this computer they had the same size and",
        f"modified time when last looked at, on {looked:%Y-%m-%d %H:%M} (UTC{looked:%z}).",
        "IceDepot did not delete them: if they are gone from this computer, you removed them",
        "yourself. A file changed after that time is not in the archive as it is now.",
        *(["", *textwrap.wrap(printable(old_catalog), 88)] if old_catalog else []),
        "",
        f"Folder on this computer: {printable(str(report.root))}",
        f"Folder in the archive: {printable(report.into)}",
        f"Bucket: {bucket}",
        f"Key prefix: {prefixes}",
        f"Files listed: {len(report.safe)} ({size:,} bytes)",
        f"Files left out because they were not safe to delete: {report.files_not_safe}",
        "",
        "How to get files back",
        "- With IceDepot: icedepot restore add KEY adds files to the restore basket,",
        "  icedepot restore request asks S3 to restore them (it shows the cost first),",
        "  icedepot restore status says when they are ready, and icedepot restore download",
        "  gets them back and checks them. The restore page of icedepot serve does the same.",
        "  On a computer without the catalog, run icedepot sync first.",
        "- Without IceDepot, in the AWS console (S3, then the bucket):",
        "  1. Find the file under its key, listed below.",
        "  2. Choose Actions, then Initiate restore. Choose Bulk retrieval and a number of days.",
        "  3. Wait up to 48 hours, then choose Download.",
        "  Restoring and downloading cost money: check the price before restoring many files.",
        "- The bucket's _manifests/ folder lists every archived file with its SHA-256 checksum.",
        "",
        "Files (path in the folder -> key in the bucket)",
    ]
    lines += [f"{printable(item.rel_path)} -> {printable(item.key)}" for item in report.safe]
    return "\n".join(lines) + "\n"


def _comparable(path: Path) -> str:
    """The resolved path, compared case-insensitively where file systems usually are."""
    text = unicodedata.normalize("NFC", str(path.resolve()))
    return text.casefold() if sys.platform in ("win32", "darwin") else text


def _under(path: Path, folder: Path) -> bool:
    """True when an existing folder above ``path`` is ``folder`` itself.

    Catches what a text comparison misses, such as a case-insensitive drive (FAT, exFAT,
    NTFS) used from Linux.
    """
    for parent in Path(os.path.abspath(path)).parents:
        try:
            if parent.exists() and os.path.samefile(parent, folder):
                return True
        except OSError:
            continue
    return False


def check_note_path(path: Path, folder: Path) -> None:
    """Refuse a note path that is taken or inside the folder it describes.

    A note inside the folder would be deleted with the files it lists, losing the record.
    """
    if os.path.lexists(path):
        raise NoteError(
            f"{path} already exists. IceDepot never replaces a file: choose a new name."
        )
    note, root = _comparable(path), _comparable(folder)
    if note == root or note.startswith(root.rstrip(os.sep) + os.sep) or _under(path, folder):
        raise NoteError(
            f"{path} is inside {folder}, the folder it describes: it would be deleted with "
            "the files it lists. Save the note somewhere else."
        )


def write_note(text: str, path: Path, folder: Path) -> None:
    """Create ``path`` with ``text``. Never replaces or changes an existing file or folder."""
    check_note_path(path, folder)
    try:
        handle = open(path, "x", encoding="utf-8", newline="\n")  # noqa: SIM115
    except FileExistsError:
        raise NoteError(
            f"{path} already exists. IceDepot never replaces a file: choose a new name."
        ) from None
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
