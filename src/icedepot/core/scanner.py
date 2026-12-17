# SPDX-License-Identifier: Apache-2.0
"""Scan a chosen folder and hash its files (SPEC 5.1 steps 2 and 3, and 5.5).

Read-only (safety rule 2): files are listed with ``os.scandir`` and opened for reading only.
Listing never reads file content, so cloud-only files are not downloaded by a scan. Hashing
reads every file, so it first checks that the cloud-only files fit on the disk.
"""

from __future__ import annotations

import enum
import fnmatch
import hashlib
import os
import shutil
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_IGNORE = (
    ".DS_Store",
    "._*",
    "Thumbs.db",
    "desktop.ini",
    "~$*",  # Microsoft Office lock files
    ".~lock.*#",  # LibreOffice lock files
    "*.tmp",
)

GOOGLE_POINTER_SUFFIXES = frozenset(
    {
        ".gdoc",
        ".gsheet",
        ".gslides",
        ".gdraw",
        ".gform",
        ".gmap",
        ".gsite",
        ".gtable",
        ".gjam",
        ".gscript",
        ".glink",
    }
)

LIBRARY_BUNDLE_SUFFIXES = frozenset(
    {
        ".photoslibrary",
        ".photolibrary",
        ".aplibrary",
        ".migratedphotolibrary",
        ".migratedaplibrary",
    }
)

# macOS: the file's data is not on this disk (iCloud Drive "Optimize Mac Storage", File
# Provider). `stat.SF_DATALESS` exists only from Python 3.13, so it is defined here.
SF_DATALESS = 0x40000000
# Windows: cloud placeholder (OneDrive, iCloud for Windows, Google Drive) or offline file.
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x00400000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x00040000
FILE_ATTRIBUTE_OFFLINE = 0x00001000
_WINDOWS_CLOUD_ONLY = (
    FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_OFFLINE
)
# Windows: a junction (a folder link that is not a symbolic link).
IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003

CHUNK_SIZE = 1024 * 1024
FREE_SPACE_HEADROOM = 10**9  # 1 GB kept free after downloading cloud-only files


class ScanError(Exception):
    """The chosen folder cannot be scanned at all."""


class NotEnoughSpace(Exception):
    """Reading the cloud-only files would fill the disk."""

    def __init__(self, needed: int, free: int) -> None:
        super().__init__(f"needs {needed} bytes free, {free} free")
        self.needed = needed
        self.free = free


class SkipReason(enum.Enum):
    LINK = "link, not followed"
    GOOGLE_POINTER = "Google pointer file: export the document first"
    LIBRARY_BUNDLE = "library bundle: use the Apple Photos import"
    NOT_A_FILE = "not a regular file"


@dataclass(frozen=True)
class ScannedFile:
    rel_path: str
    path: Path
    size: int
    mtime_ns: int
    cloud_only: bool = False


@dataclass(frozen=True)
class Skipped:
    rel_path: str
    reason: SkipReason


@dataclass(frozen=True)
class Problem:
    """An entry that could not be read, with the reason."""

    rel_path: str
    reason: str


@dataclass
class ScanResult:
    root: Path
    files: list[ScannedFile] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)
    unreadable: list[Problem] = field(default_factory=list)

    @property
    def total_bytes(self) -> int:
        return sum(f.size for f in self.files)

    @property
    def cloud_only(self) -> list[ScannedFile]:
        return [f for f in self.files if f.cloud_only]

    @property
    def cloud_only_bytes(self) -> int:
        return sum(f.size for f in self.cloud_only)


@dataclass(frozen=True)
class HashedFile:
    file: ScannedFile
    sha256: str


@dataclass
class HashResult:
    hashed: list[HashedFile] = field(default_factory=list)
    changed: list[ScannedFile] = field(default_factory=list)
    unreadable: list[Problem] = field(default_factory=list)

    def duplicates(self) -> list[list[HashedFile]]:
        """Groups of two or more files with the same SHA-256, in scan order."""
        groups: dict[str, list[HashedFile]] = defaultdict(list)
        for item in self.hashed:
            groups[item.sha256].append(item)
        return [group for group in groups.values() if len(group) > 1]


def is_cloud_only(st: object) -> bool:
    """True if a stat result marks the file as a cloud placeholder whose data is elsewhere."""
    flags = getattr(st, "st_flags", 0) or 0
    attributes = getattr(st, "st_file_attributes", 0) or 0
    return bool(flags & SF_DATALESS) or bool(attributes & _WINDOWS_CLOUD_ONLY)


