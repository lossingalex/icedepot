# SPDX-License-Identifier: Apache-2.0
"""`icedepot restore download` and free-download mode: specs/restore-downloads.

moto and temporary folders only.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path

import boto3
import pytest
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import auth, catalog, cost, download, restore, status
from tests import fakes
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, make_bucket

runner = CliRunner()
FILES = {"a.jpg": b"first photo", "day 2/b.jpg": b"second photo, longer"}


@pytest.fixture
def session() -> Iterator[boto3.Session]:
    with mock_aws():
        boto_session = boto3.Session(region_name=REGION)
        s3 = boto_session.client("s3")
        make_bucket(s3)
        with catalog.open_catalog() as cat:
            cat.start_batch("b1", "Pictures", "trip", bucket=BUCKET)
            for rel, body in FILES.items():
                key = f"data/trip/{rel}"
                s3.put_object(Bucket=BUCKET, Key=key, Body=body, StorageClass="DEEP_ARCHIVE")
                cat.add_object(
                    bucket=BUCKET,
                    key=key,
                    collection="trip",
                    rel_path=rel,
                    size=len(body),
                    sha256=hashlib.sha256(body).hexdigest(),
                    mtime_ns=0,
                    status=catalog.STATUS_VERIFIED,
                )
        identity = auth.Identity(
            ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot"
        )
        connection = auth.Connection(auth.SignIn.READY, REGION, identity, session=boto_session)
        overview = status.Overview(connection, fakes.all_ok())
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(status, "overview", lambda: overview)
            yield boto_session


def run(*args: str) -> tuple[int, str]:
    result = runner.invoke(cli.app, ["restore", *args])
    return result.exit_code, result.output


def test_download_after_a_request(session: boto3.Session, tmp_path: Path) -> None:
    assert run("add", "--folder", "trip")[0] == 0
    code, out = run("request", "--yes")
    assert code == 0, out
    code, out = run("download", "--to", str(tmp_path / "back"))
    assert code == 0, out
    assert "2 files downloaded and verified" in out
    for rel, body in FILES.items():
        assert (tmp_path / "back" / "trip" / rel).read_bytes() == body
    code, out = run("download", "--to", str(tmp_path / "back"))
    assert code == 0, out
    assert "2 already there" in out
    code, out = run("show")
    assert "Free downloads left this month" in out
    assert "counting only IceDepot's downloads on this computer" in out


def test_download_reports_a_damaged_copy(session: boto3.Session, tmp_path: Path) -> None:
    session.client("s3").put_object(
        Bucket=BUCKET, Key="data/trip/a.jpg", Body=b"changed", StorageClass="DEEP_ARCHIVE"
    )
    run("add", "data/trip/a.jpg")
    run("request", "--yes")
    code, out = run("download", "--to", str(tmp_path))
    assert code == 1
    assert "Damaged (SHA-256 differs from the archive)" in out
    assert (tmp_path / "trip" / "a.jpg").exists()
    code, out = run("download", "--to", str(tmp_path))
    assert "A damaged copy from before is still at" in out


def test_download_needs_a_requested_basket(session: boto3.Session, tmp_path: Path) -> None:
    code, out = run("download", "--to", str(tmp_path))
    assert code == 1 and "no restore requested yet" in out
    code, out = run("download", "20261201T100000Z-abcdef", "--to", str(tmp_path))
    assert code == 1 and "no requested restore basket" in out


def test_download_error_is_shown(session: boto3.Session, tmp_path: Path) -> None:
    run("add", "--folder", "trip")
    run("request", "--yes")
    taken = tmp_path / "file"
    taken.write_bytes(b"")
    code, out = run("download", "--to", str(taken))
    assert code == 1 and "cannot be made" in out


def test_free_only_request_and_download(
    session: boto3.Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cost, "free_download_bytes", lambda: len(FILES["a.jpg"]) + 1)
    run("add", "--folder", "trip")
    code, out = run("request", "--yes", "--free-only")
    assert code == 0, out
    assert "1 file kept in the basket for next month" in out
    assert "1 file kept in the restore basket for next month's free downloads" in out
    with restore.open_store() as store:
        assert [item.key for item in store.open_basket(BUCKET).items] == ["data/trip/day 2/b.jpg"]
    code, out = run("request", "--yes", "--free-only")
    assert code == 1 and "Nothing fits in this month's free download allowance" in out
    code, out = run("download", "--to", str(tmp_path), "--free-only")
    assert code == 0, out
    assert "1 file downloaded and verified" in out


def test_free_only_download_leaves_files_for_next_month(
    session: boto3.Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run("add", "--folder", "trip")
    run("request", "--yes")
    monkeypatch.setattr(cost, "free_download_bytes", lambda: len(FILES["a.jpg"]) + 1)
    code, out = run("download", "--to", str(tmp_path), "--free-only")
    assert code == 0, out
    assert "1 waiting for next month" in out
    assert "1 file kept for next month's free downloads" in out


def test_default_folder_is_in_downloads() -> None:
    assert download.default_folder("x") == Path.home() / "Downloads" / "IceDepot restore x"
