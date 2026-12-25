# SPDX-License-Identifier: Apache-2.0
"""Scan a chosen folder and hash its files (SPEC 5.1 steps 2 and 3, and 5.5).

Read-only (safety rule 2): files are listed with ``os.scandir`` and opened for reading only.
Listing never reads file content, so cloud-only files are not downloaded by a scan. Hashing
reads every file, so it first checks that the cloud-only files fit on the disk. Reading a
cloud-only file waits for its download, so several of them are read at the same time.
"""

from __future__ import annotations

import enum
import hashlib
import os
import queue
import shutil
import stat
import sys
import threading
import time
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from icedepot.core import local_paths
from icedepot.core.rules import NO_RULES, Rules, name_matches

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

# macOS 13 and earlier: iCloud Drive keeps a small hidden stub `.Name.icloud` in place of a
# file that is only in iCloud. Its real size is unknown until it is downloaded.
ICLOUD_STUB_SUFFIX = ".icloud"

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
# Windows: a file another program holds open for itself is tried again, a few seconds apart
# (an antivirus scan or a sync app often lets go quickly).
READ_TRIES = 3
READ_RETRY_SECONDS = 2.0
# Cloud-only files read, so downloaded, at the same time. macOS and the sync app put what is
# over their own limit in a queue (Apple lets an app set it from 1 to 128). Google gives an app
# about 1,600 downloads per minute and user: 8 small files at once stay under that.
CLOUD_READS = 8
SHARE_SECONDS = 0.2  # how often a download that waits for its share asks again
# When this many second tries in a row fail, the sync app itself is the problem (offline, signed
# out): the other files that failed are reported without a second try.
FAILED_RETRIES = 3
# How long an ended hashing waits for reads under way. One that hangs is left alone.
END_SECONDS = 3.0
FREE_SPACE_HEADROOM = 10**9  # 1 GB kept free after downloading cloud-only files


class ScanError(Exception):
    """The chosen folder cannot be scanned at all."""


class ReadingStopped(Exception):
    """The hashing was asked to stop, or ended early: no result is given."""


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
    ICLOUD_STUB = "iCloud placeholder: download it in Finder first"


@dataclass(frozen=True)
class ScannedFile:
    rel_path: str
    path: Path
    size: int
    mtime_ns: int
    cloud_only: bool = False
    ctime_ns: int = 0

    @property
    def io_path(self) -> Path:
        """The path to open: on Windows, with the long path prefix when it is long."""
        return local_paths.long_path(self.path)


@dataclass(frozen=True)
class Skipped:
    rel_path: str
    reason: SkipReason


@dataclass(frozen=True)
class RuledOut:
    """A file the person's rules leave out, and the rule in words."""

    file: ScannedFile
    why: str


@dataclass(frozen=True)
class Problem:
    """An entry that could not be read, with the reason."""

    rel_path: str
    reason: str
    folder: bool = False  # a folder that could not be opened: its files are not known


@dataclass
class ScanResult:
    root: Path
    files: list[ScannedFile] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)
    # Files the person's ``rules`` leave out. They are not read, so not downloaded either.
    ruled_out: list[RuledOut] = field(default_factory=list)
    rules: Rules = NO_RULES
    skipped: list[Skipped] = field(default_factory=list)
    unreadable: list[Problem] = field(default_factory=list)
    # True when only chosen files of ``root`` were listed: nothing is known of its other files.
    chosen_only: bool = False

    @property
    def total_bytes(self) -> int:
        return sum(f.size for f in self.files)

    @property
    def ruled_out_bytes(self) -> int:
        return sum(item.file.size for item in self.ruled_out)

    @property
    def cloud_only(self) -> list[ScannedFile]:
        return [f for f in self.files if f.cloud_only]

    @property
    def cloud_only_bytes(self) -> int:
        return sum(f.size for f in self.cloud_only)


@dataclass(frozen=True)
class HashedFile:
    """A file and its SHA-256, with the size and times read at hashing time. ``ctime_ns``
    changes with any write, also when a program puts the modified time back (0 on Windows)."""

    file: ScannedFile
    sha256: str
    size: int
    mtime_ns: int
    ctime_ns: int = 0


