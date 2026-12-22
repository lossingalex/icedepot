# SPDX-License-Identifier: Apache-2.0
"""Which files and folders on this computer were dropped on a page.

A browser gives a page the name of a dropped folder and the names inside it, and the size and
modified time of a dropped file, never a path. On macOS the system still holds the paths of the
last drag, so IceDepot reads them there and compares the two. Only a full match is accepted:
anything else is refused with ``DropError``, and the person is asked to choose the folder another
way. Names, sizes and times are read, and the first bytes of a dropped file to tell a Finder
alias.
"""

from __future__ import annotations

import json
import os
import stat
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from icedepot.core import local_paths, scanner

UNSURE = (
    "IceDepot could not tell for certain what was dropped, so nothing was chosen. Choose it "
    "with the buttons below, or type its path."
)
# A page sends at most this many names of a folder (the same number is in drop.js).
MOST_NAMES = 2000
SAME_TIME_MS = 1000  # browsers round the modified time of a file differently
ALIAS_START = b"book\x00\x00\x00\x00mark"  # a Finder alias is a small bookmark file


class DropError(Exception):
    """What was dropped cannot be used. The text says why, for the person."""


@dataclass(frozen=True)
class Item:
    """One dropped thing as the browser sees it. ``inside`` are the names in a folder (the first
    ``MOST_NAMES`` of a large one), None for a file. ``size`` and ``modified`` (milliseconds
    since 1970) are of a file."""

    name: str
    inside: tuple[str, ...] | None = None
    size: int = 0
    modified: int = 0


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def from_page(text: str) -> list[Item]:
    """The items a page sent: ``[{"name": "2019", "inside": ["a.jpg"]}, {"name": "b.jpg",
    "size": 3, "modified": 1766422800000}]``."""
    try:
        given = json.loads(text)
    except (ValueError, RecursionError):
        raise DropError(UNSURE) from None
    items: list[Item] = []
    for one in given if isinstance(given, list) else []:
        name = one.get("name") if isinstance(one, dict) else None
        inside = one.get("inside") if isinstance(one, dict) else None
        if not isinstance(name, str) or not name:
            raise DropError(UNSURE)
        if inside is not None and not (
            isinstance(inside, list) and all(isinstance(child, str) for child in inside)
        ):
            raise DropError(UNSURE)
        if inside is not None:
            items.append(Item(name, tuple(inside)))
            continue
        size, modified = one.get("size"), one.get("modified")
        if type(size) is not int or type(modified) is not int:
            raise DropError(UNSURE)
        items.append(Item(name, None, size, modified))
    if not items:
        raise DropError(UNSURE)
    return items


def _cannot_open(path: Path, error: OSError) -> DropError:
    return DropError(f"{path} cannot be opened: {local_paths.read_problem(error)}.")


def _is_alias(path: Path) -> bool:
    """Whether a file on this computer is a Finder alias."""
    try:
        with path.open("rb") as handle:
            return handle.read(len(ALIAS_START)) == ALIAS_START
    except OSError:
        return False


def _is_hidden(entry: os.DirEntry[str]) -> bool:
    """Whether a browser may leave the entry out of a folder: links and hidden files."""
    if entry.is_symlink() or entry.name.startswith(".") or entry.name == "Icon\r":
        return True
    flags = getattr(entry.stat(follow_symlinks=False), "st_flags", 0)
    return bool(flags & stat.UF_HIDDEN)


def _same_names(folder: Path, inside: Sequence[str]) -> bool:
    """Whether ``folder`` holds the names the browser saw in the dropped folder, and no other
    unless there were too many to send. What a browser may leave out does not count."""
    try:
        with os.scandir(folder) as entries:
            found = {_nfc(entry.name): _is_hidden(entry) for entry in entries}
    except OSError as error:
        raise _cannot_open(folder, error) from None
    seen = {name for name in map(_nfc, inside) if not name.startswith(".")}
    if len(inside) >= MOST_NAMES:
        return seen <= found.keys()
    shown = {name for name, hidden in found.items() if not hidden}
    return shown <= seen <= found.keys()


def _same(path: Path, item: Item) -> bool:
    """Whether ``path`` is the dropped ``item``. Raises DropError for a Finder alias, and when
    ``path`` cannot be looked at."""
    try:
        found = os.stat(path)
    except FileNotFoundError:
        return False
    except OSError as error:
        raise _cannot_open(path, error) from None
    if stat.S_ISDIR(found.st_mode):
        return item.inside is not None and _same_names(path, item.inside)
    if not stat.S_ISREG(found.st_mode):
        return False
    # A cloud-only file is not opened: that would download it.
    if not scanner.is_cloud_only(found) and _is_alias(path):
        raise DropError(
            f"{path.name} is a Finder alias, not the folder or file itself. In Finder, choose "
            "File, Show Original, and drop the original."
        )
    return (
        item.inside is None
        and found.st_size == item.size
        and abs(found.st_mtime_ns // 10**6 - item.modified) <= SAME_TIME_MS
    )


def match(items: Sequence[Item], paths: Sequence[str]) -> list[Path]:
    """The paths of the dropped ``items``, when ``paths`` (the system's last drag) are the same
    things: as many, with the same names, folders holding the same names, files with the same
    size and modified time. Raises DropError."""
    by_name = {_nfc(os.path.basename(path)): Path(path) for path in paths if os.path.isabs(path)}
    names = [_nfc(item.name) for item in items]
    if not items or not len(items) == len(paths) == len(by_name) or set(names) != set(by_name):
        raise DropError(UNSURE)
    matched = [by_name[name] for name in names]
    if not all(_same(path, item) for path, item in zip(matched, items, strict=True)):
        raise DropError(UNSURE)
    return matched
