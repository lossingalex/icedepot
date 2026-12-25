# SPDX-License-Identifier: Apache-2.0
"""A folder path of the archive, from the terminal to the bucket and back (specs/archive-folders).
Temporary folders and moto only."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import boto3
import pytest
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import browse, catalog, places, rebuild, restore
from tests.s3_checksums import BUCKET
from tests.unit.test_cli_archive_upload import archive, ready, session, write

__all__ = ["session"]  # the fixture, imported for the tests below


def run(*args: str) -> Any:
    return CliRunner().invoke(cli.app, list(args))


def keys(session: boto3.Session) -> list[str]:
    found = session.client("s3").list_objects_v2(Bucket=BUCKET, Prefix="data/")
    return [item["Key"] for item in found.get("Contents", [])]


def shown(cat: catalog.Catalog) -> list[str]:
    rows = cat.query("SELECT place_collection, place_path FROM objects ORDER BY key", ())
    return [places.join(str(first), str(path)) for first, path in rows]


@pytest.fixture
def folder(tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch) -> Path:
    ready(monkeypatch, session)
    write(tmp_path / "2016" / "a.jpg", b"one")
    write(tmp_path / "2016" / "beach" / "b.jpg", b"two")
    return tmp_path / "2016"


NESTED = ["photo/mobile/2016/a.jpg", "photo/mobile/2016/beach/b.jpg"]


def test_from_the_folder_to_the_bucket_and_back(folder: Path, session: boto3.Session) -> None:
    done = archive(folder, "--yes", "--folder", "photo/mobile/")
    assert done.exit_code == 0, done.output
    assert "The whole folder" in done.output
    assert keys(session) == [f"data/{path}" for path in NESTED]
    with catalog.open_read_only() as cat:
        assert shown(cat) == NESTED
        inside = browse.folder(cat, BUCKET, "photo", "mobile/2016")
        assert [one.path for one in inside.folders] == ["mobile/2016/beach"]
        assert len(restore.folder_ids(cat, BUCKET, "photo", "mobile")) == 2

    # From the bucket alone, the same places.
    for listed in (True, False):
        s3 = session.client("s3")
        if not listed:  # not even the manifests: only the keys tell
            for item in s3.list_objects_v2(Bucket=BUCKET, Prefix="_manifests/")["Contents"]:
                s3.delete_object(Bucket=BUCKET, Key=item["Key"])
        with rebuild.rebuild(s3, BUCKET, use_snapshots=False).catalog as cat:
            assert shown(cat) == NESTED

    # Again, without a folder: it goes where it went, and only the new file is uploaded.
    write(folder / "c.jpg", b"three")
    again = archive(folder, "--yes")
    assert "This folder went to photo/mobile/2016 in the archive before" in again.output
    assert "To upload: 1 file" in again.output
    assert "data/photo/mobile/2016/c.jpg" in keys(session)
    assert "The whole folder" in run("report", str(folder), "--offline").output
    assert "a.jpg: not archived" in run("report", str(folder), "--offline", "--folder", "x").output


def test_the_name_is_not_kept(folder: Path, session: boto3.Session) -> None:
    assert archive(folder, "--yes", "--folder", "photo", "--no-keep-name").exit_code == 0
    assert keys(session) == ["data/photo/a.jpg", "data/photo/beach/b.jpg"]
    assert "The whole folder" in run("report", str(folder), "--offline").output
    # The older option means what it meant.
    other = archive(folder, "--dry-run", "--collection", "Trips")
    assert "Archive plan for the folder Trips of the archive" in other.output


def test_moved_deleted_and_archived_again(folder: Path, session: boto3.Session) -> None:
    assert archive(folder, "--yes", "--folder", "photo").exit_code == 0
    moved = run("move", "photo/2016/beach", "--to", "/", "--yes")
    assert moved.exit_code == 0, moved.output
    assert run("folders", "photo/2016").exit_code == 0
    assert "beach/b.jpg" in run("folders", "beach").output
    # Its files are known by the path they came from, so nothing is uploaded or shown twice.
    again = archive(folder, "--yes")
    assert "To upload: 0 files" in again.output
    assert "The whole folder" in run("report", str(folder), "--offline").output
    assert "beach/b.jpg" in run("search", "jpg", "--folder", "beach").output


def test_what_cannot_be_asked(folder: Path) -> None:
    for args, message in (
        (["--no-keep-name"], "Type a folder, or keep the name"),
        (["--folder", "photo/.."], "cannot be the name of a folder"),
        (["--folder", "photo", "--collection", "Trips"], "older name of --folder"),
    ):
        for command in ("archive", "report"):
            done = run(command, str(folder), *args)
            assert done.exit_code == 1
            assert message in done.output


def test_restore_add_by_folder(folder: Path) -> None:
    assert archive(folder, "--yes", "--folder", "photo").exit_code == 0
    assert "2 files" in run("restore", "add", "--folder", "photo/2016").output
    assert run("restore", "clear", "--yes").exit_code in (0, 2)
    found = run("restore", "add", "--search", "jpg", "--folder", "photo/2016/beach")
    assert found.exit_code == 0, found.output
