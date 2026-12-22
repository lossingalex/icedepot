# SPDX-License-Identifier: Apache-2.0
"""Programs started without a console window (specs/background-service)."""

from __future__ import annotations

import subprocess
import sys
from typing import Any

import pytest

from icedepot.core import media, processes, service
from icedepot.web import archive


def test_the_flag_exists_on_windows_only() -> None:
    expected = 0x08000000 if sys.platform == "win32" else 0
    assert expected == processes.NO_WINDOW


def test_every_console_program_gets_the_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []

    def run(command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        seen.append(options.get("creationflags"))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    media._run(["ffmpeg"], 1)
    service._run_text(["schtasks"])
    archive._run_powershell("exit")
    assert seen == [processes.NO_WINDOW] * 3
