# SPDX-License-Identifier: Apache-2.0
"""The bucket policy that refuses replacing archived files: specs/aws-setup-stack.

"Archived files cannot be replaced". moto does not evaluate policy conditions, so the policy
from the template is evaluated in ``tests/bucket_policy.py``, against hand-made requests and
against the requests the app really sends while its core functions run on moto.
"""

from __future__ import annotations

import hashlib
import os
import urllib.parse
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws

from icedepot.core import bucket_files, catalog, snapshot, storage
from tests.bucket_policy import Request, denied, template_policy
from tests.s3_checksums import BUCKET, REGION, ChecksumStore, emulate_checksums, make_bucket

POLICY = template_policy(BUCKET)


def is_denied(request: Request) -> bool:
    return denied(POLICY, BUCKET, request)


def test_only_one_deny_statement_for_everyone() -> None:
    [statement] = POLICY["Statement"]
    assert statement["Sid"] == "NeverReplaceArchivedFiles"
    assert statement["Effect"] == "Deny"
    assert statement["Principal"] == "*"
    assert statement["Action"] == "s3:PutObject"
    assert statement["Resource"] == [
        f"arn:aws:s3:::{BUCKET}/data/*",
        f"arn:aws:s3:::{BUCKET}/_manifests/*",
    ]
    assert statement["Condition"] == {
        "Bool": {"s3:ObjectCreationOperation": "true"},
        "Null": {"s3:if-none-match": "true"},
    }


@pytest.mark.parametrize("key", ["data/photos/a.jpg", "_manifests/b1.jsonl.gz"])
@pytest.mark.parametrize("operation", ["PutObject", "CompleteMultipartUpload", "CopyObject"])
def test_object_creation_without_if_none_match_is_refused(operation: str, key: str) -> None:
    assert is_denied(Request(operation, key))
    assert is_denied(Request(operation, key, if_match='"etag"'))


@pytest.mark.parametrize("operation", ["PutObject", "CompleteMultipartUpload"])
def test_conditional_creation_is_allowed(operation: str) -> None:
    assert not is_denied(Request(operation, "data/photos/a.jpg", if_none_match="*"))


@pytest.mark.parametrize("operation", ["CreateMultipartUpload", "UploadPart", "UploadPartCopy"])
def test_multipart_parts_are_allowed(operation: str) -> None:
    assert not is_denied(Request(operation, "data/photos/video.mov"))


@pytest.mark.parametrize(
    "request_",
    [
        Request("PutObject", "README.txt", if_match='"etag"'),
        Request("PutObject", "icedepot.json"),
        Request("PutObject", "_thumbs/ab/abc/thumb.webp"),
        Request("PutObject", "_catalog/catalog-1.sqlite.gz"),
        Request("PutObject", "_restores/basket.sent"),
        Request("GetObject", "data/photos/a.jpg"),
        Request("RestoreObject", "data/photos/a.jpg"),
        Request("PutObject", "database/a.jpg"),  # only the data/ prefix itself
    ],
)
def test_other_files_and_calls_are_untouched(request_: Request) -> None:
    assert not is_denied(request_)


# --- The requests the app really sends -----------------------------------------------


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        yield client


@pytest.fixture
def checksums(s3: Any) -> ChecksumStore:
    return emulate_checksums(s3)


@pytest.fixture
def sent(s3: Any) -> list[Request]:
    """Every object write the client sends, as S3 sees it for the policy."""
    found: list[Request] = []

    def keep(params: dict[str, Any], model: Any, **_: Any) -> None:
        headers = {k.lower(): v for k, v in params["headers"].items()}
        key = urllib.parse.unquote(params["url_path"].split("?")[0].lstrip("/"))
        found.append(
            Request(model.name, key, headers.get("if-none-match"), headers.get("if-match"))
        )

    s3.meta.events.register("before-call.s3", keep)
    return found


def write(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def upload(s3: Any, path: Path, key: str) -> storage.Uploaded:
    st = path.stat()
    return storage.upload(
        s3,
        BUCKET,
        key,
        path,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        size=st.st_size,
        mtime_ns=st.st_mtime_ns,
        batch_id="b1",
        part_size=storage.MIN_PART_SIZE,
    )


def test_every_write_of_a_run_passes_the_policy(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, sent: list[Request]
) -> None:
    upload(s3, write(tmp_path / "a.jpg", b"photo bytes"), "data/photos/a.jpg")
    big = write(tmp_path / "video.mov", os.urandom(2 * storage.MIN_PART_SIZE + 7))
    upload(s3, big, "data/photos/video.mov")
    storage.put_manifest(s3, BUCKET, "b1", [{"key": "data/photos/a.jpg"}])
    storage.put_thumbnail(s3, BUCKET, "a" * 64, "thumb", b"webp")
    first = bucket_files.write(
        s3,
        BUCKET,
        bucket_files.README_KEY,
        b"one",
        content_type="text/plain",
        metadata={},
        replacing=None,
    )
    bucket_files.write(
        s3,
        BUCKET,
        bucket_files.README_KEY,
        b"two",
        content_type="text/plain",
        metadata={},
        replacing=first,
    )
    with catalog.open_catalog(tmp_path / "app") as cat:
        snapshot.save(s3, BUCKET, cat, now=datetime(2026, 12, 17, tzinfo=UTC))

    writes = [r for r in sent if r.action == "s3:PutObject"]
    operations = {r.operation for r in writes}
    assert {"PutObject", "CreateMultipartUpload", "UploadPart", "CompleteMultipartUpload"} <= (
        operations
    )
    under_policy = [r for r in writes if r.key.startswith(("data/", "_manifests/"))]
    assert len(under_policy) >= 6
    refused = [r for r in writes if is_denied(r)]
    assert refused == []
    # The object-creating calls under data/ and _manifests/ carry the header themselves.
    for request in under_policy:
        if request.operation in {"PutObject", "CompleteMultipartUpload"}:
            assert request.if_none_match == "*", request


def test_a_plain_overwrite_would_be_refused(s3: Any, sent: list[Request]) -> None:
    s3.put_object(Bucket=BUCKET, Key="data/photos/a.jpg", Body=b"replacement")
    upload_id = s3.create_multipart_upload(Bucket=BUCKET, Key="data/photos/v.mov")["UploadId"]
    etag = s3.upload_part(
        Bucket=BUCKET, Key="data/photos/v.mov", UploadId=upload_id, PartNumber=1, Body=b"x"
    )["ETag"]
    s3.complete_multipart_upload(
        Bucket=BUCKET,
        Key="data/photos/v.mov",
        UploadId=upload_id,
        MultipartUpload={"Parts": [{"PartNumber": 1, "ETag": etag}]},
    )
    by_operation = {r.operation: is_denied(r) for r in sent}
    assert by_operation == {
        "PutObject": True,
        "CreateMultipartUpload": False,
        "UploadPart": False,
        "CompleteMultipartUpload": True,
    }
