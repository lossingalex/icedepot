# SPDX-License-Identifier: Apache-2.0
"""The folder of the archive that files are saved in (specs/archive-folders).

It is a path of one or more names, such as ``photo/mobile``. The name of the chosen folder is
added at its end unless the user says not to: ``photo`` and the folder ``2016`` of the computer
make ``photo/2016``. A file keeps its path in the chosen folder below that. The catalog calls the
first name of the whole path the collection, and the rest the path in it.
"""

from __future__ import annotations

import os
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from icedepot.core import places
from icedepot.core.catalog import STATUS_VERIFIED, Catalog

# The longest file name on common file systems, so that each folder can be restored.
MAX_NAME_BYTES = 255
# A key can have 1,024 bytes: "data/", the folder, and at least one more name after it.
MAX_PATH_BYTES = 1024 - len("data/") - 2
# Unicode categories refused in names: control, format (invisible, such as zero-width or
# direction marks), line and paragraph separators.
_INVISIBLE = frozenset({"Cc", "Cf", "Zl", "Zp"})
SUGGESTIONS = 8
NOTHING = "Type a folder, or keep the name of the folder you chose."


class PlanError(Exception):
    """The plan cannot be built, for example because of a folder name that cannot be used."""


# Names


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _fault(name: str) -> str:
    """Why no folder of the archive can be called ``name``, in NFC form. "" when one can."""
    if not name:
        return "This folder has no name of its own. Type one for the archive."
    if name in (".", ".."):
        return f"{name!r} cannot be the name of a folder."
    for char in ("/", "\\"):
        if char in name:
            return f"The name of a folder cannot hold {char!r}: {name!r}."
    if any(unicodedata.category(char) in _INVISIBLE for char in name):
        return (
            "The name of a folder cannot hold control characters, invisible characters or line "
            "breaks."
        )
    if name != name.strip():
        return f"The name of a folder cannot start or end with a space: {name!r}."
    try:
        size = len(name.encode("utf-8"))
    except UnicodeEncodeError:
        return "The name of this folder holds characters that cannot be saved."
    if size > MAX_NAME_BYTES:
        return (
            f"The name of a folder can be at most {MAX_NAME_BYTES} bytes long "
            "(about 255 letters, fewer with accents or other scripts)."
        )
    return ""


def _read(typed: str) -> tuple[str, str]:
    """The path that the user typed, in the form it is stored in, and why it cannot be used."""
    names = [name.strip() for name in _nfc(typed).replace("\\", "/").split("/")]
    names = [name for name in names if name]
    fault = next(filter(None, map(_fault, names)), "")
    path = "/".join(names)
    if not fault and len(path.encode("utf-8")) > MAX_PATH_BYTES:
        fault = "This folder path is too long. Use shorter names or fewer folders."
    return path, fault


def clean(typed: str) -> str:
    """The path that the user typed, "" for none. Slashes at the ends, doubled ones and spaces
    around a name do not count. Raises PlanError."""
    path, fault = _read(typed)
    if fault:
        raise PlanError(fault)
    return path


def own_name(folder: Path) -> str:
    """The name of a folder of this computer, not that of a folder a link points to. Raises
    PlanError when the archive cannot have a folder of that name."""
    name = _nfc(Path(os.path.abspath(folder)).name)
    if fault := _fault(name):
        raise PlanError(fault)
    return name


def whole(typed: str, folder: Path, *, keep_name: bool = True) -> str:
    """The folder of the archive for the files of ``folder``. Raises PlanError."""
    path = clean(typed)
    if not keep_name:
        if not path:
            raise PlanError(NOTHING)
        return path
    return clean(places.join(path, own_name(folder)) if path else own_name(folder))


def exact(folder: Path, given: str | None = None) -> str:
    """The folder of the archive ``given`` as a whole, or else the folder's own name. Raises
    PlanError."""
    if given is None:
        return own_name(folder)
    path = clean(given)
    if not path:
        raise PlanError("The folder of the archive has no name. Type one.")
    return path


def place(into: str, rel_path: str) -> tuple[str, str]:
    """Where the file ``rel_path`` of the chosen folder goes: its collection, and the path in it."""
    collection, _, path = places.join(into, rel_path).partition("/")
    return collection, path


# The form


@dataclass(frozen=True)
class Choice:
    """What the form holds for a folder of the archive."""

    typed: str = ""
    keep_name: bool = True


UNTOUCHED = Choice()


def choice_for(into: str, name: str) -> Choice:
    """What to type and tick so that the folder called ``name`` goes to ``into``."""
    above, _, last = into.rpartition("/")
    return Choice(above, True) if last == name else Choice(into, False)


