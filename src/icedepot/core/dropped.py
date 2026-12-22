# SPDX-License-Identifier: Apache-2.0
"""Which files and folders on this computer were dropped on a page.

A browser gives a page the name of a dropped folder and the names inside it, never its path.
On macOS the system still holds the paths of the last drag, so IceDepot reads them there and
compares the two. Only a full match is accepted: anything else is refused with ``DropError``,
and the person is asked to choose the folder another way. Names are read, and the first bytes
of a dropped file to tell a Finder alias.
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
ALIAS_START = b"book\x00\x00\x00\x00mark"  # a Finder alias is a small bookmark file


class DropError(Exception):
    """What was dropped cannot be used. The text says why, for the person."""


@dataclass(frozen=True)
class Item:
    """One dropped thing as the browser sees it. ``inside`` are names in a folder (the first
    ones of a large folder), None for a file."""

    name: str
    inside: tuple[str, ...] | None = None


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def from_page(text: str) -> list[Item]:
    """The items a page sent: ``[{"name": "2019", "inside": ["a.jpg"]}, {"name": "b.jpg"}]``."""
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
        items.append(Item(name, None if inside is None else tuple(inside)))
    if not items:
        raise DropError(UNSURE)
    return items


def _is_alias(path: Path) -> bool:
    """Whether a file is a Finder alias. A cloud-only file is not read: that would download it."""
    try:
        found = os.stat(path)
        if not stat.S_ISREG(found.st_mode) or scanner.is_cloud_only(found):
            return False
        with path.open("rb") as handle:
            return handle.read(len(ALIAS_START)) == ALIAS_START
    except OSError:
        return False


def _holds(folder: Path, inside: Sequence[str]) -> bool:
    """Whether ``folder`` holds every name the browser saw in the dropped folder. When it saw
    none, the folder must have nothing a browser shows (it leaves out links and hidden files)."""
    try:
        with os.scandir(folder) as entries:
            found = {_nfc(entry.name): entry.is_symlink() for entry in entries}
    except OSError as error:
        reason = local_paths.read_problem(error)
        raise DropError(f"{folder} cannot be opened: {reason}.") from None
    if inside:
        return all(_nfc(name) in found for name in inside)
    return all(link or name.startswith(".") for name, link in found.items())


def match(items: Sequence[Item], paths: Sequence[str]) -> list[Path]:
    """The paths of the dropped ``items``, when ``paths`` (the system's last drag) are the same
    things: as many, with the same names, folders holding the same names. Raises DropError."""
    by_name = {_nfc(os.path.basename(path)): Path(path) for path in paths if os.path.isabs(path)}
    names = [_nfc(item.name) for item in items]
    if not items or not len(items) == len(paths) == len(by_name) or set(names) != set(by_name):
        raise DropError(UNSURE)
    matched: list[Path] = []
    for name, item in zip(names, items, strict=True):
        path = by_name[name]
        if _is_alias(path):
            raise DropError(
                f"{path.name} is a Finder alias, not the folder or file itself. In Finder, choose "
                "File, Show Original, and drop the original."
            )
        if item.inside is None:
            same = path.is_file()
        else:
            same = path.is_dir() and _holds(path, item.inside)
        if not same:
            raise DropError(UNSURE)
        matched.append(path)
    return matched
