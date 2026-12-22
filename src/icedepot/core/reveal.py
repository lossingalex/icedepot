# SPDX-License-Identifier: Apache-2.0
"""Open a folder in the system's file manager, for the person to delete files there themselves.

IceDepot only asks the system to show the folder: it changes nothing in it.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

MACOS = "darwin"
WINDOWS = "win32"
OPEN = "/usr/bin/open"

Run = Callable[[Path, str], bool]


def available(system: str) -> bool:
    return system in (MACOS, WINDOWS)


def show(folder: Path, system: str) -> bool:
    """Show ``folder`` in the Finder or in File Explorer. False when it is no longer a folder,
    the system has no known file manager, or the program cannot be started."""
    if not available(system) or not folder.is_dir():
        return False
    try:
        if system == MACOS:
            # -R selects the folder in the window of its parent. The path is one argument: no
            # shell reads it, and it starts with "/", so it is never taken for an option.
            done = subprocess.run(  # noqa: S603 - fixed program, the path is a plain argument
                [OPEN, "-R", os.path.abspath(folder)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
                check=False,
            )
            return done.returncode == 0
        _start_file(os.path.abspath(folder))
    except (OSError, subprocess.TimeoutExpired):
        return False
    return True


def _start_file(path: str) -> None:
    """Open a folder as a double click on it does (Windows only)."""
    os.startfile(path)  # type: ignore[attr-defined, unused-ignore]  # noqa: S606 - a folder
