# SPDX-License-Identifier: Apache-2.0
"""The bucket README, icedepot.json and the write lock from the command line:
specs/command-line and specs/bucket-files. moto and temporary folders only."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import archive, auth, bucket_files, marker, readme, scanner, snapshot, status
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


@pytest.fixture(autouse=True)
def ready(monkeypatch: pytest.MonkeyPatch, session: boto3.Session) -> None:
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot")
    connection = auth.Connection(auth.SignIn.READY, REGION, identity, session=session)
    overview = status.Overview(connection, fakes.all_ok())
    monkeypatch.setattr(status, "overview", lambda: overview)


def s3(session: boto3.Session) -> Any:
    return session.client("s3")


def stored_marker(session: boto3.Session) -> dict[str, Any]:
    body = s3(session).get_object(Bucket=BUCKET, Key=bucket_files.MARKER_KEY)["Body"].read()
    document: dict[str, Any] = json.loads(body)
    return document


def put_marker(session: boto3.Session, document: object) -> None:
    body = document if isinstance(document, bytes) else json.dumps(document).encode()
    s3(session).put_object(Bucket=BUCKET, Key=bucket_files.MARKER_KEY, Body=body)


def locked_by(device: str, expires: datetime, catalog: object = None) -> dict[str, Any]:
    return {
        "icedepot": "bucket marker",
        "layout_version": 1,
        "catalog": catalog,
        "lock": {
            "id": "0badf00d",
            "device": device,
            "since": marker.format_time(expires - timedelta(minutes=15)),
            "expires": marker.format_time(expires),
        },
        "updated_by": "IceDepot 0.0.1",
    }


def folder_with_files(tmp_path: Path, name: str = "photos") -> Path:
    folder = tmp_path / name
    write(folder / "a.txt", b"0123456789")
    write(folder / name / "b.txt", name.encode())
    return folder


def archive_folder(folder: Path, *args: str) -> Any:
    return runner.invoke(cli.app, ["archive", str(folder), "--yes", *args])


def test_first_archive_writes_the_readme_and_the_marker(
    tmp_path: Path, session: boto3.Session
) -> None:
    result = archive_folder(folder_with_files(tmp_path))
    assert result.exit_code == 0, result.output
    assert "Bucket README written: README.txt explains how to get the files back" in result.output
    body = s3(session).get_object(Bucket=BUCKET, Key=bucket_files.README_KEY)["Body"].read()
    assert body.decode() == readme.text(BUCKET, REGION)
    document = stored_marker(session)
    newest = snapshot.list_snapshots(s3(session), BUCKET)[-1].key
    assert document["lock"] is None
    assert document["layout_version"] == 1
    assert document["catalog"]["generation"] == 1
    assert document["catalog"]["snapshot"] == newest
    assert document["catalog"]["device"] == marker.device_name()
    marker.parse_time(document["catalog"]["saved_at"])


def test_second_archive_is_generation_2(tmp_path: Path, session: boto3.Session) -> None:
    assert archive_folder(folder_with_files(tmp_path, "one")).exit_code == 0
    second = archive_folder(folder_with_files(tmp_path, "two"))
    assert second.exit_code == 0, second.output
    assert "Bucket README" not in second.output  # already up to date: nothing to say
    named = stored_marker(session)["catalog"]
    assert named["generation"] == 2
    head = s3(session).head_object(Bucket=BUCKET, Key=named["snapshot"])
    assert head["Metadata"]["icedepot-generation"] == "2"
    assert f"Catalog snapshot saved: {named['snapshot']}." in second.output


def test_nothing_to_upload_still_uses_the_lock(tmp_path: Path, session: boto3.Session) -> None:
    folder = folder_with_files(tmp_path)
    assert archive_folder(folder).exit_code == 0
    again = archive_folder(folder)
    assert again.exit_code == 0, again.output
    assert "Nothing to upload" in again.output
    document = stored_marker(session)
    assert document["lock"] is None
    assert document["catalog"]["snapshot"] in again.output


def test_nothing_to_upload_while_locked_skips_the_snapshot(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = folder_with_files(tmp_path)
    assert archive_folder(folder).exit_code == 0
    real_check = marker.check

    def check_then_lock(client: Any, bucket: str, **kwargs: Any) -> marker.Found:
        found = real_check(client, bucket, **kwargs)
        put_marker(session, locked_by("laptop", datetime.now(UTC) + timedelta(minutes=10)))
        return found

    monkeypatch.setattr(marker, "check", check_then_lock)
    again = archive_folder(folder)
    assert again.exit_code == 0, again.output
    assert "in use by laptop" in again.output
    assert "No catalog snapshot was saved; run `icedepot snapshot` later." in again.output
    assert len(snapshot.list_snapshots(s3(session), BUCKET)) == 1


def test_busy_lock_stops_before_hashing(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    put_marker(session, locked_by("laptop", datetime.now(UTC) + timedelta(minutes=10)))

    def fail(*_: object, **__: object) -> None:
        pytest.fail("the folder was read")

    monkeypatch.setattr(scanner, "scan", fail)
    result = archive_folder(folder_with_files(tmp_path))
    assert result.exit_code == 1
    assert "the archive is in use by laptop" in result.output
    assert "run `icedepot unlock` to remove the lock" in result.output
    assert "Nothing was read or uploaded." in result.output
    assert stored_marker(session)["lock"]["device"] == "laptop"
    listing = s3(session).list_objects_v2(Bucket=BUCKET)
    assert [item["Key"] for item in listing["Contents"]] == [bucket_files.MARKER_KEY]


def test_lock_taken_meanwhile_stops_before_upload(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_check = marker.check

    def check_then_lock(client: Any, bucket: str, **kwargs: Any) -> marker.Found:
        found = real_check(client, bucket, **kwargs)
        put_marker(session, locked_by("laptop", datetime.now(UTC) + timedelta(minutes=10)))
        return found

    monkeypatch.setattr(marker, "check", check_then_lock)
    result = archive_folder(folder_with_files(tmp_path))
    assert result.exit_code == 1
    assert "Nothing was uploaded." in result.output
    assert "Contents" not in s3(session).list_objects_v2(Bucket=BUCKET, Prefix="data/")


def test_expired_lock_is_taken_over(tmp_path: Path, session: boto3.Session) -> None:
    put_marker(session, locked_by("laptop", datetime.now(UTC) - timedelta(minutes=20)))
    result = archive_folder(folder_with_files(tmp_path))
    assert result.exit_code == 0, result.output
    assert "Took over the archive lock left by laptop: it expired at" in result.output
    assert not re.search(r"\dT\d\d:\d\d:\d\dZ", result.output)  # local, not UTC
    assert stored_marker(session)["lock"] is None


def test_lock_released_after_an_error(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any, **__: Any) -> None:
        raise RuntimeError("stopped")

    monkeypatch.setattr(archive, "carry_out", broken)
    result = archive_folder(folder_with_files(tmp_path))
    assert isinstance(result.exception, RuntimeError)
    assert stored_marker(session)["lock"] is None


def test_damaged_marker_stops_the_archive(tmp_path: Path, session: boto3.Session) -> None:
    put_marker(session, b"{damaged")
    result = archive_folder(folder_with_files(tmp_path))
    assert result.exit_code == 1
    assert "icedepot.json in the bucket cannot be read (not valid JSON)" in result.output
    assert "Run `icedepot unlock` to replace it with a new one" in result.output
    assert "Contents" not in s3(session).list_objects_v2(Bucket=BUCKET, Prefix="data/")


def test_newer_layout_stops_the_archive(tmp_path: Path, session: boto3.Session) -> None:
    newer = locked_by("x", datetime.now(UTC))
    newer.update(layout_version=2, lock=None)
    put_marker(session, newer)
    result = archive_folder(folder_with_files(tmp_path))
    assert result.exit_code == 1
    assert "Update IceDepot first" in result.output
    assert stored_marker(session)["layout_version"] == 2


def test_dry_run_does_not_touch_the_marker(tmp_path: Path, session: boto3.Session) -> None:
    put_marker(session, b"{damaged")
    result = runner.invoke(cli.app, ["archive", str(folder_with_files(tmp_path)), "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "icedepot.json" not in result.output


def test_readme_failure_does_not_stop_the_archive(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(*_: Any) -> readme.Outcome:
        raise readme.ReadmeError("S3 refused to write README.txt (AccessDenied)")

    monkeypatch.setattr(readme, "ensure", refused)
    result = archive_folder(folder_with_files(tmp_path))
    assert result.exit_code == 0, result.output
    assert "Bucket README not written: S3 refused to write README.txt (AccessDenied)" in (
        result.output
    )


def test_readme_outcomes_are_shown(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = folder_with_files(tmp_path)
    monkeypatch.setattr(readme, "ensure", lambda *_: readme.Outcome.UPDATED)
    assert "Bucket README updated" in archive_folder(folder).output
    write(folder / "c.txt", b"new")
    monkeypatch.setattr(readme, "ensure", lambda *_: readme.Outcome.KEPT)
    assert "was not written by IceDepot, so it was left as it is" in archive_folder(folder).output


def test_lost_lock_and_failed_release_are_reported(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = folder_with_files(tmp_path)
    monkeypatch.setattr(marker.Held, "release", lambda *_: False)
    lost = archive_folder(folder)
    assert "The archive lock was taken over or removed" in lost.output

    def fail(*_: Any) -> bool:
        raise marker.MarkerError("S3 refused to write icedepot.json (AccessDenied)")

    monkeypatch.setattr(marker.Held, "release", fail)
    # The sync before the archive would take and keep the lock too: this test is about the
    # archive's own release.
    monkeypatch.setattr(cli, "_sync_before_archive", lambda *_: None)
    s3(session).delete_object(Bucket=BUCKET, Key=bucket_files.MARKER_KEY)  # the lock left above
    write(folder / "c.txt", b"new")
    failed = archive_folder(folder)
    assert "Archive lock not released: S3 refused" in failed.output
    assert "It clears by itself within 15 minutes, or run `icedepot unlock`." in failed.output


def test_snapshot_command_takes_and_releases_the_lock(session: boto3.Session) -> None:
    result = runner.invoke(cli.app, ["snapshot"])
    assert result.exit_code == 0, result.output
    document = stored_marker(session)
    assert document["lock"] is None
    assert document["catalog"]["generation"] == 1
    # Unchanged catalog: no new generation, the marker still names the newest snapshot.
    again = runner.invoke(cli.app, ["snapshot"])
    assert again.exit_code == 0, again.output
    assert stored_marker(session)["catalog"] == document["catalog"]


def test_unchanged_snapshot_fills_a_missing_catalog_block(session: boto3.Session) -> None:
    assert runner.invoke(cli.app, ["snapshot"]).exit_code == 0
    first = stored_marker(session)["catalog"]
    s3(session).delete_object(Bucket=BUCKET, Key=bucket_files.MARKER_KEY)
    assert runner.invoke(cli.app, ["snapshot"]).exit_code == 0
    assert stored_marker(session)["catalog"]["snapshot"] == first["snapshot"]
    assert stored_marker(session)["catalog"]["generation"] == 1


def test_snapshot_command_while_locked(session: boto3.Session) -> None:
    put_marker(session, locked_by("laptop", datetime.now(UTC) + timedelta(minutes=10)))
    result = runner.invoke(cli.app, ["snapshot"])
    assert result.exit_code == 1
    assert "in use by laptop" in result.output
    assert "No snapshot was saved." in result.output
    assert snapshot.list_snapshots(s3(session), BUCKET) == []


def test_unlock_removes_a_stale_lock(session: boto3.Session) -> None:
    catalog = {"generation": 3, "snapshot": "k", "device": "d", "saved_at": "2026-01-01T00:00:00Z"}
    put_marker(session, locked_by("laptop", datetime.now(UTC) + timedelta(minutes=5), catalog))
    result = runner.invoke(cli.app, ["unlock"], input="y\n")
    assert result.exit_code == 0, result.output
    assert re.search(r"locked by laptop since \d{4}-\d\d-\d\d \d\d:\d\d \(it", result.output)
    assert "unless renewed" in result.output
    assert "Remove the archive lock held by laptop?" in result.output
    assert not re.search(r"\dT\d\d:\d\d:\d\dZ", result.output)  # local, not UTC
    assert "Archive lock removed." in result.output
    assert stored_marker(session)["lock"] is None
    assert stored_marker(session)["catalog"] == catalog


def test_a_lock_renewed_before_the_answer_stays(
    session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    put_marker(session, locked_by("laptop", datetime.now(UTC) + timedelta(minutes=5)))

    def renew_and_agree(_: str) -> bool:
        put_marker(session, locked_by("laptop", datetime.now(UTC) + timedelta(minutes=15)))
        return True

    monkeypatch.setattr(cli, "_ask", renew_and_agree)
    result = runner.invoke(cli.app, ["unlock"])
    assert result.exit_code == 1
    assert "IceDepot is still working there" in result.output
    assert stored_marker(session)["lock"]["device"] == "laptop"


def test_unlock_said_no(session: boto3.Session) -> None:
    put_marker(session, locked_by("laptop", datetime.now(UTC) - timedelta(minutes=5)))
    result = runner.invoke(cli.app, ["unlock"], input="n\n")
    assert result.exit_code == 1
    assert "it has expired" in result.output
    assert "Nothing was changed." in result.output
    assert stored_marker(session)["lock"]["device"] == "laptop"


def test_unlock_with_no_lock(session: boto3.Session) -> None:
    result = runner.invoke(cli.app, ["unlock"])
    assert result.exit_code == 0
    assert "The archive is not locked: nothing to remove." in result.output


def test_unlock_replaces_an_unreadable_marker(session: boto3.Session) -> None:
    put_marker(session, b"{damaged")
    declined = runner.invoke(cli.app, ["unlock"], input="n\n")
    assert declined.exit_code == 1
    assert "icedepot.json in the bucket cannot be read (not valid JSON)." in declined.output
    result = runner.invoke(cli.app, ["unlock", "--yes"])
    assert result.exit_code == 0, result.output
    assert "icedepot.json replaced with a new one, without a lock." in result.output
    assert stored_marker(session)["lock"] is None


def test_unlock_refuses_a_newer_layout(session: boto3.Session) -> None:
    newer = locked_by("x", datetime.now(UTC))
    newer["layout_version"] = 2
    put_marker(session, newer)
    result = runner.invoke(cli.app, ["unlock", "--yes"])
    assert result.exit_code == 1
    assert "Update IceDepot first" in result.output
    assert stored_marker(session)["layout_version"] == 2


def test_unlock_write_conflicts(session: boto3.Session, monkeypatch: pytest.MonkeyPatch) -> None:
    def changed(*_: Any) -> None:
        raise marker.MarkerError("icedepot.json changed meanwhile; run `icedepot unlock` again")

    put_marker(session, locked_by("laptop", datetime.now(UTC)))
    monkeypatch.setattr(marker, "remove_lock", changed)
    assert "changed meanwhile" in runner.invoke(cli.app, ["unlock", "--yes"]).output
    put_marker(session, b"{damaged")
    monkeypatch.setattr(marker, "replace_unreadable", changed)
    result = runner.invoke(cli.app, ["unlock", "--yes"])
    assert result.exit_code == 1
    assert "changed meanwhile" in result.output


def test_unlock_needs_a_sign_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "overview", fakes.overview(auth.SignIn.NOT_SIGNED_IN))
    result = runner.invoke(cli.app, ["unlock", "--yes"])
    assert result.exit_code == 1
    assert "Nothing was changed." in result.output


def test_a_lost_lock_stops_the_archive(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = folder_with_files(tmp_path)
    monkeypatch.setattr(cli, "_sync_before_archive", lambda *_: None)
    take = marker.acquire

    def lost_at_once(*args: Any, **options: Any) -> marker.Held:
        held = take(*args, **options)
        held.lost = True
        return held

    monkeypatch.setattr(marker, "acquire", lost_at_once)
    result = archive_folder(folder)
    assert result.exit_code == 1
    assert marker.LOST_LOCK in result.output
    assert s3(session).list_objects_v2(Bucket=BUCKET, Prefix="data/")["KeyCount"] == 0
