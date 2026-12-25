# SPDX-License-Identifier: Apache-2.0
"""`icedepot scan`: specs/command-line. Temporary folders only, no AWS call."""

import builtins
import pathlib
from pathlib import Path

import pytest
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import scanner

runner = CliRunner()


def write(path: Path, content: bytes = b"x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def test_help_lists_scan() -> None:
    result = runner.invoke(cli.app, ["--help"])
    assert "scan" in result.output


def test_list_only_reads_no_content(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(tmp_path / "a.jpg", b"12345")
    write(tmp_path / "trip" / "b.jpg", b"123")
    write(tmp_path / ".DS_Store")
    write(tmp_path / "Budget.gsheet")
    write(tmp_path / "notes.bak")

    def no_open(*args: object, **kwargs: object) -> None:
        raise AssertionError("a file was opened")

    monkeypatch.setattr(builtins, "open", no_open)
    monkeypatch.setattr(pathlib.Path, "open", no_open)
    result = runner.invoke(cli.app, ["scan", str(tmp_path), "--ignore", "*.bak"])

    assert result.exit_code == 0, result.output
    assert "2 files to archive, 8 bytes" in result.output
    assert "Ignored (1):" in result.output
    assert "Left out by your rules, 1 byte (1):" in result.output
    assert "notes.bak: its name matches *.bak" in result.output
    assert "Budget.gsheet: Google pointer file" in result.output
    assert "hashed" not in result.output


def test_hash_and_duplicates(tmp_path: Path) -> None:
    write(tmp_path / "a.jpg", b"same")
    write(tmp_path / "copy" / "a.jpg", b"same")
    result = runner.invoke(cli.app, ["scan", str(tmp_path), "--hash"])
    assert result.exit_code == 0, result.output
    assert "2 files hashed" in result.output
    assert "Duplicates inside this folder (1 group of" in result.output
    assert "    copy/a.jpg" in result.output


def test_missing_folder(tmp_path: Path) -> None:
    result = runner.invoke(cli.app, ["scan", str(tmp_path / "nope")])
    assert result.exit_code == 1
    assert "nope" in result.output


def cloud_only_scan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(tmp_path / "movie.mov", b"x" * 2500)
    monkeypatch.setattr(scanner, "is_cloud_only", lambda st: True)


def test_cloud_only_listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cloud_only_scan(tmp_path, monkeypatch)
    result = runner.invoke(cli.app, ["scan", str(tmp_path)])
    assert result.exit_code == 0
    assert (
        "Cloud-only, not on this computer yet: 1 file. Reading them downloads 2.5 KB."
        in result.output
    )
    assert "movie.mov (2.5 KB)" in result.output


def test_not_enough_space(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cloud_only_scan(tmp_path, monkeypatch)
    code = cli.run_scan(tmp_path, True, [], disk_usage=lambda _: 20 * 10**9)
    assert code == 0
    code = cli.run_scan(tmp_path, True, [], disk_usage=lambda _: 10**8)
    assert code == 1


def test_not_enough_space_message(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cloud_only_scan(tmp_path, monkeypatch)
    monkeypatch.setattr(scanner, "free_bytes", lambda _: 5 * 10**8)
    result = runner.invoke(cli.app, ["scan", str(tmp_path), "--hash"])
    assert result.exit_code == 1
    assert "need 1.0 GB free" in result.output
    assert "has 500.0 MB free. Nothing was read." in result.output


def test_changed_and_unreadable_are_printed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(tmp_path / "a.jpg")
    write(tmp_path / "b.jpg")
    hashes = scanner.HashResult(
        changed=[scanner.scan(tmp_path).files[0]],
        unreadable=[scanner.Problem("b.jpg", "Permission denied")],
    )
    monkeypatch.setattr(scanner, "hash_files", lambda *a, **k: hashes)
    result = runner.invoke(cli.app, ["scan", str(tmp_path), "--hash"])
    assert "Changed while reading, not hashed: scan again later (1):" in result.output
    assert "b.jpg: Permission denied" in result.output


@pytest.mark.parametrize(
    ("size", "text"),
    [
        (0, "0 bytes"),
        (999, "999 bytes"),
        (1500, "1.5 KB"),
        (2 * 10**9, "2.0 GB"),
        (3 * 10**12, "3.0 TB"),
    ],
)
def test_format_size(size: int, text: str) -> None:
    assert cli.format_size(size) == text


def test_plural() -> None:
    assert cli.plural(1, "file") == "1 file"
    assert cli.plural(0, "file") == "0 files"


def test_duplicate_size_comes_from_hashing(tmp_path: Path) -> None:
    write(tmp_path / "a.jpg", b"x" * 1500)
    write(tmp_path / "b.jpg", b"x" * 1500)
    result = runner.invoke(cli.app, ["scan", str(tmp_path), "--hash"])
    assert "  1.5 KB:" in result.output