def last_place(cat: Catalog, bucket: str | None, folder: Path) -> str | None:
    """The folder of the archive that ``folder`` went to last, None when that is not known."""
    rows = cat.query(
        "SELECT collection FROM batches WHERE bucket = ? AND source = ? "
        "ORDER BY started_at DESC, id DESC LIMIT 1",
        (bucket, os.path.abspath(folder)),
    )
    try:
        return exact(folder, str(rows[0][0])) if rows else None
    except PlanError:  # from a catalog another program changed
        return None


# The folders that are there


def known(cat: Catalog, bucket: str | None) -> dict[str, int]:
    """Every folder of the archive, as the Folders page shows them, with the number of files in
    it and below. Those the user made count too, also when they are empty."""
    found: dict[str, int] = {}
    # What is left of the path without its last name: rtrim takes the letters of that name off.
    rows = cat.query(
        "SELECT place_collection, "
        "rtrim(place_path, replace(place_path, '/', '')) AS above, count(*) "
        "FROM objects WHERE bucket = ? AND status = ? GROUP BY place_collection, above",
        (bucket, STATUS_VERIFIED),
    )
    here = [
        (places.join(str(first), str(above).rstrip("/")), int(files))
        for first, above, files in rows
    ]
    here += [(places.join(*made), 0) for made in cat.folders(bucket)]
    for path, files in here:
        while path:
            found[path] = found.get(path, 0) + files
            path = path.rpartition("/")[0]
    return found


def _usable(path: str) -> bool:
    """Whether typing ``path`` gives that folder: names from the computer can hold anything."""
    return _read(path) == (path, "")


def _searched(text: str) -> str:
    return _nfc(text).replace("\\", "/").casefold()


def suggest(paths: Iterable[str], typed: str, limit: int = SUGGESTIONS) -> tuple[list[str], int]:
    """The folders of ``paths`` that hold the typed text, best first, and how many more there
    are. Those with the text in their own name come before those that only are in such a folder:
    there can be many of them. Then those that start with it, those with a name that does, and the
    others. With nothing typed, those at the top come first."""
    text = _searched(typed).strip().lstrip("/")

    def rank(path: str) -> tuple[int, int, str, str]:
        low = path.casefold()
        if not text:
            return path.count("/"), 0, low, path
        own = low.rfind(text) + len(text) > low.rfind("/") + 1
        starts = 0 if low.startswith(text) else 1 if f"/{text}" in low else 2
        return (0 if own else 1), starts, low, path

    fits = [path for path in set(paths) if text in path.casefold() and _usable(path)]
    fits.sort(key=rank)
    return fits[:limit], max(0, len(fits) - limit)


def _same_but_for_case(paths: Iterable[str], path: str) -> str:
    """``path`` with the names of the folders that are there, where only the capital letters
    differ. ``path`` itself when nothing differs, or the folder is there as it was typed."""
    spelled: dict[str, set[str]] = {}
    for one in paths:
        spelled.setdefault(one.casefold(), set()).add(one)
    here = ""
    for name in path.split("/"):
        wanted = places.join(here, name) if here else name
        there = spelled.get(wanted.casefold(), set())
        here = wanted if wanted in there or not there else min(there)
    return here


@dataclass(frozen=True)
class Preview:
    """What the form shows of the folder the files will be saved in."""

    into: str = ""
    problem: str = ""
    files: int | None = None  # in that folder now; None when it is a new folder
    # Another folder that was probably meant, and why.
    instead: str = ""
    why: str = ""


CASE = "case"
TWICE = "twice"


def preview(folders: Mapping[str, int], choice: Choice, name: str | None) -> Preview:
    """What ``choice`` means for the chosen folder called ``name``, or for no folder yet."""
    typed, fault = _read(choice.typed)
    if fault:
        return Preview(problem=fault)
    kept = _nfc(name) if name is not None and choice.keep_name else ""
    if name is not None and choice.keep_name and (fault := _fault(kept)):
        return Preview(problem=f"{fault} Untick the box to leave that name out.")
    into, fault = _read("/".join(part for part in (typed, kept) if part))
    if not into and not choice.keep_name:
        fault = NOTHING
    if fault:
        return Preview(problem=fault)
    files = folders.get(into)
    if kept and files is None and typed.rpartition("/")[2].casefold() == kept.casefold():
        return Preview(into, "", files, typed, TWICE)
    other = _same_but_for_case(folders, into) if into else ""
    return Preview(into, "", files, other, CASE) if other != into else Preview(into, "", files)
