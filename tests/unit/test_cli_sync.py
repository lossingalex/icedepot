# SPDX-License-Identifier: Apache-2.0
"""Two computers, one bucket: `icedepot sync` and the sync before an archive (specs/catalog-sync).

Each computer is its own app data folder (ICEDEPOT_DATA_DIR) and device name. moto and
temporary folders only.
"""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import boto3
import pytest
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import auth, marker, snapshot, status, sync
from tests import fakes
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, emulate_checksums, make_bucket

runner = CliRunner()


def write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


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


def use_computer(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str) -> Path:
    """Switch to the computer ``name``: its own app data folder and device name."""
    folder = tmp_path / f"data-{name}"
    monkeypatch.setenv("ICEDEPOT_DATA_DIR", str(folder))
    monkeypatch.setattr(marker, "device_name", lambda node=None: name)
    return folder


def keys(data: Path) -> list[str]:
    with closing(sqlite3.connect(data / "catalog.sqlite")) as db:
        return sorted(str(row[0]) for row in db.execute("SELECT key FROM objects"))


def photos(tmp_path: Path, name: str = "photos") -> Path:
    """Two files whose content depends on the folder name, with fixed modified times."""
    folder = tmp_path / name
    for file, content in (("a.txt", b"0123456789"), ("b.txt", b"abc")):
        write(folder / file, name.encode() + content)
        os.utime(folder / file, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    return folder


def test_second_computer_sees_the_archive(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_computer(monkeypatch, tmp_path, "desktop")
    folder = photos(tmp_path)
    archived = runner.invoke(cli.app, ["archive", str(folder), "--yes"])
    assert archived.exit_code == 0, archived.output
    # The first archive found nothing to sync, and its own snapshot is recorded.
    assert "nothing to sync" in archived.output
    again = runner.invoke(cli.app, ["sync"])
    assert again.exit_code == 0, again.output
    assert "Catalog up to date with the bucket." in again.output

    laptop = use_computer(monkeypatch, tmp_path, "laptop")
    result = runner.invoke(cli.app, ["sync"])
    assert result.exit_code == 0, result.output
    assert "Downloaded the catalog saved by desktop" in result.output
    assert keys(laptop) == ["data/photos/a.txt", "data/photos/b.txt"]
    # Nothing was written to the bucket by the laptop: still one snapshot.
    assert len(snapshot.list_snapshots(session.client("s3"), BUCKET)) == 1

    # A copy of the folder on the laptop is reported archived.
    copy = photos(tmp_path / "laptop-files")
    report = runner.invoke(cli.app, ["report", str(copy)])
    assert report.exit_code == 0, report.output
    assert "Safe to delete (archived, verified and unchanged): 2 files" in report.output

    # The downloaded catalog can be searched on the laptop.
    found = runner.invoke(cli.app, ["search", "b"])
    assert found.exit_code == 0, found.output
    assert "b.txt" in found.output


def test_archive_on_the_second_computer_syncs_first(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_computer(monkeypatch, tmp_path, "desktop")
    assert runner.invoke(cli.app, ["archive", str(photos(tmp_path)), "--yes"]).exit_code == 0

    use_computer(monkeypatch, tmp_path, "laptop")
    copy = photos(tmp_path / "laptop-files")
    result = runner.invoke(cli.app, ["archive", str(copy), "--yes"])
    assert result.exit_code == 0, result.output
    assert "Downloaded the catalog saved by desktop" in result.output
    assert "Nothing to upload: every file is already archived" in result.output


def test_both_computers_archived_separately(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_computer(monkeypatch, tmp_path, "desktop")
    assert runner.invoke(cli.app, ["archive", str(photos(tmp_path, "x")), "--yes"]).exit_code == 0
    laptop = use_computer(monkeypatch, tmp_path, "laptop")
    assert runner.invoke(cli.app, ["sync"]).exit_code == 0

    # The desktop archives y and saves a snapshot.
    use_computer(monkeypatch, tmp_path, "desktop")
    assert runner.invoke(cli.app, ["archive", str(photos(tmp_path, "y")), "--yes"]).exit_code == 0
    # The laptop archives z, but its snapshot is not saved (a run that stopped early).
    use_computer(monkeypatch, tmp_path, "laptop")
    with monkeypatch.context() as stopped_early:
        stopped_early.setattr(cli, "_save_snapshot", lambda *_: None)
        stopped_early.setattr(cli, "_sync_before_archive", lambda *_: None)
        z = runner.invoke(cli.app, ["archive", str(photos(tmp_path, "z")), "--yes"])
    assert z.exit_code == 0, z.output

    result = runner.invoke(cli.app, ["sync"])
    assert result.exit_code == 0, result.output
    assert "both had changes: merged them" in result.output
    assert "The previous local catalog is kept as" in result.output
    expected = [f"data/{name}/{file}" for name in "xyz" for file in ("a.txt", "b.txt")]
    assert keys(laptop) == expected
    assert list(laptop.glob("catalog-before-sync-*.sqlite"))

    # The desktop then downloads the merged catalog.
    desktop = use_computer(monkeypatch, tmp_path, "desktop")
    down = runner.invoke(cli.app, ["sync"])
    assert down.exit_code == 0, down.output
    assert "Downloaded the catalog saved by laptop" in down.output
    assert keys(desktop) == expected


def test_sync_left_for_later_while_locked(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_computer(monkeypatch, tmp_path, "desktop")
    assert runner.invoke(cli.app, ["archive", str(photos(tmp_path)), "--yes"]).exit_code == 0
    # A change after the snapshot, then another computer takes the lock.
    monkeypatch.setattr(cli, "_sync_before_archive", lambda *_: None)
    monkeypatch.setattr(cli, "_save_snapshot", lambda *_: None)
    write(tmp_path / "photos" / "c.txt", b"new")
    assert runner.invoke(cli.app, ["archive", str(tmp_path / "photos"), "--yes"]).exit_code == 0
    marker.acquire(session.client("s3"), BUCKET, device="laptop")
    result = runner.invoke(cli.app, ["sync"])
    assert result.exit_code == 1
    assert "the archive is in use by laptop" in result.output
    assert "The archive lock is held by laptop" in result.output
    assert not re.search(r"\dT\d\d:\d\d:\d\dZ", result.output)  # local, not UTC


def test_sync_needs_sign_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    connection = auth.Connection(auth.SignIn.NOT_SIGNED_IN, REGION)
    monkeypatch.setattr(status, "overview", lambda: status.Overview(connection))
    result = runner.invoke(cli.app, ["sync"])
    assert result.exit_code == 1
    assert "Nothing was changed." in result.output
    assert not sync.state_path().exists()


def test_sync_error_is_shown(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object, **__: object) -> sync.SyncResult:
        raise sync.SyncError("S3 refused to read icedepot.json (AccessDenied)")

    monkeypatch.setattr(sync, "sync", refuse)
    result = runner.invoke(cli.app, ["sync"])
    assert result.exit_code == 1
    assert "Error: S3 refused to read icedepot.json (AccessDenied)." in result.output
    folder = photos(tmp_path)
    archived = runner.invoke(cli.app, ["archive", str(folder), "--yes"])
    assert archived.exit_code == 0, archived.output
    assert "Warning: the catalog was not synced with the bucket" in archived.output


# The report and the delete plan sync first (M5/M6 audit, M3)


def test_report_after_a_delete_on_another_computer(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_computer(monkeypatch, tmp_path, "desktop")
    folder = photos(tmp_path)
    assert runner.invoke(cli.app, ["archive", str(folder), "--yes"]).exit_code == 0
    use_computer(monkeypatch, tmp_path, "laptop")
    assert runner.invoke(cli.app, ["sync"]).exit_code == 0
    copy = photos(tmp_path / "laptop-files")
    before = runner.invoke(cli.app, ["report", str(copy)])
    assert "Safe to delete (archived, verified and unchanged): 2 files" in before.output

    # The desktop deletes a.txt from the archive (moto does not check IAM: the same client
    # stands for IceDepotAdmin).
    use_computer(monkeypatch, tmp_path, "desktop")
    monkeypatch.setattr(auth, "admin_client", lambda _connection: session.client("s3"))
    deleted = runner.invoke(cli.app, ["delete", "data/photos/a.txt"], input="delete\n")
    assert deleted.exit_code == 0, deleted.output

    # The laptop's report syncs first: a.txt is not safe any more.
    use_computer(monkeypatch, tmp_path, "laptop")
    offline = runner.invoke(cli.app, ["report", str(copy), "--offline"])
    assert "Safe to delete (archived, verified and unchanged): 2 files" in offline.output
    assert "With --offline, the catalog was not synced." in offline.output
    assert "last matched the bucket" in offline.output
    after = runner.invoke(cli.app, ["report", str(copy)])
    assert after.exit_code == 0, after.output
    assert "Downloaded the catalog saved by desktop" in after.output
    assert "Safe to delete (archived, verified and unchanged): 1 file" in after.output


def test_report_without_sign_in_says_how_old_the_catalog_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(status, "overview", fakes.overview())
    folder = photos(tmp_path)
    result = runner.invoke(cli.app, ["report", str(folder)])
    assert result.exit_code == 0, result.output
    assert "The catalog was not synced with the bucket. Not signed in to AWS." in result.output
    assert "No bucket is known on this computer yet" in result.output


def test_report_goes_on_when_the_sync_fails(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = photos(tmp_path)
    assert runner.invoke(cli.app, ["archive", str(folder), "--yes"]).exit_code == 0

    def refuse(*_: object, **__: object) -> sync.SyncResult:
        raise sync.SyncError("S3 refused to read icedepot.json (AccessDenied\x1b[2J)")

    monkeypatch.setattr(sync, "sync", refuse)
    result = runner.invoke(cli.app, ["report", str(folder)])
    assert result.exit_code == 0, result.output
    assert "The catalog was not synced: S3 refused to read icedepot.json" in result.output
    assert f"last matched the bucket {BUCKET} at " in result.output
    assert "Safe to delete" in result.output
    monkeypatch.setattr(auth, "admin_client", lambda _connection: session.client("s3"))
    deleted = runner.invoke(cli.app, ["delete", "data/photos/a.txt"], input="no\n")
    assert "Warning: the catalog was not synced with the bucket: S3 refused" in deleted.output
    assert "photos/a.txt (data/photos/a.txt)" in deleted.output  # the plan is still shown
    archived = runner.invoke(cli.app, ["archive", str(folder), "--yes"])
    synced = runner.invoke(cli.app, ["sync"])
    # Text from the bucket never reaches the terminal as control characters.
    for shown in (result, deleted, archived, synced):
        assert "AccessDenied\\x1b[2J" in shown.output
        assert "\x1b[2J" not in shown.output


def test_delete_plan_shows_paths_recorded_on_another_computer(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_computer(monkeypatch, tmp_path, "desktop")
    folder = photos(tmp_path)
    assert runner.invoke(cli.app, ["archive", str(folder), "--yes"]).exit_code == 0
    use_computer(monkeypatch, tmp_path, "laptop")
    copy = photos(tmp_path / "x", name="photos")  # same content, recorded as other paths
    (copy.parent / "again").mkdir()
    copy.rename(copy.parent / "again" / "photos")
    archived = runner.invoke(
        cli.app, ["archive", str(copy.parent / "again" / "photos"), "--collection", "copy", "--yes"]
    )
    assert archived.exit_code == 0, archived.output
    use_computer(monkeypatch, tmp_path, "desktop")
    monkeypatch.setattr(auth, "admin_client", lambda _connection: session.client("s3"))
    plan = runner.invoke(cli.app, ["delete", "data/photos/a.txt"], input="no\n")
    assert "also recorded at copy/a.txt" in plan.output