@dataclass
class HashResult:
    hashed: list[HashedFile] = field(default_factory=list)
    changed: list[ScannedFile] = field(default_factory=list)
    unreadable: list[Problem] = field(default_factory=list)

    def duplicates(self) -> list[list[HashedFile]]:
        """Groups of two or more non-empty files with the same SHA-256, in scan order.

        Empty files all share one hash and are not reported as duplicates.
        """
        groups: dict[str, list[HashedFile]] = defaultdict(list)
        for item in self.hashed:
            if item.size:
                groups[item.sha256].append(item)
        return [group for group in groups.values() if len(group) > 1]


# Times are saved in 64 bits, which ends in the years 1677 and 2262.
DATE_LIMIT_NS = 2**63


def _ctime_ns(st: os.stat_result) -> int:
    """When the file was last written or changed. Windows gives its creation time instead."""
    if sys.platform == "win32" or not -DATE_LIMIT_NS <= st.st_ctime_ns < DATE_LIMIT_NS:
        return 0
    return st.st_ctime_ns


def is_cloud_only(st: object) -> bool:
    """True if a stat result marks the file as a cloud placeholder whose data is elsewhere."""
    flags = getattr(st, "st_flags", 0) or 0
    attributes = getattr(st, "st_file_attributes", 0) or 0
    return bool(flags & SF_DATALESS) or bool(attributes & _WINDOWS_CLOUD_ONLY)


def _is_junction(st: object) -> bool:
    return getattr(st, "st_reparse_tag", 0) == IO_REPARSE_TAG_MOUNT_POINT


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _is_bundle(name: str) -> bool:
    return Path(name).suffix.lower() in LIBRARY_BUNDLE_SUFFIXES


def _is_icloud_stub(name: str) -> bool:
    return name.startswith(".") and name.lower().endswith(ICLOUD_STUB_SUFFIX) and len(name) > 8


def _valid_unicode(name: str) -> bool:
    """False for names that are not valid Unicode (kept by Python as lone surrogates)."""
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _reason(error: OSError) -> str:
    return local_paths.read_problem(error)


@dataclass(frozen=True)
class Target:
    """What to archive: a folder, or the chosen files ``names`` directly inside it."""

    folder: Path
    names: tuple[str, ...] | None = None


def _name_on_disk(folder_names: Sequence[str], name: str) -> str | None:
    """The listed name that is ``name``, whatever its Unicode form or (when only one name
    fits, as on a disk that ignores case) its case."""
    exact = [n for n in folder_names if _nfc(n) == _nfc(name)]
    found = exact or [n for n in folder_names if _nfc(n).casefold() == _nfc(name).casefold()]
    return _nfc(found[0]) if len(found) == 1 else None


@contextmanager
def refusals_said(path: Path) -> Iterator[None]:
    """Turn a refusal of the system into a ScanError with the reason: no permission, a name too
    long, or a network share that went away."""
    try:
        yield
    except OSError as error:
        raise ScanError(f"{path} cannot be read: {_reason(error)}.") from None


def choose(paths: Sequence[Path]) -> Target:
    """The target for the paths a user gave: one folder, or files that share a folder.

    Files keep the place they have in their folder, so archiving the whole folder later finds
    them already archived. Raises ScanError. Reads names only.
    """
    if not paths:
        raise ScanError("Choose a folder or files to archive.")
    with refusals_said(paths[0]):
        if len(paths) == 1 and not paths[0].is_file():
            return Target(paths[0])  # scan() says when it is not a folder
    files = [Path(os.path.abspath(path)) for path in paths]
    for given, path in zip(paths, files, strict=True):
        with refusals_said(path):
            if path.is_dir():
                raise ScanError(f"{given} is a folder. Give one folder, or files of one folder.")
            if not path.is_file():
                raise ScanError(f"{given} is not a file, or does not exist.")
    folders = {path.parent for path in files}
    if len(folders) > 1:
        raise ScanError("The files are in different folders. Archive them one folder at a time.")
    folder = files[0].parent
    try:
        listed = os.listdir(local_paths.long_path(folder))
    except OSError as error:
        raise ScanError(f"{folder} cannot be read: {_reason(error)}.") from None
    names: list[str] = []
    for path in files:
        name = _name_on_disk(listed, path.name)
        if name is None:
            raise ScanError(f"{path.name} was not found under that name in {folder}.")
        if name not in names:
            names.append(name)
    return Target(folder, tuple(names))


