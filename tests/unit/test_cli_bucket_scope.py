# SPDX-License-Identifier: Apache-2.0
"""The archive, its dry run and the report follow the current bucket: specs/command-line.
moto and temporary folders only."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import auth, status
from tests import fakes
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, emulate_checksums, make_bucket

runner = CliRunner()


@pytest.fixture(autouse=True)
def not_signed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """`icedepot report` signs in to sync first: by default these tests are signed out, so
    no test reaches AWS. A test that calls ready() is signed in to moto instead."""
    monkeypatch.setattr(status, "overview", fakes.overview())


NEW_REGION = "eu-west-1"
NEW_BUCKET = f"icedepot-{ACCOUNT}-{NEW_REGION}"


def write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


@pytest.fixture
def session() -> Iterator[boto3.Session]:
    with mock_aws():
        boto_session = boto3.Session(region_name=REGION)
        make_bucket(boto_session.client("s3"), BUCKET)
        make_bucket(boto_session.client("s3"), NEW_BUCKET)
        emulate_checksums(boto_session)
        yield boto_session


def signed_in(monkeypatch: pytest.MonkeyPatch, session: boto3.Session, region: str) -> None:
    """Signed in with the bucket of ``region``, as after changing the region in the settings."""
    monkeypatch.setenv("AWS_DEFAULT_REGION", region)
    monkeypatch.setenv("AWS_REGION", region)
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot")
    connection = auth.Connection(auth.SignIn.READY, region, identity, session=session)
    overview = status.Overview(connection, fakes.all_ok())
    monkeypatch.setattr(status, "overview", lambda: overview)


def run(*args: str) -> Any:
    return runner.invoke(cli.app, list(args))


def data_keys(session: boto3.Session, bucket: str) -> list[str]:
    listing = session.client("s3").list_objects_v2(Bucket=bucket, Prefix="data/")
    return sorted(item["Key"] for item in listing.get("Contents", []))


def test_dry_run_without_a_known_bucket(tmp_path: Path) -> None:
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    result = run("archive", str(folder), "--dry-run")
    assert result.exit_code == 0, result.output
    assert "Bucket: none known yet on this computer" in result.output


def test_report_without_a_known_bucket(tmp_path: Path) -> None:
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    result = run("report", str(folder))
    assert result.exit_code == 0, result.output
    assert "No bucket known yet on this computer" in result.output
    assert "safe to delete" not in result.output.split("Checked", 1)[1].split("\n")[1]


def test_new_region_archives_everything_again(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    write(folder / "trip" / "b.jpg", b"two")
    signed_in(monkeypatch, session, REGION)
    assert run("archive", str(folder), "--yes").exit_code == 0
    first = run("report", str(folder))
    assert f"Bucket checked: {BUCKET}" in first.output
    assert f"The whole folder {folder} is safe to delete." in first.output

    # The region changes: the dry run and the archive now use the new bucket.
    signed_in(monkeypatch, session, NEW_REGION)
    dry = run("archive", str(folder), "--dry-run")
    assert dry.exit_code == 0, dry.output
    assert f"Bucket: {NEW_BUCKET}." in dry.output
    assert "To upload: 2 files, 6 bytes." in dry.output
    assert "Already archived: 0 files." in dry.output
    result = run("archive", str(folder), "--yes")
    assert result.exit_code == 0, result.output
    assert f"Bucket: {NEW_BUCKET}." in result.output
    assert data_keys(session, NEW_BUCKET) == data_keys(session, BUCKET)
    assert data_keys(session, NEW_BUCKET) == ["data/2019/a.jpg", "data/2019/trip/b.jpg"]

    after = run("report", str(folder))
    assert f"Bucket checked: {NEW_BUCKET}" in after.output
    assert f"The whole folder {folder} is safe to delete." in after.output


def test_report_follows_the_last_bucket(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    signed_in(monkeypatch, session, REGION)
    assert run("archive", str(folder), "--yes").exit_code == 0
    other = tmp_path / "2020"
    write(other / "c.jpg", b"three")
    signed_in(monkeypatch, session, NEW_REGION)
    assert run("archive", str(other), "--yes").exit_code == 0
    result = run("report", str(folder))
    assert result.exit_code == 0, result.output
    assert f"Bucket checked: {NEW_BUCKET}" in result.output
    assert "archived only in another bucket" in result.output
    assert BUCKET in result.output
    assert f"The whole folder {folder} is safe to delete." not in result.output
