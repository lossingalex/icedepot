# SPDX-License-Identifier: Apache-2.0
"""File sizes as people write them: ``500 KB``, ``1.5 GB``. 1 KB is 1,000 bytes."""

from __future__ import annotations

import re
from decimal import Decimal

# At most 15 digits on each side of the dot, and at most a million TB: more than any file, and a
# number SQLite can hold.
_SIZE = re.compile(r"^\s*([0-9]{1,15}(?:\.[0-9]{1,15})?)\s*([kmgt]?b?|bytes?)?\s*$", re.IGNORECASE)
_UNITS = {"": 1, "k": 10**3, "m": 10**6, "g": 10**9, "t": 10**12}
MAX_SIZE = 10**18


class SizeError(ValueError):
    """A text that is not a size; the message names it."""


def parse(text: str) -> int:
    """Bytes from text such as ``2000``, ``500KB``, ``10 MB`` or ``1.5GB``."""
    found = _SIZE.match(text)
    if found:
        unit = (found.group(2) or "").lower()
        size = round(Decimal(found.group(1)) * _UNITS["" if unit.startswith("b") else unit[:1]])
        if size <= MAX_SIZE:
            return size
    raise SizeError(f"{text!r} is not a size: use a number of bytes, or 500KB, 10MB, 1.5GB.")


def exact(size: int) -> str:
    """The size in its largest unit, without rounding: ``1.5 MB``. ``parse`` reads it back."""
    for name, factor in (("TB", 10**12), ("GB", 10**9), ("MB", 10**6), ("KB", 10**3)):
        if size >= factor:
            return f"{(Decimal(size) / factor).normalize():f} {name}"
    return "1 byte" if size == 1 else f"{size} bytes"
