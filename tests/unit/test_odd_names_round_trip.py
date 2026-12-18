# SPDX-License-Identifier: Apache-2.0
"""Odd file names from archive to restore, on every system CI runs: docs/SPEC.md test plan.

NFD accents, emoji, a very long path and, outside Windows, characters Windows does not
allow. moto and temporary folders only.
"""

from __future__ import annotations

import sys
import unicodedata
from collections.abc import Iterator
from pathlib import Path

import boto3
import pytest
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import auth, catalog, local_paths, scanner, status
from tests import fakes
from tests.s3_checksums import ACCOUNT, REGION, emulate_checksums, make_bucket

runner = CliRunner()
LONG_FOLDER = "/".join(["a folder with a rather long name"] * 6)
FILES = {
    unicodedata.normalize("NFD", "Café crème.jpg"): b"accents written the macOS way",
    "🌅 sunrise 🏖️.jpg": b"emoji in the name",
    "数码照片/写真.jpg": b"not latin",
    f"{LONG_FOLDER}/deep.jpg": b"far down a long path",
}
NOT_ON_WINDOWS = {'what? "yes" *maybe*: a|b <c>.jpg': b"names only other systems allow"}


def write(path: Path, content: bytes) -> None:
    local_paths.long_path(path.parent).mkdir(parents=True, exist_ok=True)
    local_paths.long_path(path).write_bytes(content)


def read(path: Path) -> bytes:
    return local_paths.long_path(path).read_bytes()


@pytest.fixture
def session(monkeypatch: pytest.MonkeyPatch) -> Iterator[boto3.Session]:
    with mock_aws():
        boto_session = boto3.Session(region_name=REGION)
        make_bucket(boto_session.client("s3"))
        emulate_checksums(boto_session)
        identity = auth.Identity(
            ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot"
        )
        connection = auth.Connection(auth.SignIn.READY, REGION, identity, session=boto_session)
        overview = status.Overview(connection, fakes.all_ok())
        monkeypatch.setattr(status, "overview", lambda: overview)
        yield boto_session


def files_here() -> dict[str, bytes]:
    return FILES if sys.platform == "win32" else {**FILES, **NOT_ON_WINDOWS}


def test_odd_names_come_back_as_they_were(session: boto3.Session, tmp_path: Path) -> None:
    folder = tmp_path / "odd names"
    for rel, body in files_here().items():
        write(folder / rel, body)
    assert len(str(folder / LONG_FOLDER / "deep.jpg")) > 200

    result = runner.invoke(cli.app, ["archive", str(folder), "--yes"])
    assert result.exit_code == 0, result.output
    assert f"Archived and verified: {len(files_here())} files" in result.output

    with catalog.open_read_only() as cat:
        keys = {item.key for item in cat.all_objects()}
    expected = {f"data/odd names/{unicodedata.normalize('NFC', rel)}" for rel in files_here()}
    assert keys == expected

    for args in (["add", "--folder", "odd names"], ["request", "--yes"]):
        result = runner.invoke(cli.app, ["restore", *args])
        assert result.exit_code == 0, result.output
    back = tmp_path / "back"
    result = runner.invoke(cli.app, ["restore", "download", "--to", str(back)])
    assert result.exit_code == 0, result.output
    assert f"{len(files_here())} files downloaded and verified" in result.output
    for rel, body in files_here().items():
        assert read(back / "odd names" / unicodedata.normalize("NFC", rel)) == body


@pytest.mark.skipif(sys.platform != "win32", reason="real file sharing: Windows only")
def test_file_held_open_by_another_program_is_reported_on_windows(tmp_path: Path) -> None:
    import ctypes
    from ctypes import wintypes

    write(tmp_path / "open.pst", b"a mailbox another program keeps open")
    write(tmp_path / "free.jpg", b"abc")
    create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
    create.restype = wintypes.HANDLE
    close = ctypes.WinDLL("kernel32").CloseHandle
    generic_read, no_sharing, open_existing = 0x80000000, 0, 3
    handle = create(
        str(tmp_path / "open.pst"), generic_read, no_sharing, None, open_existing, 0, None
    )
    assert handle not in (None, wintypes.HANDLE(-1).value)
    try:
        waits: list[float] = []
        hashes = scanner.hash_files(scanner.scan(tmp_path), wait=waits.append)
    finally:
        close(handle)
    assert [(p.rel_path, p.reason) for p in hashes.unreadable] == [("open.pst", local_paths.IN_USE)]
    assert len(waits) == scanner.READ_TRIES - 1
    assert [h.file.rel_path for h in hashes.hashed] == ["free.jpg"]
