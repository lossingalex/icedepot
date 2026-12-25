# SPDX-License-Identifier: Apache-2.0
"""The files a person wants to leave out of the archive (SPEC 4.1, specs/leave-out-rules).

A file is left out by its name, its type or its size. These rules come on top of the list of
system and temporary files that the scan always leaves out. They only decide what is read and
uploaded: a file they leave out is listed with the reason, it stays where it is, and it is never
called safe to delete unless it is in the archive already.
"""

from __future__ import annotations

import fnmatch
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import cached_property

from icedepot.core import file_icons, sizes

MAX_NAMES = 200
MAX_NAME_BYTES = 255  # the longest name of a file on most disks

# The types a person can leave out, by the name of their icon, and what they are called. The
# type comes from the end of the file's name, as for the icons.
TYPES = {
    "photo": "Photos",
    "video": "Videos",
    "audio": "Music and sound",
    "pdf": "PDFs",
    "document": "Documents",
    "spreadsheet": "Spreadsheets",
    "presentation": "Presentations",
    "text": "Text files",
    "archive": "Compressed files",
    file_icons.UNKNOWN: "Every other type",
}
_REASONS = {
    "photo": "a photo",
    "video": "a video",
    "audio": "a sound file",
    "pdf": "a PDF",
    "document": "a document",
    "spreadsheet": "a spreadsheet",
    "presentation": "a presentation",
    "text": "a text file",
    "archive": "a compressed file",
    file_icons.UNKNOWN: "a type IceDepot does not know",
}


# Several patterns written as one: "*.bak, *.old", "draft*; old*", "*.bak *.old". A comma or a
# space alone can be part of a name.
_SEVERAL = re.compile(r"[,;]\s*\*|\*\s*[,;]|^\*\.\w+\s+\*")


class RuleError(ValueError):
    """A rule that cannot be used. The message says why, for the person who wrote it."""


def _comparable(text: str) -> str:
    return unicodedata.normalize("NFC", text).lower()


def _pattern(names: Iterable[str]) -> re.Pattern[str]:
    """One expression that matches the names of any of these patterns. Only ``*`` and ``?`` are
    special: a bracket stands for itself, as in ``photo [1].jpg``."""
    plain = (_comparable(name).replace("[", "[[]") for name in names)
    return re.compile("|".join(map(fnmatch.translate, plain)) or r"(?!)")


def name_matches(name: str, patterns: Iterable[str]) -> bool:
    """Case-insensitive match on the NFC form of the name and of each pattern."""
    lowered = _comparable(name)
    return any(fnmatch.fnmatchcase(lowered, _comparable(pattern)) for pattern in patterns)


