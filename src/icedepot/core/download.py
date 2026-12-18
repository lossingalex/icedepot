# SPDX-License-Identifier: Apache-2.0
"""Download restored files and check their SHA-256 (SPEC 4.4, 5.3 step 5; specs/restore-downloads).

Each ready file of a requested basket goes to ``<folder>/<collection>/<path>``. A file is only
ever created where none exists (exclusive create), so nothing on the computer is overwritten;
when the name is taken by another file, the download goes to ``name (restored).ext``. The bytes
are hashed while they arrive and compared with the catalog's SHA-256. A download that stopped
part way is resumed in the same file with a ``Range`` request, only while that file is still
the one the download wrote (same device and file number). No local file is deleted,
moved, renamed, replaced or truncated: a damaged copy stays where it is and is reported.

Free-download mode stops at the free internet transfer left this month, counted from what
IceDepot downloaded on this computer (``restores.sqlite``, table ``fetched``).
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import IO, Any

from botocore.exceptions import BotoCoreError, ClientError

from icedepot.core import local_paths, restore
from icedepot.core.restore import Basket, Download, Item, Store

CHUNK = 1024 * 1024
FREE_NAME_TRIES = 1000
_NOT_RESTORED = "InvalidObjectState"

DiskFree = Callable[[Path], int]


class DownloadError(Exception):
    """A basket could not be downloaded at all. The message says why."""


@dataclass
class Progress:
    """How far a download is, for a page or a progress line."""

    files_total: int = 0
    files_done: int = 0
    bytes_total: int = 0
    bytes_done: int = 0
    current: str = ""


@dataclass
class Result:
    """What a download did. Paths are local paths as text."""

    basket: Basket
    folder: Path
    verified: list[tuple[str, str]] = field(default_factory=list)
    already: list[tuple[str, str]] = field(default_factory=list)
    done_before: int = 0
    damaged: list[tuple[str, str]] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)
    not_ready: int = 0
    waiting: list[str] = field(default_factory=list)
    next_month: date | None = None
    fetched: int = 0
    earlier_damaged: list[str] = field(default_factory=list)
    renamed: list[tuple[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.damaged and not self.failed


def default_folder(basket_id: str) -> Path:
    """Where a basket goes when no folder is given: a folder in the user's Downloads."""
    return Path.home() / "Downloads" / f"IceDepot restore {basket_id}"


def _disk_free(path: Path) -> int:
    return shutil.disk_usage(local_paths.long_path(path)).free


def _unsafe_part(part: str, system: str) -> bool:
    if part in ("", ".", "..") or "\x00" in part:
        return True
    # A backslash is a separator on Windows, where it is replaced; elsewhere it is refused.
    return system != local_paths.WINDOWS and "\\" in part


def local_parts(item: Item, system: str = sys.platform) -> list[str] | None:
    """The folder and file names of an item on this system, or None when one is unsafe.

    On Windows, characters Windows does not allow are replaced (``local_paths.windows_name``);
    the key in the archive keeps them.
    """
    parts = [item.collection, *item.path.split("/")]
    if not item.path or any(_unsafe_part(part, system) for part in parts):
        return None
    return [local_paths.local_name(part, system) for part in parts]


def target_path(folder: Path, item: Item, system: str = sys.platform) -> Path | None:
    """Where an item goes in ``folder``, or None when its name would leave the folder."""
    parts = local_parts(item, system)
    if parts is None:
        return None
    target = folder.joinpath(*parts)
    return target if _inside(target, folder) else None


def renamed_for_system(item: Item, system: str = sys.platform) -> bool:
    """True when the item gets another name on this system than in the archive."""
    parts = local_parts(item, system)
    return parts is not None and parts != [item.collection, *item.path.split("/")]


def file_id(found: os.stat_result) -> str:
    """Which file this is on its drive (device and file number), to tell it from another file
    put later at the same path."""
    return f"{found.st_dev}:{found.st_ino}"


def free_name(target: Path, attempt: int) -> Path:
    """``name.ext`` (attempt 0), ``name (restored).ext``, ``name (restored 2).ext``..."""
    if attempt == 0:
        return target
    label = "restored" if attempt == 1 else f"restored {attempt}"
    return target.with_name(f"{target.stem} ({label}){target.suffix}")


def file_sha256(path: Path, limit: int | None = None) -> tuple[str, int]:
    """The SHA-256 of a local file (its first ``limit`` bytes when given) and the bytes read."""
    digest = hashlib.sha256()
    read = 0
    with local_paths.long_path(path).open("rb") as handle:
        while limit is None or read < limit:
            want = CHUNK if limit is None else min(CHUNK, limit - read)
            block = handle.read(want)
            if not block:
                break
            digest.update(block)
            read += len(block)
    return digest.hexdigest(), read


def _same_file(path: Path, item: Item) -> bool:
    try:
        opened = local_paths.long_path(path)
        if not opened.is_file() or opened.stat().st_size != item.size:
            return False
        return file_sha256(path)[0] == item.sha256
    except OSError:
        return False