def _is_junction(st: object) -> bool:
    return getattr(st, "st_reparse_tag", 0) == IO_REPARSE_TAG_MOUNT_POINT


def _matches(name: str, patterns: Iterable[str]) -> bool:
    lowered = name.lower()
    return any(fnmatch.fnmatchcase(lowered, pattern.lower()) for pattern in patterns)


def _reason(error: OSError) -> str:
    return error.strerror or str(error)


def scan(folder: Path, extra_ignore: Sequence[str] = ()) -> ScanResult:
    """List the files under ``folder``. Reads names and stat values only, never content."""
    root = Path(folder)
    if not root.is_dir():
        raise ScanError(f"{root} is not a folder, or does not exist.")
    patterns = (*DEFAULT_IGNORE, *extra_ignore)
    result = ScanResult(root=root)
    try:
        _walk(root, "", patterns, result)
    except OSError as error:
        raise ScanError(f"{root} cannot be read: {_reason(error)}.") from None
    return result


def _walk(folder: Path, prefix: str, patterns: Sequence[str], result: ScanResult) -> None:
    """List one folder. Raises OSError only if ``folder`` itself cannot be listed."""
    with os.scandir(folder) as iterator:
        entries = sorted(iterator, key=lambda entry: entry.name)
    for entry in entries:
        rel = unicodedata.normalize("NFC", prefix + entry.name)
        try:
            st = entry.stat(follow_symlinks=False)
            is_link = entry.is_symlink() or _is_junction(st)
            is_dir = not is_link and entry.is_dir(follow_symlinks=False)
            is_file = not is_link and entry.is_file(follow_symlinks=False)
        except OSError as error:
            result.unreadable.append(Problem(rel, _reason(error)))
            continue
        if is_link:
            result.skipped.append(Skipped(rel, SkipReason.LINK))
        elif is_dir:
            if Path(entry.name).suffix.lower() in LIBRARY_BUNDLE_SUFFIXES:
                result.skipped.append(Skipped(rel, SkipReason.LIBRARY_BUNDLE))
                continue
            try:
                _walk(Path(entry.path), rel + "/", patterns, result)
            except OSError as error:
                result.unreadable.append(Problem(rel, _reason(error)))
        elif not is_file:
            result.skipped.append(Skipped(rel, SkipReason.NOT_A_FILE))
        elif _matches(entry.name, patterns):
            result.ignored.append(rel)
        elif Path(entry.name).suffix.lower() in GOOGLE_POINTER_SUFFIXES:
            result.skipped.append(Skipped(rel, SkipReason.GOOGLE_POINTER))
        else:
            result.files.append(
                ScannedFile(
                    rel_path=rel,
                    path=Path(entry.path),
                    size=st.st_size,
                    mtime_ns=st.st_mtime_ns,
                    cloud_only=is_cloud_only(st),
                )
            )


def check_free_space(result: ScanResult, disk_usage: Callable[[Path], int] | None = None) -> None:
    """Raise NotEnoughSpace if reading the cloud-only files would not leave 1 GB free."""
    cloud_bytes = result.cloud_only_bytes
    if not cloud_bytes:
        return
    free = (disk_usage or _free_bytes)(result.root)
    needed = cloud_bytes + FREE_SPACE_HEADROOM
    if free < needed:
        raise NotEnoughSpace(needed=needed, free=free)


def _free_bytes(path: Path) -> int:
    return shutil.disk_usage(path).free


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def hash_files(
    result: ScanResult,
    progress: Callable[[ScannedFile], None] | None = None,
    disk_usage: Callable[[Path], int] | None = None,
) -> HashResult:
    """SHA-256 of every scanned file. Checks free space first, before reading anything.

    A file whose size or modified time changes while it is read gets no hash and is
    reported as changed.
    """
    check_free_space(result, disk_usage)
    hashes = HashResult()
    for item in result.files:
        try:
            before = os.stat(item.path, follow_symlinks=False)
            digest = sha256_of(item.path)
            after = os.stat(item.path, follow_symlinks=False)
        except OSError as error:
            hashes.unreadable.append(Problem(item.rel_path, _reason(error)))
        else:
            same = (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns)
            if same:
                hashes.hashed.append(HashedFile(item, digest))
            else:
                hashes.changed.append(item)
        if progress is not None:
            progress(item)
    return hashes
