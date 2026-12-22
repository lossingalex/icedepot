# SPDX-License-Identifier: Apache-2.0
"""Showing a folder in the system's file manager: specs/archive-page. No program is started."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from icedepot.core import reveal


def test_finder_selects_the_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[list[str], dict[str, Any]]] = []
    code = 0

    def run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, code)

    monkeypatch.setattr(reveal.subprocess, "run", run)
    assert reveal.show(tmp_path, "darwin")
    command, kwargs = calls[0]
    assert command == ["/usr/bin/open", "-R", str(tmp_path)]
    assert "shell" not in kwargs
    code = 1
    assert not reveal.show(tmp_path, "darwin")


def test_file_explorer_opens_the_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(reveal, "_start_file", opened.append)
    assert reveal.show(tmp_path, "win32")
    assert opened == [str(tmp_path)]


def test_a_failure_is_false(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object, **__: object) -> None:
        raise OSError("no such program")

    monkeypatch.setattr(reveal.subprocess, "run", broken)
    monkeypatch.setattr(reveal, "_start_file", broken)
    assert not reveal.show(tmp_path, "darwin")
    assert not reveal.show(tmp_path, "win32")


def test_only_an_existing_folder_is_opened(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reveal, "_start_file", lambda path: pytest.fail("opened"))
    program = tmp_path / "setup.exe"
    program.write_bytes(b"x")
    assert not reveal.show(program, "win32")
    assert not reveal.show(tmp_path / "gone", "win32")
    assert not reveal.show(tmp_path, "linux")
    assert not reveal.available("linux")