def _inside(path: Path, folder: Path) -> bool:
    try:
        return local_paths.resolved(path).is_relative_to(local_paths.resolved(folder))
    except (OSError, RuntimeError, ValueError):
        return False


def _reason(error: ClientError | BotoCoreError | OSError) -> str:
    if isinstance(error, OSError):
        return f"the file could not be written ({type(error).__name__})"
    if isinstance(error, ClientError):
        code = str(error.response.get("Error", {}).get("Code", ""))
        if code == _NOT_RESTORED:
            return "S3 has no restored copy of it (it may have expired)"
    return restore._reason(error)


@dataclass
class _Plan:
    item: Item
    target: Path
    resume: Path | None = None
    offset: int = 0
    earlier: list[str] = field(default_factory=list)

    @property
    def remaining(self) -> int:
        return self.item.size - self.offset


class _Downloader:
    def __init__(
        self,
        store: Store,
        s3: Any,
        basket: Basket,
        result: Result,
        clock: restore.Clock,
        progress: Callable[[Progress], None] | None,
        state: Progress,
        system: str = sys.platform,
    ) -> None:
        self.store = store
        self.s3 = s3
        self.basket = basket
        self.result = result
        self.clock = clock
        self.progress = progress
        self.state = state
        self.system = system

    def _tell(self) -> None:
        if self.progress is not None:
            self.progress(self.state)

    def _fetched(self, size: int) -> None:
        self.store._add_fetched(restore.month_of(self.clock()), size)
        self.result.fetched += size

    def _open_new(self, target: Path) -> tuple[Path, IO[bytes]]:
        local_paths.long_path(target.parent).mkdir(parents=True, exist_ok=True)
        for attempt in range(FREE_NAME_TRIES):
            path = free_name(target, attempt)
            try:
                return path, local_paths.long_path(path).open("xb")
            except FileExistsError:
                continue
        raise FileExistsError(f"no free name for {target.name}")

    def run(self, plan: _Plan) -> None:
        item = plan.item
        self.state.current = f"{item.collection}/{item.path}"
        self._tell()
        try:
            self._run(plan)
        finally:
            self.state.files_done += 1
            self._tell()

    def _run(self, plan: _Plan) -> None:
        item, basket_id = plan.item, self.basket.id
        digest = hashlib.sha256()
        offset = 0
        if plan.resume is not None:
            hashed, offset = _hash_prefix(plan.resume, plan.offset, digest)
            if not hashed:
                plan.resume, offset = None, 0
                digest = hashlib.sha256()
        response = None
        if offset < item.size:
            try:
                options: dict[str, Any] = {"Bucket": self.basket.bucket, "Key": item.key}
                if offset:
                    options["Range"] = f"bytes={offset}-"
                response = self.s3.get_object(**options)
            except (ClientError, BotoCoreError) as error:
                reason = _reason(error)
                if plan.resume is not None:
                    self.store._download_ended(
                        basket_id, item.key, restore.DOWNLOADING, self.clock(), reason
                    )
                    self.result.failed.append((item.key, reason))
                else:
                    self._fail(plan, reason)
                return
            if offset and not response.get("ContentRange"):
                self._fail(plan, "S3 sent the whole file instead of the part left")
                return
        handle: IO[bytes]
        try:
            if plan.resume is not None:
                path = plan.resume
                handle = local_paths.long_path(path).open("ab")
            else:
                path, handle = self._open_new(plan.target)
        except OSError as error:
            self._fail(plan, _reason(error))
            return
        try:
            identity = file_id(os.fstat(handle.fileno()))
        except OSError:
            identity = None  # never resumed then: a later run starts again under a free name
        self.store._download_started(
            basket_id, item.key, str(path), self.clock(), plan.earlier, identity
        )
        received = 0
        try:
            with handle:
                if response is not None:
                    for block in response["Body"].iter_chunks(CHUNK):
                        handle.write(block)
                        digest.update(block)
                        received += len(block)
                        self.state.bytes_done += len(block)
                        self._tell()
        except (ClientError, BotoCoreError, OSError) as error:
            self._fetched(received)
            reason = f"stopped part way: {_reason(error)}. Download again to resume it."
            self.store._download_ended(
                basket_id, item.key, restore.DOWNLOADING, self.clock(), reason
            )
            self.result.failed.append((item.key, reason))
            return
        self._fetched(received)
        total = offset + received
        if total == item.size and digest.hexdigest() == item.sha256:
            self.store._download_ended(basket_id, item.key, restore.VERIFIED, self.clock())
            self.result.verified.append((item.key, str(path)))
            if renamed_for_system(item, self.system):
                self.result.renamed.append((item.key, str(path)))
            return
        reason = (
            f"SHA-256 differs from the archive ({total:,} of {item.size:,} bytes received)"
            if total != item.size
            else "SHA-256 differs from the archive"
        )
        self.store._download_ended(basket_id, item.key, restore.DAMAGED, self.clock(), reason)
        self.result.damaged.append((item.key, str(path)))

    def _fail(self, plan: _Plan, reason: str) -> None:
        item = plan.item
        self.store._download_started(
            self.basket.id, item.key, str(plan.target), self.clock(), plan.earlier
        )
        self.store._download_ended(
            self.basket.id, item.key, restore.DOWNLOAD_FAILED, self.clock(), reason
        )
        self.result.failed.append((item.key, reason))


