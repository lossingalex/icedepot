# SPDX-License-Identifier: Apache-2.0
"""Local paths on Windows: long paths, files in use, and names Windows does not allow.

SPEC 7 and 12 (platform notes). Keys keep the original names; only a restore to Windows
replaces the characters Windows refuses. Everything here is text handling: nothing reads,
writes or removes a file.

- ``long_path``: a path of 248 characters or more gets the ``\\\\?\\`` prefix on Windows, so
  it can be opened even when the system's long path setting is off. Paths shown to the
  user stay without it (``plain``).
- ``in_use``: Windows refuses to open a file another program holds open for itself
  (sharing or lock violation). ``read_problem`` says so in plain words.
- ``windows_name``: one file or folder name made valid on Windows.
"""

from __future__ import annotations

import ntpath
import os
import sys
from pathlib import Path

WINDOWS = "win32"
# Windows' MAX_PATH is 260; a folder must leave room for an 8.3 name inside it (248).
LONG = 248
EXTENDED = "\\\\?\\"
EXTENDED_UNC = "\\\\?\\UNC\\"
DEVICE = "\\\\.\\"

# Windows error numbers: another program has the file open (32) or locked a part of it (33).
SHARING_VIOLATION = 32
LOCK_VIOLATION = 33
IN_USE = (
    "in use by another program, which keeps it closed to others: close that program, "
    "then archive the folder again"
)

# Characters Windows refuses in a name: the reserved ones and the control characters.
_INVALID = frozenset('<>:"/\\|?*') | frozenset(chr(code) for code in range(32))
_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"{device}{number}" for device in ("COM", "LPT") for number in "0123456789¹²³"}
)
REPLACEMENT = "_"


def extended(text: str, system: str = sys.platform) -> str:
    """``text`` with the ``\\\\?\\`` prefix when it is a long absolute path on Windows.

    Short paths, relative paths, paths that already have a prefix and paths on other systems
    come back unchanged. The prefix turns off Windows' own path clean-up, so the path is
    normalized first (``/`` to ``\\``, ``.`` and ``..`` removed).
    """
    if system != WINDOWS or len(text) < LONG or text.startswith((EXTENDED, DEVICE)):
        return text
    full = ntpath.normpath(text)
    if not ntpath.isabs(full) or len(full) < LONG:
        return text
    if full.startswith("\\\\"):
        return EXTENDED_UNC + full[2:]
    return EXTENDED + full


def long_path(path: Path, system: str = sys.platform) -> Path:
    """``path`` with the ``\\\\?\\`` prefix when it is long, on Windows (see ``extended``)."""
    text = str(path)
    changed = extended(text, system)
    return path if changed == text else Path(changed)


def plain(text: str) -> str:
    """``text`` without the ``\\\\?\\`` prefix, as the user writes it."""
    if text.startswith(EXTENDED_UNC):
        return "\\\\" + text[len(EXTENDED_UNC) :]
    if text.startswith(EXTENDED):
        return text[len(EXTENDED) :]
    return text


def resolved(path: Path, system: str = sys.platform) -> Path:
    """The real path of ``path`` (links followed), without the prefix, also when long."""
    return Path(plain(os.path.realpath(extended(str(path), system))))


def windows_open_error(path: str) -> int:
    """Windows' error number when ``path`` cannot be opened for reading by anyone else's
    rules (every kind of sharing allowed on our side); 0 when it opens, and off Windows.

    Python's ``open`` reports a file another program holds closed to others as a plain
    "Permission denied", without Windows' own number, so this asks Windows directly.
    The handle is closed at once and nothing is read.
    """
    if sys.platform == "win32":  # a literal, so type checkers on other systems skip it
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel32.CreateFileW
        create.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        create.restype = wintypes.HANDLE
        generic_read, share_all, open_existing = 0x80000000, 0x7, 3
        handle = create(extended(path), generic_read, share_all, None, open_existing, 0, None)
        if handle is None or handle == wintypes.HANDLE(-1).value:
            return int(ctypes.get_last_error())
        kernel32.CloseHandle(handle)
    return 0


def in_use(error: OSError, system: str | None = None) -> bool:
    """True when Windows refused a file because another program holds it.

    Windows' number is on the error when the call kept it; when Python's ``open`` turned
    it into a plain "Permission denied", Windows is asked again for the file named on the
    error.
    """
    if getattr(error, "winerror", None) in (SHARING_VIOLATION, LOCK_VIOLATION):
        return True
    if (system or sys.platform) != WINDOWS or not isinstance(error, PermissionError):
        return False
    if getattr(error, "winerror", None) is not None or not error.filename:
        return False
    return windows_open_error(os.fsdecode(error.filename)) in (SHARING_VIOLATION, LOCK_VIOLATION)


def read_problem(error: OSError) -> str:
    """Why a file could not be read, in plain words."""
    if in_use(error):
        return IN_USE
    return error.strerror or str(error)


def windows_name(name: str) -> str:
    """``name`` made valid as one file or folder name on Windows.

    Each refused character (``< > : " / \\ | ? *`` and control characters) becomes ``_``.
    Trailing dots and spaces, which Windows would drop, become ``_`` too. A device name
    (``CON``, ``NUL``, ``COM1``...), with or without an extension, gets ``_`` after its base.
    Valid names come back unchanged.
    """
    fixed = "".join(REPLACEMENT if char in _INVALID else char for char in name)
    kept = fixed.rstrip(" .")
    fixed = kept + REPLACEMENT * (len(fixed) - len(kept))
    base = fixed.split(".", 1)[0]
    if base.rstrip(" ").upper() in _RESERVED:
        fixed = base + REPLACEMENT + fixed[len(base) :]
    return fixed or REPLACEMENT


def local_name(name: str, system: str = sys.platform) -> str:
    """The name a restored file or folder gets on this system: changed only on Windows."""
    return windows_name(name) if system == WINDOWS else name
