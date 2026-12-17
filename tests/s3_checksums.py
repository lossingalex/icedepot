# SPDX-License-Identifier: Apache-2.0
"""S3 behaviour that moto lacks, added around a moto S3 client for tests.

moto 5.2 neither stores nor checks the CRC64NVME checksum of a single PutObject, while real S3
refuses a wrong one with BadDigest and returns the stored one from HeadObject. This helper does
the same through botocore events, so the upload and verify code is tested as it runs on S3.
The real-bucket test covers S3 itself.
"""

from __future__ import annotations

import base64
from typing import Any

from awscrt import checksums
from botocore.exceptions import ClientError

ACCOUNT = "123456789012"
REGION = "us-east-1"
BUCKET = f"icedepot-{ACCOUNT}-{REGION}"


def crc_b64(data: bytes) -> str:
    return base64.b64encode(checksums.crc64nvme(data).to_bytes(8, "big")).decode("ascii")


class ChecksumStore:
    """CRC64NVME values S3 would hold, by key. Tests may change one to fake a mismatch."""

    def __init__(self) -> None:
        self.by_key: dict[str, str] = {}


def emulate_checksums(target: Any) -> ChecksumStore:
    """Add the behaviour to an S3 client, or to every client of a boto3 session."""
    store = ChecksumStore()

    def check_put(params: dict[str, Any], context: dict[str, Any], **_: Any) -> None:
        sent = params.get("ChecksumCRC64NVME")
        body = params.get("Body", b"")
        if sent is not None and isinstance(body, bytes) and crc_b64(body) != sent:
            raise ClientError(
                {"Error": {"Code": "BadDigest", "Message": "checksum mismatch"}}, "PutObject"
            )
        context["icedepot_key"] = params.get("Key")
        context["icedepot_crc"] = sent

    def keep_put(http_response: Any, context: dict[str, Any], **_: Any) -> None:
        if http_response.status_code < 300 and context.get("icedepot_crc"):
            store.by_key[context["icedepot_key"]] = context["icedepot_crc"]

    def remember_head(params: dict[str, Any], context: dict[str, Any], **_: Any) -> None:
        context["icedepot_key"] = params.get("Key")
        context["icedepot_checksum_mode"] = params.get("ChecksumMode")

    def answer_head(parsed: dict[str, Any], context: dict[str, Any], **_: Any) -> None:
        key = context.get("icedepot_key")
        if context.get("icedepot_checksum_mode") != "ENABLED" or key not in store.by_key:
            return
        parsed["ChecksumCRC64NVME"] = store.by_key[key]
        parsed["ChecksumType"] = "FULL_OBJECT"

    events = target.events if hasattr(target, "events") else target.meta.events
    events.register("provide-client-params.s3.PutObject", check_put)
    events.register("after-call.s3.PutObject", keep_put)
    events.register("provide-client-params.s3.HeadObject", remember_head)
    events.register("after-call.s3.HeadObject", answer_head)
    return store


def make_bucket(s3: Any, bucket: str = BUCKET) -> None:
    """A bucket set up like the setup stack's: versioning on."""
    s3.create_bucket(Bucket=bucket)
    s3.put_bucket_versioning(Bucket=bucket, VersioningConfiguration={"Status": "Enabled"})
