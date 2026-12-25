# SPDX-License-Identifier: Apache-2.0
"""`icedepot report FOLDER`: specs/command-line and specs/safe-to-delete. Temporary folders only."""

from __future__ import annotations

import builtins
import os
import pathlib
import re
import socket
from pathlib import Path
from typing import Any

import boto3
import pytest
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import catalog, status, sync
from tests import fakes
from tests.unit.test_cli_archive_upload import archive, ready, session, write

__all__ = ["session"]  # the fixture, imported for the tests below

runner = CliRunner()


@pytest.fixture(autouse=True)
def not_signed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """`icedepot report` signs in to sync first: by default these tests are signed out, so
    no test reaches AWS. A test that calls ready() is signed in to moto instead."""
    monkeypatch.setattr(status, "overview", fakes.overview())


def run_report(folder: Path, *args: str) -> Any:
    return runner.invoke(cli.app, ["report", str(folder), *args])


def offline_and_no_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail on any file content read or network connection."""

    def fail(*_: object, **__: object) -> None:
        pytest.fail("a file was opened or the network was used")

    real_open = builtins.open

    def open_catalog_only(file: Any, *args: Any, **kwargs: Any) -> Any:
        if not str(file).endswith("catalog.sqlite"):
            fail()
        return real_open(file, *args, **kwargs)  # pragma: no cover - sqlite opens it itself

    real_path_open = pathlib.Path.open

    def open_sync_record_only(path: pathlib.Path, *args: Any, **kwargs: Any) -> Any:
        if path.name != sync.STATE_FILE:  # when the catalog last matched the bucket
            fail()
        return real_path_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", open_catalog_only)
    monkeypatch.setattr(pathlib.Path, "open", open_sync_record_only)
    monkeypatch.setattr(socket.socket, "connect", fail)
    monkeypatch.setattr(boto3, "client", fail)
    monkeypatch.setattr(boto3, "Session", fail)


def test_report_after_an_archive(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    write(folder / "trip" / "b.jpg", b"two")
    assert archive(folder, "--yes").exit_code == 0
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.rglob("*") if p.is_file()}
    catalog_file = catalog.catalog_path()
    catalog_before = catalog_file.read_bytes()
    with pytest.MonkeyPatch.context() as offline:
        offline_and_no_reads(offline)
        result = run_report(folder, "--offline")
    assert result.exit_code == 0, result.output
    assert "With --offline, the catalog was not synced." in result.output
    assert f"Checked 2 files in {folder} against the catalog." in result.output
    assert f"The whole folder {folder} is safe to delete." in result.output
    assert result.output.rstrip().endswith("IceDepot only read them.")
    after = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.rglob("*") if p.is_file()}
    assert after == before
    assert catalog_file.read_bytes() == catalog_before


def test_report_after_an_edit(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    write(folder / "trip" / "b.jpg", b"two")
    assert archive(folder, "--yes").exit_code == 0
    path = folder / "trip" / "b.jpg"
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
    write(folder / "new.jpg", b"new")
    result = run_report(folder)
    assert result.exit_code == 0, result.output
    assert "Safe to delete (archived, verified and unchanged): 1 file, 3 bytes." in result.output
    assert "Files safe to delete, outside those folders (1):\n  a.jpg" in result.output
    assert "new.jpg: not archived" in result.output
    assert "trip/b.jpg: changed since it was archived" in result.output
    assert "The whole folder" not in result.output


def test_report_with_a_note(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    assert archive(folder, "--yes").exit_code == 0
    note = tmp_path / "where.txt"
    result = run_report(folder, "--note", str(note))
    assert result.exit_code == 0, result.output
    assert "a.jpg -> data/2019/a.jpg" in note.read_text(encoding="utf-8")
    assert "last matched the bucket" not in note.read_text(encoding="utf-8")
    old = tmp_path / "old.txt"
    assert run_report(folder, "--offline", "--note", str(old)).exit_code == 0
    assert "This computer's catalog last matched the bucket" in old.read_text(encoding="utf-8")
    taken = run_report(folder, "--note", str(note))
    assert taken.exit_code == 1
    assert "already exists" in taken.output
    inside = run_report(folder, "--note", str(folder / "where.txt"))
    assert inside.exit_code == 1
    assert "inside" in inside.output
    assert not (folder / "where.txt").exists()


def test_report_without_a_catalog(tmp_path: Path) -> None:
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    result = run_report(folder)
    assert result.exit_code == 0, result.output
    assert "Safe to delete (archived, verified and unchanged): 0 files, 0 bytes." in result.output
    assert "a.jpg: not archived" in result.output
    assert not catalog.catalog_path().exists()


def test_report_collection_option(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    assert archive(folder, "--yes", "--collection", "trips").exit_code == 0
    result = run_report(folder, "--collection", "trips")
    assert "The whole folder" in result.output
    # Without a folder, the one it went to last is used, and said.
    result = run_report(folder)
    assert "This folder went to trips in the archive before" in result.output
    assert "The whole folder" in result.output
    assert "a.jpg: not archived" in run_report(folder, "--folder", "2019").output


def test_report_errors(tmp_path: Path) -> None:
    missing = run_report(tmp_path / "missing")
    assert missing.exit_code == 1
    assert "missing" in missing.output
    write(tmp_path / "2019" / "a.jpg")
    bad = run_report(tmp_path / "2019", "--collection", "a/..")
    assert bad.exit_code == 1
    assert "cannot be the name" in bad.output


def test_report_has_its_options() -> None:
    result = runner.invoke(cli.app, ["report", "--help"], env={"NO_COLOR": "1"})
    assert result.exit_code == 0
    text = re.sub(r"\x1b\[[0-9;]*m", "", result.output)
    assert "safe to delete" in text
