# SPDX-License-Identifier: Apache-2.0
"""The bucket root files: specs/quality-checks, "Only the bucket root files are replaced".
moto only."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from moto import mock_aws

from icedepot.core import bucket_files
from tests.s3_checksums import BUCKET, REGION, make_bucket


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        yield client


def write(s3: Any, key: str, body: bytes, replacing: str | None) -> str:
    return bucket_files.write(
        s3, BUCKET, key, body, content_type="text/plain", metadata={"a": "1"}, replacing=replacing
    )


def refuse(s3: Any, operation: str, code: str) -> None:
    def fail(**_: Any) -> None:
        raise ClientError({"Error": {"Code": code, "Message": "no"}}, operation)

    s3.meta.events.register(f"before-call.s3.{operation}", fail)


def test_create_read_and_replace_on_the_version_read(s3: Any) -> None:
    assert bucket_files.read(s3, BUCKET, bucket_files.README_KEY) is None
    first = write(s3, bucket_files.README_KEY, b"one", None)
    found = bucket_files.read(s3, BUCKET, bucket_files.README_KEY)
    assert found is not None
    assert (found.body, found.etag, found.metadata) == (b"one", first, {"a": "1"})
    head = s3.head_object(Bucket=BUCKET, Key=bucket_files.README_KEY)
    assert head.get("StorageClass", "STANDARD") == "STANDARD"
    write(s3, bucket_files.README_KEY, b"two", first)
    again = bucket_files.read(s3, BUCKET, bucket_files.README_KEY)
    assert again is not None and again.body == b"two"
    # The bucket is versioned: the replaced text is kept as an older version.
    versions = s3.list_object_versions(Bucket=BUCKET, Prefix=bucket_files.README_KEY)
    assert len(versions["Versions"]) == 2


def test_stale_version_or_existing_file_is_a_conflict(s3: Any) -> None:
    first = write(s3, bucket_files.MARKER_KEY, b"{}", None)
    write(s3, bucket_files.MARKER_KEY, b"{ }", first)
    with pytest.raises(bucket_files.Conflict):
        write(s3, bucket_files.MARKER_KEY, b"late", first)
    with pytest.raises(bucket_files.Conflict):
        write(s3, bucket_files.MARKER_KEY, b"new", None)
    found = bucket_files.read(s3, BUCKET, bucket_files.MARKER_KEY)
    assert found is not None and found.body == b"{ }"


def test_replacing_a_file_that_is_gone_is_a_conflict(s3: Any) -> None:
    with pytest.raises(bucket_files.Conflict):
        write(s3, bucket_files.README_KEY, b"x", '"0123"')


@pytest.mark.parametrize("key", ["data/photos/a.jpg", "_catalog/x", "readme.txt", ""])
def test_other_keys_are_refused(s3: Any, key: str) -> None:
    with pytest.raises(bucket_files.BucketFileError, match="not a bucket root file"):
        write(s3, key, b"x", None)
    with pytest.raises(bucket_files.BucketFileError):
        bucket_files.read(s3, BUCKET, key)
    assert "Contents" not in s3.list_objects_v2(Bucket=BUCKET)


def test_errors_are_explained(s3: Any) -> None:
    refuse(s3, "PutObject", "AccessDenied")
    refuse(s3, "GetObject", "InternalError")
    with pytest.raises(bucket_files.BucketFileError, match=r"refused to write README.txt \(Acc"):
        write(s3, bucket_files.README_KEY, b"x", None)
    with pytest.raises(bucket_files.BucketFileError, match=r"read icedepot.json \(InternalError"):
        bucket_files.read(s3, BUCKET, bucket_files.MARKER_KEY)


def test_network_errors_are_explained(s3: Any) -> None:
    def down(**_: Any) -> None:
        raise EndpointConnectionError(endpoint_url="https://s3")

    s3.meta.events.register("before-call.s3.PutObject", down)
    s3.meta.events.register("before-call.s3.GetObject", down)
    with pytest.raises(bucket_files.BucketFileError, match="could not be reached"):
        write(s3, bucket_files.README_KEY, b"x", None)
    with pytest.raises(bucket_files.BucketFileError, match="could not be reached"):
        bucket_files.read(s3, BUCKET, bucket_files.README_KEY)


def test_oversized_file_is_refused(s3: Any) -> None:
    write(s3, bucket_files.MARKER_KEY, b"x" * 20, None)
    with pytest.raises(bucket_files.BucketFileError, match="larger than 10 bytes"):
        bucket_files.read(s3, BUCKET, bucket_files.MARKER_KEY, max_bytes=10)
