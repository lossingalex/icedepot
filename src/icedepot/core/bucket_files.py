# SPDX-License-Identifier: Apache-2.0
"""The two files at the bucket root: ``README.txt`` and ``icedepot.json`` (SPEC 7 and 8.1).

This is the only code that may replace an object. It replaces only these two keys, and only
the exact version it read (``IfMatch`` on its ETag), so a write made meanwhile by another
computer is never lost. The bucket's versioning keeps the replaced version (safety rule 3:
nothing under ``data/`` is ever written here).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from icedepot.core import storage

README_KEY = "README.txt"
MARKER_KEY = "icedepot.json"
ROOT_KEYS = frozenset({README_KEY, MARKER_KEY})

_CONFLICT_CODES = frozenset(
    {"PreconditionFailed", "412", "ConditionalRequestConflict", "409", "NoSuchKey", "404"}
)
_NOT_FOUND_CODES = frozenset({"NoSuchKey", "404", "NotFound"})


class BucketFileError(Exception):
    """A root file could not be read or written. The message says why."""


class Conflict(BucketFileError):
    """The file changed since it was read (or appeared or went away): read it again."""


@dataclass(frozen=True)
class RootFile:
    """A root file as read: its bytes, ETag and lower-case metadata."""

    key: str
    body: bytes
    etag: str
    metadata: dict[str, str] = field(default_factory=dict)


def _check_key(key: str) -> None:
    if key not in ROOT_KEYS:
        raise BucketFileError(f"{key} is not a bucket root file; it was not written.")


def _explain(error: ClientError | BotoCoreError, what: str) -> str:
    if isinstance(error, BotoCoreError):
        return f"AWS could not be reached or answered in an unexpected way ({type(error).__name__})"
    code = str(error.response.get("Error", {}).get("Code", ""))
    if code in ("AccessDenied", "403"):
        return f"S3 refused to {what} (AccessDenied)"
    return f"S3 refused to {what} ({code or 'unknown error'})"


def read(s3: Any, bucket: str, key: str, max_bytes: int = 1_000_000) -> RootFile | None:
    """The file with its ETag, or None when there is none."""
    _check_key(key)
    try:
        answer = s3.get_object(Bucket=bucket, Key=key)
        body = answer["Body"].read(max_bytes + 1)
    except ClientError as error:
        if str(error.response.get("Error", {}).get("Code", "")) in _NOT_FOUND_CODES:
            return None
        raise BucketFileError(_explain(error, f"read {key}")) from None
    except BotoCoreError as error:
        raise BucketFileError(_explain(error, f"read {key}")) from None
    if len(body) > max_bytes:
        raise BucketFileError(f"{key} is larger than {max_bytes} bytes.")
    metadata = {str(k).lower(): str(v) for k, v in (answer.get("Metadata") or {}).items()}
    return RootFile(key, body, str(answer["ETag"]), metadata)


def write(
    s3: Any,
    bucket: str,
    key: str,
    body: bytes,
    *,
    content_type: str,
    metadata: dict[str, str],
    replacing: str | None,
) -> str:
    """Write the file and return its new ETag.

    ``replacing`` is the ETag read: the file is replaced only if it is still that version.
    ``None`` writes it only if there is no file yet. Raises Conflict when either condition
    fails, BucketFileError otherwise.
    """
    _check_key(key)
    common: dict[str, Any] = {
        "Bucket": bucket,
        "Key": key,
        "Body": body,
        "StorageClass": storage.STANDARD,
        "ContentType": content_type,
        "Metadata": metadata,
        "ChecksumCRC64NVME": storage.crc64nvme_b64(storage.crc64nvme(body)),
    }
    try:
        if replacing is None:
            answer = s3.put_object(**common, IfNoneMatch="*")
        else:
            answer = s3.put_object(**common, IfMatch=replacing)
    except ClientError as error:
        if str(error.response.get("Error", {}).get("Code", "")) in _CONFLICT_CODES:
            raise Conflict(f"{key} changed in the bucket while IceDepot was writing it.") from None
        raise BucketFileError(_explain(error, f"write {key}")) from None
    except BotoCoreError as error:
        raise BucketFileError(_explain(error, f"write {key}")) from None
    return str(answer.get("ETag", ""))
