# SPDX-License-Identifier: Apache-2.0
"""`icedepot share` (specs/command-line, specs/share-links). moto and temporary folders only."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import auth, catalog, config, media, status, storage
from tests import fakes

runner = CliRunner()
REGION = "eu-west-3"
BUCKET = f"icedepot-123456789012-{REGION}"
SHA = "cd" * 32
KEY = "data/trips/IMG_1.jpg"


@pytest.fixture
def s3(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    with mock_aws():
        connection = auth.connect(settings=config.Settings(region=REGION))
        overview = status.Overview(connection, fakes.all_ok())
        monkeypatch.setattr(status, "overview", lambda: overview)
        client = boto3.client("s3", region_name=REGION)
        client.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        with catalog.open_catalog() as cat:
            found = cat.add_object(
                bucket=BUCKET,
                key=KEY,
                collection="trips",
                rel_path="IMG_1.jpg",
                size=5,
                sha256=SHA,
                mtime_ns=0,
                status=catalog.STATUS_VERIFIED,
            )
            cat.set_media(found.id, media.Media(kind=media.PHOTO))
            cat.add_thumb(found.id, media.PREVIEW, storage.thumbnail_key(SHA, media.PREVIEW), 4)
        client.put_object(Bucket=BUCKET, Key=KEY, Body=b"photo", StorageClass="DEEP_ARCHIVE")
        client.put_object(
            Bucket=BUCKET, Key=storage.thumbnail_key(SHA, media.PREVIEW), Body=b"webp"
        )
        yield client


def share(*args: str) -> Any:
    return runner.invoke(cli.app, ["share", *args])


def test_share_a_restored_file(s3: Any) -> None:
    s3.restore_object(Bucket=BUCKET, Key=KEY, RestoreRequest={"Days": 2})
    result = share(KEY, "--hours", "3")
    assert result.exit_code == 0, result.output
    assert "Share link to the restored file IMG_1.jpg (data/trips/IMG_1.jpg):" in result.output
    assert f"https://{BUCKET}.s3.{REGION}.amazonaws.com/" in result.output
    assert "this computer's time), about 3 hours from now." in result.output
    assert "free 100 GB per month" in result.output


def test_share_a_file_not_restored(s3: Any) -> None:
    result = share(KEY)
    assert result.exit_code == 1
    assert "Restore it first" in result.output
    assert "https://" not in result.output


def test_share_the_preview(s3: Any) -> None:
    result = share(KEY, "--preview")
    assert result.exit_code == 0, result.output
    assert "Share link to the p1600 preview of IMG_1 (p1600).webp" in result.output
    assert "about 12 hours from now." in result.output


def test_hours_checked_before_signing_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "overview", lambda: pytest.fail("signed in"))
    result = share(KEY, "--hours", "24")
    assert result.exit_code == 1
    assert "1 to 12 hours, not 24" in result.output


def test_not_signed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "overview", fakes.overview())
    result = share(KEY)
    assert result.exit_code == 1
    assert "Nothing was changed." in result.output


def test_unknown_key(s3: Any) -> None:
    result = share("data/trips/nothing.jpg")
    assert result.exit_code == 1
    assert "not an archived file" in result.output