def _hash_prefix(path: Path, expected: int, digest: Any) -> tuple[bool, int]:
    """Feed the bytes already in ``path`` to ``digest``; False when they cannot be used."""
    try:
        opened = local_paths.long_path(path)
        size = opened.stat().st_size
        if size != expected:
            return False, 0
        with opened.open("rb") as handle:
            while block := handle.read(CHUNK):
                digest.update(block)
    except OSError:
        return False, 0
    return True, size


def _plan(
    folder: Path, item: Item, record: Download | None, result: Result, system: str
) -> _Plan | None:
    """What to do for one ready item; None when it is already done or cannot be done."""
    earlier = list(record.earlier) if record else []
    if record is not None:
        recorded = Path(record.path)
        found_file = local_paths.long_path(recorded).is_file()
        if record.state == restore.VERIFIED and found_file and _inside(recorded, folder):
            result.done_before += 1
            return None
        if record.state == restore.DAMAGED and local_paths.long_path(recorded).exists():
            earlier.append(record.path)
            result.earlier_damaged.append(record.path)
    target = target_path(folder, item, system)
    if target is None:
        result.failed.append((item.key, "unsafe path: it would leave the chosen folder"))
        return None
    if record is not None and record.state == restore.DOWNLOADING and record.file_id:
        recorded = Path(record.path)
        opened = local_paths.long_path(recorded)
        try:
            found = opened.stat() if opened.is_file() else None
        except OSError:
            found = None
        # Resume only in the very file this download wrote: another file put at the same
        # path (the partial one deleted, a copy from elsewhere put there) is never touched.
        if (
            found is not None
            and file_id(found) == record.file_id
            and found.st_size <= item.size
            and _inside(recorded, folder)
        ):
            return _Plan(item, target, resume=recorded, offset=found.st_size, earlier=earlier)
    if _same_file(target, item):
        result.already.append((item.key, str(target)))
        return _Plan(item, target, offset=-1, earlier=earlier)
    return _Plan(item, target, earlier=earlier)


def download(
    store: Store,
    s3: Any,
    basket_id: str,
    folder: Path,
    *,
    free_only: bool = False,
    clock: restore.Clock = restore._utc_now,
    disk_free: DiskFree = _disk_free,
    progress: Callable[[Progress], None] | None = None,
    system: str = sys.platform,
) -> Result:
    """Download the ready files of a requested basket into ``folder`` and check them.

    ``system`` is ``sys.platform``: on Windows, names Windows does not allow are changed
    (``local_paths.windows_name``) and listed in ``Result.renamed``.

    Raises DownloadError when the basket is unknown, not requested, or the disk has no room.
    Each file's outcome is recorded in ``restores.sqlite`` and listed in the result.
    """
    basket = store.basket(basket_id)
    if basket is None:
        raise DownloadError(f"No restore basket {basket_id}.")
    if basket.requested_at is None:
        raise DownloadError("This basket was not requested yet: there is nothing to download.")
    folder = Path(folder).expanduser()
    if not folder.is_absolute():
        folder = Path.cwd() / folder
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise DownloadError(
            f"The folder {folder} cannot be made ({type(error).__name__})."
        ) from None
    if not folder.is_dir():
        raise DownloadError(f"{folder} is not a folder.")
    now = clock()
    result = Result(basket=basket, folder=folder)
    records = store.downloads(basket.id)
    plans: list[_Plan] = []
    for item in basket.items:
        if item.state != restore.READY:
            result.not_ready += 1
            continue
        plan = _plan(folder, item, records.get(item.key), result, system)
        if plan is None:
            continue
        if plan.offset < 0:
            store._download_started(basket.id, item.key, str(plan.target), now, plan.earlier)
            store._download_ended(basket.id, item.key, restore.VERIFIED, now)
            continue
        plans.append(plan)
    if free_only:
        left = restore.free_left(store, now)
        chosen: list[_Plan] = []
        for plan in plans:
            if plan.remaining <= left:
                chosen.append(plan)
                left -= plan.remaining
            else:
                result.waiting.append(plan.item.key)
        if result.waiting:
            result.next_month = restore.next_month_start(now)
        plans = chosen
    needed = sum(plan.remaining for plan in plans)
    try:
        room = disk_free(folder)
    except OSError:
        room = needed
    if needed > room:
        raise DownloadError(
            f"Not enough free disk space in {folder}: {restore.gigabytes(needed)} to download, "
            f"{restore.gigabytes(room)} free."
        )
    state = Progress(files_total=len(plans), bytes_total=needed)
    worker = _Downloader(store, s3, basket, result, clock, progress, state, system)
    for plan in plans:
        worker.run(plan)
    updated = store.basket(basket.id)
    if updated is not None:
        result.basket = updated
    return result