def scan(folder: Path, rules: Rules = NO_RULES, names: Sequence[str] | None = None) -> ScanResult:
    """List the files under ``folder``. Reads names and stat values only, never content.

    Files the ``rules`` leave out are listed apart, with the reason.

    With ``names``, only those files directly inside the folder are listed, by the same rules.
    """
    root = Path(folder)
    with refusals_said(root):
        if not root.is_dir():
            raise ScanError(f"{root} is not a folder, or does not exist.")
        parts = root.resolve().parts
    if any(_is_bundle(part) for part in parts):
        raise ScanError(
            f"{root} is inside a library bundle, which IceDepot never scans. "
            "Photo libraries go through the Apple Photos import."
        )
    result = ScanResult(root=root, rules=rules, chosen_only=names is not None)
    wanted = None if names is None else frozenset(_nfc(name) for name in names)
    pending: list[tuple[Path, str]] = []
    seen: set[str] = set()
    try:
        _scan_folder(root, "", result, pending, seen, wanted)
    except OSError as error:
        raise ScanError(f"{root} cannot be read: {_reason(error)}.") from None
    if wanted is not None:
        _check_chosen(result, wanted)
        return result
    # Folders are listed with an explicit stack, not recursion, so deep trees cannot
    # overflow Python's recursion limit. Pushed in reverse to keep name order.
    while pending:
        folder_path, rel = pending.pop()
        try:
            _scan_folder(folder_path, rel + "/", result, pending, seen)
        except OSError as error:
            result.unreadable.append(Problem(rel, _reason(error), folder=True))
    return result


def _check_chosen(result: ScanResult, wanted: frozenset[str]) -> None:
    """List every chosen name the scan did not find as a file, so none goes unnoticed."""
    found = {item.rel_path for item in result.files}
    found.update(result.ignored)
    found.update(item.file.rel_path for item in result.ruled_out)
    found.update(item.rel_path for item in result.skipped)
    found.update(item.rel_path for item in result.unreadable)
    for name in sorted(wanted - found):
        result.unreadable.append(Problem(name, "no longer a file in this folder"))


def _scan_folder(
    folder: Path,
    prefix: str,
    result: ScanResult,
    pending: list[tuple[Path, str]],
    seen_names: set[str],
    wanted: frozenset[str] | None = None,
) -> None:
    """List one folder and queue its subfolders. Raises OSError if it cannot be listed.

    Files of a folder are listed before its subfolders' files; both in name order. With
    ``wanted``, every other entry is passed over.
    """
    with os.scandir(local_paths.long_path(folder)) as iterator:
        entries = sorted(iterator, key=lambda entry: entry.name)
    subfolders: list[tuple[Path, str]] = []
    for entry in entries:
        rel = _nfc(prefix + entry.name)
        if wanted is not None and rel not in wanted:
            continue
        if not _valid_unicode(entry.name):
            result.unreadable.append(
                Problem(
                    rel.encode("utf-8", "backslashreplace").decode(), "name is not valid Unicode"
                )
            )
            continue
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
            if _is_bundle(entry.name):
                result.skipped.append(Skipped(rel, SkipReason.LIBRARY_BUNDLE))
            else:
                subfolders.append((folder / entry.name, rel))
        elif not is_file:
            result.skipped.append(Skipped(rel, SkipReason.NOT_A_FILE))
        elif name_matches(entry.name, DEFAULT_IGNORE):
            result.ignored.append(rel)
        elif Path(entry.name).suffix.lower() in GOOGLE_POINTER_SUFFIXES:
            result.skipped.append(Skipped(rel, SkipReason.GOOGLE_POINTER))
        elif _is_icloud_stub(entry.name):
            result.skipped.append(Skipped(rel, SkipReason.ICLOUD_STUB))
        elif not -DATE_LIMIT_NS <= st.st_mtime_ns < DATE_LIMIT_NS:
            result.unreadable.append(Problem(rel, "its modified time is not a real date"))
        elif rel in seen_names:
            result.unreadable.append(
                Problem(rel, "another file has the same name in a different Unicode form")
            )
        else:
            seen_names.add(rel)
            found = ScannedFile(
                rel_path=rel,
                path=folder / entry.name,
                size=st.st_size,
                mtime_ns=st.st_mtime_ns,
                cloud_only=is_cloud_only(st),
                ctime_ns=_ctime_ns(st),
            )
            if why := result.rules.why(entry.name, st.st_size):
                result.ruled_out.append(RuledOut(found, why))
            else:
                result.files.append(found)
    pending.extend(reversed(subfolders))


