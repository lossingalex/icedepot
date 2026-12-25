# SPDX-License-Identifier: Apache-2.0
"""The bucket README: specs/bucket-files. moto only."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from icedepot.core import bucket_files, readme, storage
from tests.s3_checksums import BUCKET, REGION, make_bucket


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        yield client


def stored(s3: Any) -> tuple[str, dict[str, str]]:
    answer = s3.get_object(Bucket=BUCKET, Key=bucket_files.README_KEY)
    return answer["Body"].read().decode("ascii"), answer["Metadata"]


def test_text_explains_recovery_without_icedepot() -> None:
    text = readme.text(BUCKET, REGION)
    assert text.isascii()
    assert all(len(line) < 100 for line in text.splitlines())
    for words in (
        BUCKET,
        f"Region: {REGION}",
        "You do NOT need IceDepot",
        "data/<folders>/<file>",
        "_thumbs/",
        "_manifests/",
        "_catalog/",
        "_restores/",
        "_deletions/",
        "_moves/",
        "icedepot.json",
        "Initiate restore",
        "Bulk retrieval",
        "48 hours",
        "Download",
        "aws s3api restore-object",
        '"Tier":"Bulk"',
        "aws s3 cp",
        "costs money",
        "icedepot-sha256",
        "sha256sum",
        "Delete, rename or move objects under data/",
        "Change the storage class",
    ):
        assert words in text, words


def test_missing_readme_is_written(s3: Any) -> None:
    assert readme.ensure(s3, BUCKET, REGION) is readme.Outcome.WRITTEN
    text, metadata = stored(s3)
    assert text == readme.text(BUCKET, REGION)
    assert metadata == {"icedepot-readme": "3", "icedepot-schema": storage.LAYOUT_VERSION}
    head = s3.head_object(Bucket=BUCKET, Key=bucket_files.README_KEY)
    assert head["ContentType"] == "text/plain; charset=utf-8"
    assert head.get("StorageClass", "STANDARD") == "STANDARD"
    assert readme.ensure(s3, BUCKET, REGION) is readme.Outcome.UP_TO_DATE


def test_older_readme_is_updated(s3: Any) -> None:
    s3.put_object(
        Bucket=BUCKET, Key=bucket_files.README_KEY, Body=b"old", Metadata={"icedepot-readme": "0"}
    )
    assert readme.ensure(s3, BUCKET, REGION) is readme.Outcome.UPDATED
    assert stored(s3)[0] == readme.text(BUCKET, REGION)
    versions = s3.list_object_versions(Bucket=BUCKET, Prefix=bucket_files.README_KEY)
    assert len(versions["Versions"]) == 2


@pytest.mark.parametrize("meta", [{}, {"icedepot-readme": "x"}])
def test_readme_without_the_mark_is_kept(s3: Any, meta: dict[str, str]) -> None:
    s3.put_object(Bucket=BUCKET, Key=bucket_files.README_KEY, Body=b"mine", Metadata=meta)
    assert readme.ensure(s3, BUCKET, REGION) is readme.Outcome.KEPT
    assert stored(s3)[0] == "mine"


def test_newer_readme_is_kept(s3: Any) -> None:
    s3.put_object(
        Bucket=BUCKET, Key=bucket_files.README_KEY, Body=b"new", Metadata={"icedepot-readme": "9"}
    )
    assert readme.ensure(s3, BUCKET, REGION) is readme.Outcome.UP_TO_DATE
    assert stored(s3)[0] == "new"


def test_readme_written_meanwhile_is_read_again(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    real_write = bucket_files.write
    calls: list[str | None] = []

    def first_loses(*args: Any, **kwargs: Any) -> str:
        calls.append(kwargs["replacing"])
        if len(calls) == 1:
            # Another computer writes its own README first.
            s3.put_object(Bucket=BUCKET, Key=bucket_files.README_KEY, Body=b"theirs")
        return real_write(*args, **kwargs)

    monkeypatch.setattr(bucket_files, "write", first_loses)
    assert readme.ensure(s3, BUCKET, REGION) is readme.Outcome.KEPT
    assert stored(s3)[0] == "theirs"


def test_conflict_every_time_is_an_error(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def always(*_: Any, **__: Any) -> str:
        raise bucket_files.Conflict("changed")

    monkeypatch.setattr(bucket_files, "write", always)
    with pytest.raises(readme.ReadmeError, match="kept changing"):
        readme.ensure(s3, BUCKET, REGION)


def test_refused_write_is_a_readme_error(s3: Any) -> None:
    def fail(**_: Any) -> None:
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "PutObject")

    s3.meta.events.register("before-call.s3.PutObject", fail)
    with pytest.raises(readme.ReadmeError, match="AccessDenied"):
        readme.ensure(s3, BUCKET, REGION)
