# SPDX-License-Identifier: Apache-2.0
"""`icedepot audit`: specs/integrity-audit. moto and temporary folders only."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import audit, auth, catalog, status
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


def archive(tmp_path: Path) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.txt", b"0123456789")
    write(folder / "copy" / "a.txt", b"0123456789")
    write(folder / "b.txt", b"abc")
    result = runner.invoke(cli.app, ["archive", str(folder), "--yes"])
    assert result.exit_code == 0, result.output


def versions(session: boto3.Session) -> list[str]:
    answer = session.client("s3").list_object_versions(Bucket=BUCKET)
    return sorted(v["VersionId"] for v in answer.get("Versions", []))


def test_clean_archive(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    archive(tmp_path)
    before = versions(session)
    result = runner.invoke(cli.app, ["audit"])
    assert result.exit_code == 0, result.output
    assert f"Auditing the bucket {BUCKET}. Nothing in it or in the catalog is changed." in (
        result.output
    )
    assert "Objects under data/ in the bucket: 2." in result.output
    assert "Manifests: 1, listing 2 objects." in result.output
    assert "No problem found: the bucket, the catalog and the manifests agree." in result.output
    assert versions(session) == before


def test_problem_exits_1_with_a_hint(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    archive(tmp_path)
    session.client("s3").put_object(Bucket=BUCKET, Key="data/photos/stray.txt", Body=b"s")
    result = runner.invoke(cli.app, ["audit"])
    assert result.exit_code == 1
    assert "Problem: In the bucket but not in the local catalog (1):" in result.output
    assert "  data/photos/stray.txt: in no manifest" in result.output
    assert "1 problem found, 0 notes." in result.output
    assert "icedepot sync" in result.output


def test_json_report(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    archive(tmp_path)
    result = runner.invoke(cli.app, ["audit", "--json", "--check-objects"])
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["bucket"] == BUCKET
    assert report["clean"] is True
    assert report["checked_objects"] is True
    assert report["counts"]["objects_checked"] == 2
    assert report["problems"] == report["notes"] == []


def test_check_objects_is_announced(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    archive(tmp_path)
    result = runner.invoke(cli.app, ["audit", "--check-objects"])
    assert result.exit_code == 0, result.output
    assert "one request per file, nothing restored" in result.output
    assert "Objects whose details were read: 2." in result.output


def test_notes_keep_exit_code_0(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    archive(tmp_path)
    session.client("s3").put_object(
        Bucket=BUCKET, Key=f"_thumbs/cd/{'cd' * 32}/s256.webp", Body=b"webp"
    )
    result = runner.invoke(cli.app, ["audit"])
    assert result.exit_code == 0, result.output
    assert "Note: Thumbnails and previews no catalog record uses (1):" in result.output
    assert "No problem found, 1 note." in result.output


def test_signed_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "overview", fakes.overview())
    result = runner.invoke(cli.app, ["audit"])
    assert result.exit_code == 1
    assert "Nothing was changed." in result.output


def test_listing_refused(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)

    def fail(**_: Any) -> None:
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "ListObjectsV2")

    session.events.register("before-call.s3.ListObjectsV2", fail)
    result = runner.invoke(cli.app, ["audit"])
    assert result.exit_code == 1
    assert "Error: The bucket could not be listed under data/" in result.output


def test_audit_does_not_create_a_catalog(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    assert not catalog.catalog_path().exists()
    result = runner.invoke(cli.app, ["audit"])
    assert result.exit_code == 0, result.output
    assert not catalog.catalog_path().exists()
    assert audit.HINT_SYNC not in result.output