def check_free_space(result: ScanResult, disk_usage: Callable[[Path], int] | None = None) -> None:
    """Raise NotEnoughSpace if reading the cloud-only files would not leave 1 GB free."""
    cloud_bytes = result.cloud_only_bytes
    if not cloud_bytes:
        return
    free = (disk_usage or free_bytes)(result.root)
    needed = cloud_bytes + FREE_SPACE_HEADROOM
    if free < needed:
        raise NotEnoughSpace(needed=needed, free=free)


def free_bytes(path: Path) -> int:
    return shutil.disk_usage(path).free


def sha256_of(path: Path, stopped: threading.Event | None = None) -> str:
    """The SHA-256 of a file. Raises ReadingStopped between two chunks once ``stopped`` is set."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_SIZE):
            if stopped is not None and stopped.is_set():
                raise ReadingStopped
            digest.update(chunk)
    return digest.hexdigest()


def _hash_one(
    item: ScannedFile,
    hashes: HashResult,
    wait: Callable[[float], None],
    stopped: threading.Event | None = None,
) -> None:
    path = item.io_path
    for attempt in range(1, READ_TRIES + 1):
        try:
            before = os.stat(path, follow_symlinks=False)
            if not stat.S_ISREG(before.st_mode):
                hashes.unreadable.append(Problem(item.rel_path, "no longer a regular file"))
                return
            digest = sha256_of(path, stopped)
            after = os.stat(path, follow_symlinks=False)
            break
        except OSError as error:
            if local_paths.in_use(error) and attempt < READ_TRIES:
                wait(READ_RETRY_SECONDS)
                continue
            hashes.unreadable.append(Problem(item.rel_path, _reason(error)))
            return
    if (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns):
        hashes.hashed.append(
            HashedFile(item, digest, after.st_size, after.st_mtime_ns, _ctime_ns(after))
        )
    else:
        hashes.changed.append(item)


def _hash_side_by_side(
    files: Sequence[ScannedFile],
    wait: Callable[[float], None],
    take: Callable[[int, HashResult], None],
    stop: Callable[[], bool] | None = None,
    cloud_reads: Callable[[], int] | None = None,
) -> None:
    """Hash ``files`` in threads and give each result to ``take``, in the calling thread, as it
    comes: cloud-only files ``CLOUD_READS`` at a time, and the files of this computer one at a
    time beside them (a hard disk reads several files at once more slowly than one by one).
    ``cloud_reads`` lowers the number of downloads from now on, asked before each of them.

    When ``stop`` says so (asked twice a second, also during long downloads), ReadingStopped is
    raised. Then, or when ``take`` or a file raises or Ctrl+C is pressed, the threads start no
    other file, and have ``END_SECONDS`` to end before the error goes on.
    """
    cloud: queue.SimpleQueue[int] = queue.SimpleQueue()
    local: queue.SimpleQueue[int] = queue.SimpleQueue()
    for index, item in enumerate(files):
        (cloud if item.cloud_only else local).put_nowait(index)
    done: queue.SimpleQueue[tuple[int, HashResult | BaseException]] = queue.SimpleQueue()
    stopped = threading.Event()

    def read(waiting: queue.SimpleQueue[int], number: int) -> None:
        while not stopped.is_set():
            if number and cloud_reads is not None and number >= cloud_reads():
                if waiting.empty():
                    return
                stopped.wait(SHARE_SECONDS)  # until another folder needs fewer downloads
                continue
            try:
                index = waiting.get_nowait()
            except queue.Empty:
                return
            part = HashResult()
            try:
                _hash_one(files[index], part, wait, stopped)
            except BaseException as error:  # raised again in the calling thread
                done.put_nowait((index, error))
                return
            done.put_nowait((index, part))

    lanes = [(cloud, number) for number in range(min(CLOUD_READS, cloud.qsize()))]
    if local.qsize():
        lanes.append((local, 0))
    # Daemon threads: a download that hangs never keeps the program alive after Ctrl+C.
    threads = [
        threading.Thread(target=read, args=lane, name="icedepot-read", daemon=True)
        for lane in lanes
    ]
    try:
        for thread in threads:
            thread.start()
        for _ in files:
            index, part = _next(done, stop)
            if isinstance(part, BaseException):
                raise part
            take(index, part)
    finally:
        stopped.set()
        until = time.monotonic() + END_SECONDS
        for thread in threads:
            if thread.ident is not None:  # started
                thread.join(max(0.0, until - time.monotonic()))


def _next(
    done: queue.SimpleQueue[tuple[int, HashResult | BaseException]],
    stop: Callable[[], bool] | None,
) -> tuple[int, HashResult | BaseException]:
    """The next result. Waits in short steps: ``stop`` is asked, and on Windows Ctrl+C is seen,
    only between them."""
    while True:
        if stop is not None and stop():
            raise ReadingStopped
        try:
            return done.get(timeout=0.5)
        except queue.Empty:
            continue


def _at(keep: Callable[[int, HashResult], None], index: int, _: int, part: HashResult) -> None:
    """``keep`` the result of the one file of a second try, which is file ``index`` of all."""
    keep(index, part)


def hash_files(
    result: ScanResult,
    progress: Callable[[ScannedFile], None] | None = None,
    disk_usage: Callable[[Path], int] | None = None,
    wait: Callable[[float], None] = time.sleep,
    stop: Callable[[], bool] | None = None,
    hashed: Callable[[HashedFile], None] | None = None,
    cloud_reads: Callable[[], int] | None = None,
    check_space: bool = True,
) -> HashResult:
    """SHA-256 of every scanned file. Checks free space first, before reading anything.

    A file whose size or modified time changes while it is read gets no hash and is
    reported as changed. A file another program holds closed to others (Windows) is tried
    again ``READ_TRIES`` times in all, ``wait`` seconds apart, then reported as in use.

    Several cloud-only files are read at once. One that cannot be read then is tried once more
    at the end, one file at a time, in case its download was refused because of the others; after
    ``FAILED_RETRIES`` failures in a row the rest is not tried again. The result is in the order
    of the scan, whichever file was read first. ``progress`` is called in the calling thread,
    once per file, when the file was read or failed for the first time; what it raises ends the
    hashing. ``hashed`` is called in the same thread with each hash as it is known. When ``stop``
    returns True the hashing ends with ReadingStopped, within a few seconds even when a download
    hangs. ``cloud_reads`` says how many downloads this folder may have at once now, when others
    are read beside it. Not ``check_space``: the caller checked the free space.
    """
    if check_space:
        check_free_space(result, disk_usage)
    files = result.files
    parts = [HashResult() for _ in files]
    again: list[int] = []

    def keep(index: int, part: HashResult) -> None:
        parts[index] = part
        if hashed is not None:
            for item in part.hashed:
                hashed(item)

    def take(index: int, part: HashResult) -> None:
        keep(index, part)
        if files[index].cloud_only and part.unreadable:
            again.append(index)
        if progress is not None:
            progress(files[index])

    _hash_side_by_side(files, wait, take, stop, cloud_reads)
    failed = 0
    for index in sorted(again):
        if failed == FAILED_RETRIES:
            break
        _hash_side_by_side([files[index]], wait, partial(_at, keep, index), stop)
        failed = failed + 1 if parts[index].unreadable else 0
    hashes = HashResult()
    for part in parts:
        hashes.hashed += part.hashed
        hashes.changed += part.changed
        hashes.unreadable += part.unreadable
    return hashes
