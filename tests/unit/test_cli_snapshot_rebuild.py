# SPDX-License-Identifier: Apache-2.0
"""`icedepot snapshot`, `icedepot rebuild-catalog` and the snapshot after an archive:
specs/command-line. moto and temporary folders only."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import auth, catalog, marker, snapshot, status, sync
from tests import fakes
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, emulate_checksums, make_bucket

runner = CliRunner()


def write(path: Path, content: bytes = b"x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


@pytest.fixture
def session() -> Iterator[boto3.Session]:
    with mock_aws():
        boto_session = boto3.Session(region_name=REGION)
        make_bucket(boto_session.client("s3"))
        emulate_checksums(boto_session)
        yield boto_session


def ready(monkeypatch: pytest.MonkeyPatch, session: boto3.Session) -> None:
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot")
    connection = auth.Connection(auth.SignIn.READY, REGION, identity, session=session)
    overview = status.Overview(connection, fakes.all_ok())
    monkeypatch.setattr(status, "overview", lambda: overview)


def snapshots(session: boto3.Session) -> list[str]:
    return [snap.key for snap in snapshot.list_snapshots(session.client("s3"), BUCKET)]


def refuse(session: boto3.Session, operation: str) -> None:
    def fail(**_: Any) -> None:
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, operation)

    session.events.register(f"before-call.s3.{operation}", fail)


def archived_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "photos"
    write(folder / "a.txt", b"0123456789")
    write(folder / "copy" / "a.txt", b"0123456789")
    write(folder / "b.txt", b"abc")
    return folder


def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "icedepot-data"  # set by conftest


def keys_in_catalog(path: Path) -> list[str]:
    with closing(sqlite3.connect(path)) as db:
        return sorted(str(row[0]) for row in db.execute("SELECT key FROM objects"))


def test_archive_saves_a_snapshot(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = archived_folder(tmp_path)
    result = runner.invoke(cli.app, ["archive", str(folder), "--yes"])
    assert result.exit_code == 0, result.output
    saved = snapshots(session)
    assert len(saved) == 1
    assert f"Catalog snapshot saved: {saved[0]}." in result.output
    assert result.output.count("Thumbnails made:") == 1
    # Run again: nothing to upload, the report records confirmed times, so the catalog changed.
    again = runner.invoke(cli.app, ["archive", str(folder), "--yes"])
    assert again.exit_code == 0, again.output
    assert "Catalog snapshot" in again.output


def test_dry_run_and_no_save_no_snapshot(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = archived_folder(tmp_path)
    dry = runner.invoke(cli.app, ["archive", str(folder), "--dry-run"])
    assert dry.exit_code == 0, dry.output
    declined = runner.invoke(cli.app, ["archive", str(folder)], input="n\n")
    assert declined.exit_code == 1
    assert snapshots(session) == []
    assert "Catalog snapshot" not in dry.output + declined.output


def test_snapshot_refused_after_archive_keeps_status_0(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = archived_folder(tmp_path)

    def refuse_snapshot(params: dict[str, Any], **_: Any) -> None:
        if str(params.get("Key", "")).startswith("_catalog/"):
            raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "PutObject")

    session.events.register("provide-client-params.s3.PutObject", refuse_snapshot)
    result = runner.invoke(cli.app, ["archive", str(folder), "--yes"])
    assert result.exit_code == 0, result.output
    assert "Catalog snapshot not saved: S3 refused to store the catalog snapshot" in result.output
    assert "Run `icedepot snapshot` to save one." in result.output


def test_snapshot_command(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    with catalog.open_catalog() as cat:
        cat.add_object(
            key="data/p/a.txt",
            collection="p",
            rel_path="a.txt",
            size=1,
            sha256="a" * 64,
            mtime_ns=1,
            status=catalog.STATUS_VERIFIED,
            bucket=BUCKET,
        )
    first = runner.invoke(cli.app, ["snapshot"])
    assert first.exit_code == 0, first.output
    assert "Catalog snapshot saved: _catalog/catalog-" in first.output
    second = runner.invoke(cli.app, ["snapshot"])
    assert second.exit_code == 0, second.output
    assert "is up to date" in second.output
    assert len(snapshots(session)) == 1


def test_snapshot_command_refused(session: boto3.Session, monkeypatch: pytest.MonkeyPatch) -> None:
    ready(monkeypatch, session)

    def fail(params: dict[str, Any], **_: Any) -> None:
        if str(params.get("Key", "")).startswith("_catalog/"):
            raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "PutObject")

    session.events.register("before-parameter-build.s3.PutObject", fail)
    result = runner.invoke(cli.app, ["snapshot"])
    assert result.exit_code == 1, result.output
    assert "Error: the catalog snapshot was not saved" in result.output
    assert marker.load(session.client("s3"), BUCKET).marker.lock is None


def test_commands_need_a_sign_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "overview", fakes.overview(auth.SignIn.NOT_SIGNED_IN))
    for command in (["snapshot"], ["rebuild-catalog", "--yes"]):
        result = runner.invoke(cli.app, command)
        assert result.exit_code == 1
        assert "Not signed in to AWS." in result.output
        assert "Nothing was changed." in result.output


def test_rebuild_with_no_local_catalog(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = archived_folder(tmp_path)
    assert runner.invoke(cli.app, ["archive", str(folder), "--yes"]).exit_code == 0
    path = data_dir(tmp_path) / "catalog.sqlite"
    expected = keys_in_catalog(path)
    path.unlink()  # the computer was lost
    result = runner.invoke(cli.app, ["rebuild-catalog"])
    assert result.exit_code == 0, result.output
    assert "Started from the catalog snapshot _catalog/catalog-" in result.output
    assert "Objects in the rebuilt catalog: 2." in result.output
    assert "Replace the local catalog" not in result.output
    assert keys_in_catalog(path) == expected
    # The archive also wrote its sync record (catalog-sync.json); no copy of the catalog is kept.
    assert sorted(p.name for p in data_dir(tmp_path).iterdir()) == [
        "catalog-sync.json",
        "catalog.sqlite",
    ]
    report = runner.invoke(cli.app, ["report", str(folder)])
    assert "Safe to delete (archived, verified and unchanged): 3 files" in report.output


def test_rebuild_keeps_the_old_catalog(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = archived_folder(tmp_path)
    assert runner.invoke(cli.app, ["archive", str(folder), "--yes"]).exit_code == 0
    path = data_dir(tmp_path) / "catalog.sqlite"
    with catalog.open_catalog() as cat:
        cat.add_object(
            key="data/photos/local-only.txt",
            collection="photos",
            rel_path="local-only.txt",
            size=1,
            sha256="d" * 64,
            mtime_ns=1,
            status=catalog.STATUS_UPLOADING,
            bucket=BUCKET,
        )
        cat.add_object(
            key="data/photos/other-bucket.txt",
            collection="photos",
            rel_path="other-bucket.txt",
            size=1,
            sha256="e" * 64,
            mtime_ns=1,
            status=catalog.STATUS_VERIFIED,
            bucket="another-bucket",
        )
    old = keys_in_catalog(path)
    result = runner.invoke(cli.app, ["rebuild-catalog", "--from-manifests"], input="y\n")
    assert result.exit_code == 0, result.output
    assert "Started from an empty catalog" in result.output
    assert (
        f"Replace the local catalog's records of {BUCKET} (3 objects) with the rebuilt ones "
        "(2 objects)? Records of other buckets are kept." in result.output
    )
    assert "data/photos/other-bucket.txt" in keys_in_catalog(path)  # other bucket kept
    copies = sorted(data_dir(tmp_path).glob("catalog-before-rebuild-*.sqlite"))
    assert len(copies) == 1
    assert f"The previous catalog is kept as {copies[0]}." in result.output
    assert keys_in_catalog(copies[0]) == old
    assert "data/photos/local-only.txt" not in keys_in_catalog(path)


def test_rebuild_user_says_no(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = archived_folder(tmp_path)
    assert runner.invoke(cli.app, ["archive", str(folder), "--yes"]).exit_code == 0
    path = data_dir(tmp_path) / "catalog.sqlite"
    before = path.read_bytes()
    result = runner.invoke(cli.app, ["rebuild-catalog"], input="n\n")
    assert result.exit_code == 1
    assert "The local catalog was not changed." in result.output
    assert path.read_bytes() == before
    assert list(data_dir(tmp_path).glob("catalog-before-rebuild-*")) == []


def test_rebuild_lists_problems_and_exits_1(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    s3 = session.client("s3")
    s3.put_object(Bucket=BUCKET, Key="data/photos/plain.txt", Body=b"no metadata")
    result = runner.invoke(cli.app, ["rebuild-catalog", "--yes"])
    assert result.exit_code == 1, result.output
    assert "In data/ without IceDepot metadata, not recorded (1):" in result.output
    assert "data/photos/plain.txt" in result.output


def test_rebuild_options(session: boto3.Session, monkeypatch: pytest.MonkeyPatch) -> None:
    ready(monkeypatch, session)
    both = runner.invoke(
        cli.app, ["rebuild-catalog", "--from-manifests", "--snapshot", "_catalog/x"]
    )
    assert both.exit_code == 1
    assert "not both" in both.output
    bad = runner.invoke(cli.app, ["rebuild-catalog", "--snapshot", "_catalog/x"])
    assert bad.exit_code == 1
    assert "The local catalog was not changed." in bad.output


def test_rebuild_into_an_unusable_catalog(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    path = data_dir(tmp_path) / "catalog.sqlite"
    write(path, b"this is not a database at all" * 100)
    result = runner.invoke(cli.app, ["rebuild-catalog", "--yes"])
    assert result.exit_code == 1
    assert "is not an IceDepot catalog" in result.output
    assert path.read_bytes() == b"this is not a database at all" * 100


def record(key: str) -> None:
    with catalog.open_catalog() as cat:
        cat.add_object(
            key=key,
            collection="p",
            rel_path=key.rsplit("/", 1)[-1],
            size=1,
            sha256="a" * 64,
            mtime_ns=1,
            status=catalog.STATUS_VERIFIED,
            bucket=BUCKET,
        )


def test_snapshot_command_merges_another_computers_catalog(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    record("data/p/here.txt")
    monkeypatch.setenv("ICEDEPOT_DATA_DIR", str(tmp_path / "other-computer"))
    record("data/p/there.txt")
    assert runner.invoke(cli.app, ["snapshot"]).exit_code == 0
    monkeypatch.setenv("ICEDEPOT_DATA_DIR", str(data_dir(tmp_path)))
    result = runner.invoke(cli.app, ["snapshot"])
    assert result.exit_code == 0, result.output
    assert "merged it first" in result.output
    assert "catalog-before-sync-" in result.output  # the catalog before the merge is kept


def test_snapshot_command_with_a_lost_lock(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    record("data/p/a.txt")

    def taken(*_: object, **__: object) -> None:
        raise sync.LockLost(sync.LOCK_LOST)

    monkeypatch.setattr(sync, "save_under_lock", taken)
    result = runner.invoke(cli.app, ["snapshot"])
    assert result.exit_code == 1
    assert "Error: the archive lock was taken over" in result.output
    assert snapshots(session) == []
    archive = runner.invoke(cli.app, ["archive", str(archived_folder(tmp_path)), "--yes"])
    assert archive.exit_code == 0, archive.output  # the files are archived and verified
    assert "Warning: the archive lock was taken over" in archive.output
