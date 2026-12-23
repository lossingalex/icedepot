# SPDX-License-Identifier: Apache-2.0
"""The room taken by the saved previews, and the limit on it (specs/preview-viewing).

``core/previews.py`` keeps a copy of each preview it downloads. This module lists those copies
and, when they take more than the limit, removes the ones used longest ago.

This is one of the two exceptions to safety rule 2 (no code path deletes a local file), and it
is kept narrow: only ``_remove`` deletes, and only copies found by ``saved_copies``: regular
files, never links, at ``previews/<2 hex>/<64 hex>/<a name IceDepot gives>``. Each of them can
be downloaded from the bucket again, and nothing in the bucket is touched.

When a copy was last used is its modified time, set by ``mark_used``: the access time is not
kept by every system, and other programs change it.
"""

from __future__ import annotations

import logging
import os
import re
import stat
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from icedepot.core import config, media, scanner, storage

log = logging.getLogger(__name__)

CACHE_FOLDER = "previews"
# Copies of one variant the cache may hold: more means earlier copies keep failing.
CACHE_COPIES = 3
GB = 10**9
# Room is made down to this share of the limit, so a full cache is not listed at every download.
KEEP_PERCENT = 90
# A copy used this recently may be on its way to a page: it stays.
IN_USE_SECONDS = 300
# A copy in use is marked at most this often.
MARK_EVERY_SECONDS = 60

_PREFIX = re.compile(r"[0-9a-f]{2}")
_SHA256 = re.compile(r"[0-9a-f]{64}")

# A copy is marked as used, or removed, by one thread at a time.
_ONE = threading.Lock()

Start = Callable[[Callable[[], None]], None]


def cache_root(folder: Path | None = None) -> Path:
    """The local preview cache: ``previews/`` in the app data folder."""
    return (folder or config.data_dir()) / CACHE_FOLDER


def copy_name(variant: str, copy: int = 0) -> str:
    """``<variant>.<ext>``, then ``<variant>.1.<ext>`` and ``<variant>.2.<ext>``."""
    extension = storage.thumbnail_extension(variant)
    return f"{variant}.{extension}" if copy == 0 else f"{variant}.{copy}.{extension}"


COPY_NAMES = frozenset(
    copy_name(variant, copy) for variant in media.VARIANTS for copy in range(CACHE_COPIES)
)


def limit_bytes(settings: config.Settings | None = None) -> int:
    """The limit in bytes, from the saved settings. Raises config.ConfigError."""
    return (settings or config.load()).preview_limit * GB


@dataclass(frozen=True)
class SavedCopy:
    """One copy of a preview in the cache. ``used`` is when it was last shown (epoch).

    ``path`` is text: a cache can hold hundreds of thousands of these."""

    path: str
    size: int
    used: float


@dataclass(frozen=True)
class Trimmed:
    """What making room did: copies removed, the bytes they took, and the bytes left."""

    removed: int
    freed: int
    left: int


def _folders(parent: str | Path, name: re.Pattern[str]) -> Iterator[tuple[str, str]]:
    """The name and path of the real folders in ``parent`` (no links) whose whole name matches."""
    try:
        with os.scandir(parent) as entries:
            found = [
                (entry.name, entry.path)
                for entry in entries
                if name.fullmatch(entry.name)
                and entry.is_dir(follow_symlinks=False)
                and not (os.name == "nt" and _is_link(entry.stat(follow_symlinks=False)))
            ]
    except OSError:
        return  # not there yet, or it cannot be read: nothing to count
    yield from found


def saved_copies(root: Path) -> Iterator[SavedCopy]:
    """The copies IceDepot saved under ``root``. Anything else there is left out."""
    for prefix, prefix_path in _folders(root, _PREFIX):
        for sha256, folder in _folders(prefix_path, _SHA256):
            if not sha256.startswith(prefix):
                continue
            with suppress(OSError), os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name not in COPY_NAMES:
                        continue
                    with suppress(OSError):
                        # Not entry.stat(): on Windows it can give an old size and time.
                        found = os.lstat(entry.path)
                        if stat.S_ISREG(found.st_mode):
                            yield SavedCopy(entry.path, found.st_size, found.st_mtime)


def _is_link(found: os.stat_result) -> bool:
    """A symbolic link, or a Windows junction, which Python reports as a plain folder."""
    tag = getattr(found, "st_reparse_tag", 0)
    return stat.S_ISLNK(found.st_mode) or tag == scanner.IO_REPARSE_TAG_MOUNT_POINT


def usage(root: Path | None = None) -> int:
    """The bytes the saved copies take."""
    return sum(copy.size for copy in saved_copies(root or cache_root()))


def mark_used(path: Path, now: float | None = None) -> bool:
    """Remember that the copy at ``path`` was shown. False when it is not there any more.
    Never changes what a link leads to."""
    moment = time.time() if now is None else now
    with _ONE:
        try:
            found = os.lstat(path)
        except OSError:
            return False
        if stat.S_ISREG(found.st_mode) and abs(moment - found.st_mtime) >= MARK_EVERY_SECONDS:
            with suppress(OSError):
                if not any(_is_link(os.lstat(one)) for one in (path.parent, path.parent.parent)):
                    os.utime(path, (moment, moment))
    return True