@dataclass(frozen=True)
class Rules:
    """What to leave out: names (``*.bak``), types (keys of ``TYPES``), and files smaller or
    larger than a size in bytes."""

    names: tuple[str, ...] = ()
    types: tuple[str, ...] = ()
    smaller_than: int | None = None
    larger_than: int | None = None

    def __bool__(self) -> bool:
        return self != NO_RULES

    @cached_property
    def _names(self) -> tuple[re.Pattern[str], ...]:
        return tuple(_pattern([name]) for name in self.names)

    @cached_property
    def _any_name(self) -> re.Pattern[str]:
        return _pattern(self.names)

    def why(self, name: str, size: int) -> str:
        """Why a file called ``name`` is left out, or "" when it is not."""
        lowered = _comparable(name)
        if self._any_name.match(lowered):
            for given, pattern in zip(self.names, self._names, strict=True):
                if pattern.match(lowered):
                    return f"its name matches {given}"
        if self.types and (kind := file_icons.icon_for(name)) in self.types:
            return _REASONS[kind]
        if self.smaller_than is not None and size < self.smaller_than:
            return f"smaller than {sizes.exact(self.smaller_than)}"
        if self.larger_than is not None and size > self.larger_than:
            return f"larger than {sizes.exact(self.larger_than)}"
        return ""

    def adding(self, names: Iterable[str]) -> Rules:
        """These rules with more patterns for names, such as those of ``--ignore``."""
        return replace(self, names=tuple(dict.fromkeys((*self.names, *names))))

    def changed(
        self,
        *,
        add: Iterable[str] = (),
        remove: Iterable[str] = (),
        add_types: Iterable[str] = (),
        remove_types: Iterable[str] = (),
        smaller_than: str | None = None,
        larger_than: str | None = None,
    ) -> Rules:
        """These rules with some changes, or RuleError. A size left at None stays, and "none"
        takes it away. A name or a type to remove must be there."""
        gone, gone_types = {_comparable(name.strip()) for name in remove}, set(remove_types)
        if strange := sorted(gone - {_comparable(name) for name in self.names}):
            raise RuleError(f"{strange[0]!a} is not one of the names left out.")
        if strange := sorted(gone_types - set(self.types)):
            raise RuleError(f"{strange[0]!a} is not one of the types left out.")

        def size(new: str | None, old: int | None) -> str:
            if new is None:
                return "" if old is None else sizes.exact(old)
            return "" if new.strip().lower() == "none" else new

        return checked(
            [*(name for name in self.names if _comparable(name) not in gone), *add],
            [*(kind for kind in self.types if kind not in gone_types), *add_types],
            size(smaller_than, self.smaller_than),
            size(larger_than, self.larger_than),
        )

    def lines(self) -> list[str]:
        """The rules in words, one line for each kind."""
        found = []
        if self.names:
            found.append(f"Names: {', '.join(self.names)}")
        if self.types:
            found.append(f"Types: {', '.join(TYPES[kind] for kind in self.types)}")
        if self.smaller_than is not None:
            found.append(f"Files smaller than {sizes.exact(self.smaller_than)}")
        if self.larger_than is not None:
            found.append(f"Files larger than {sizes.exact(self.larger_than)}")
        return found


NO_RULES = Rules()


def _clean_name(name: str) -> str:
    name = unicodedata.normalize("NFC", name.strip())
    if "/" in name or "\\" in name:
        raise RuleError(f"{name} has a slash. Write the name of a file, without its folder.")
    if '"' in name or any(unicodedata.category(char) in ("Cc", "Cs") for char in name):
        raise RuleError(f"{name!a} has a character that cannot be used here.")
    if _SEVERAL.search(name):
        raise RuleError(f"{name} looks like several names. Write each one on its own.")
    if len(name.encode("utf-8")) > MAX_NAME_BYTES:
        raise RuleError(f"{name[:40]}... is longer than the name of a file can be.")
    if name and not name.strip("*?."):
        raise RuleError(f"{name} would leave out nearly every file. Write a part of the name too.")
    return name


def _clean_size(text: str) -> int | None:
    if not text.strip():
        return None
    try:
        size = sizes.parse(text)
    except sizes.SizeError as error:
        raise RuleError(str(error)) from None
    if not size:
        raise RuleError("The size must be more than 0.")
    return size


def checked(
    names: Iterable[str] = (),
    types: Iterable[str] = (),
    smaller_than: str = "",
    larger_than: str = "",
) -> Rules:
    """The rules a person wrote, or RuleError. Empty names and texts mean no such rule."""
    kept: dict[str, str] = {}
    for name in names:
        if clean := _clean_name(name):
            kept.setdefault(_comparable(clean), clean)
    if len(kept) > MAX_NAMES:
        raise RuleError(f"At most {MAX_NAMES} names can be left out.")
    chosen = set(types)
    unknown = sorted(chosen - TYPES.keys())
    if unknown:
        raise RuleError(f"{unknown[0]!a} is not a type. The types are {', '.join(TYPES)}.")
    if chosen == TYPES.keys():
        raise RuleError("Every type is chosen, so nothing would be archived. Keep at least one.")
    smallest, largest = _clean_size(smaller_than), _clean_size(larger_than)
    if smallest is not None and largest is not None and smallest > largest:
        raise RuleError(
            "Nothing would be archived: every file is smaller than "
            f"{sizes.exact(smallest)} or larger than {sizes.exact(largest)}."
        )
    return Rules(
        tuple(kept.values()), tuple(kind for kind in TYPES if kind in chosen), smallest, largest
    )