def _never() -> bool:
    return False


def trim(
    root: Path, limit: int, *, now: float | None = None, stop: Callable[[], bool] = _never
) -> Trimmed:
    """Remove the copies used longest ago when all of them take more than ``limit`` bytes.

    Goes down to 90% of the limit. Copies used in the last minutes stay, and one that cannot
    be removed (open in another program on Windows) is skipped, so more may be left. Ends early
    when ``stop`` says so.
    """
    moment = time.time() if now is None else now
    copies = list(saved_copies(root))
    left = sum(copy.size for copy in copies)
    if left <= limit:
        return Trimmed(0, 0, left)
    removed = freed = 0
    for copy in sorted(copies, key=lambda copy: copy.used):
        if left - freed <= limit * KEEP_PERCENT // 100 or stop():
            break
        if abs(moment - copy.used) < IN_USE_SECONDS:
            continue
        gone = _remove(copy)
        if gone is not None:
            removed += gone
            freed += copy.size
    return Trimmed(removed, freed, left - freed)


def _remove(copy: SavedCopy) -> bool | None:
    """Remove one copy found by ``saved_copies``, then its folders when they are empty.

    A copy shown or written again since it was listed is no longer that copy: it stays. Returns
    None then, True when the copy was removed, and False when it was gone already (another
    IceDepot made room too): its room is free all the same.
    """
    path = Path(copy.path)
    try:
        with _ONE:
            found = os.lstat(path)
            same = (found.st_size, found.st_mtime) == (copy.size, copy.used)
            if not stat.S_ISREG(found.st_mode) or not same:
                return None
            path.unlink()
    except FileNotFoundError:
        return False
    except OSError:
        return None
    with suppress(OSError):  # the system refuses to remove a folder that is not empty
        for folder in (path.parent, path.parent.parent):
            folder.rmdir()
    return True


def in_background(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="icedepot-preview-room", daemon=True).start()


def at_once(work: Callable[[], None]) -> None:
    work()


class Keeper:
    """Keeps the cache within its limit while previews are downloaded.

    Listing the cache can take seconds, so it is not done for every download: ``saved`` adds up
    what was downloaded since the last check, and starts a check when one is due.
    """

    def __init__(self, root: Path | None = None, *, start: Start = in_background) -> None:
        self._root = root
        self._start = start
        self._guard = threading.Lock()  # the numbers below
        self._work = threading.Lock()  # one check at a time
        self._known: int | None = None  # bytes at the last check
        self._since = 0  # bytes downloaded after it
        self._checking = False
        self._limits = 0  # how many times a limit was chosen

    @property
    def root(self) -> Path:
        return self._root or cache_root()

    def saved(self, size: int) -> None:
        """A copy of ``size`` bytes was just downloaded. Never raises, never waits for a check
        (unless ``start`` does the work at once)."""
        turn = self._limits  # before the limit is read: one chosen after it ends this check
        try:
            limit = limit_bytes()
        except config.ConfigError as error:
            log.warning("The limit on the saved previews cannot be read: %s", error)
            return
        with self._guard:
            self._since += size
            if self._checking or not self._due(limit):
                return
            self._checking = True
        root = self.root  # read now: the work may run later, in another thread
        try:
            self._start(lambda: self._check(root, limit, turn))
        except RuntimeError as error:  # no new thread can start, as when the server stops
            log.warning("The saved previews were not checked: %s", error)
            with self._guard:
                self._checking = False

    def make_room(self, limit: int) -> Trimmed:
        """Bring the cache within ``limit`` now, and wait for it."""
        return self._trim(self.root, limit, self._limits)

    def make_room_soon(self, limit: int, seconds: float) -> bool:
        """Bring the cache within ``limit`` in the background, and wait ``seconds`` for it at
        most: removing many copies takes long, and the program can end meanwhile. True when
        it is done. Work still going on for an earlier limit ends: it may have been too small."""
        root = self.root
        with self._guard:
            self._limits += 1
            turn = self._limits

        def work() -> None:
            try:
                self._trim(root, limit, turn)
            except Exception:
                log.exception("The saved previews could not be kept within their limit")

        thread = threading.Thread(target=work, name="icedepot-preview-room", daemon=True)
        thread.start()
        thread.join(seconds)
        return not thread.is_alive()

    def _due(self, limit: int) -> bool:
        """At the first download, after a tenth of the limit, and when the limit is passed. In
        that last case after 1% of it at the soonest: copies that cannot be removed would
        otherwise have the whole cache listed for each download."""
        if self._known is None or self._since * 10 >= limit:
            return True
        return self._known + self._since > limit and self._since * 100 >= limit

    def _check(self, root: Path, limit: int, turn: int) -> None:
        try:
            self._trim(root, limit, turn)
        except Exception:
            log.exception("The saved previews could not be kept within their limit")
        finally:
            with self._guard:
                self._checking = False

    def _trim(self, root: Path, limit: int, turn: int) -> Trimmed:
        with self._work:
            with self._guard:
                self._since = 0
            done = trim(root, limit, stop=lambda: self._limits != turn)
            with self._guard:
                self._known = done.left
        if done.removed:
            log.info("Removed %d saved previews (%d bytes)", done.removed, done.freed)
        return done
