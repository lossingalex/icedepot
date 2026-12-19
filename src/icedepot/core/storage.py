# SPDX-License-Identifier: Apache-2.0
"""Writes to the archive bucket and checks of what S3 stored (SPEC 5.1 steps 6 and 7, and 7).

Every write is conditional on no object existing at the key (``IfNoneMatch="*"``), so S3 itself
refuses to overwrite an archived object (safety rule 3). Uploads carry a full-object CRC64NVME
checksum that S3 checks on arrival. The file is read once, here, and its SHA-256 is computed from
the same bytes that are sent: when it differs from the hash of the scan, the upload is not
finished and nothing is stored. Local files are only read (safety rule 2).
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from awscrt import checksums
from botocore.exceptions import BotoCoreError, ClientError

from icedepot.core import local_paths, pacing

MIB = 1024 * 1024
PART_SIZE = 64 * MIB
MIN_PART_SIZE = 5 * MIB  # S3's smallest part, except the last one
MAX_PARTS = 10_000
DEEP_ARCHIVE = "DEEP_ARCHIVE"
STANDARD = "STANDARD"
FULL_OBJECT = "FULL_OBJECT"
LAYOUT_VERSION = "1"
MANIFEST_PREFIX = "_manifests/"
THUMBS_PREFIX = "_thumbs/"
WEBP = "image/webp"
MP4 = "video/mp4"
# The variants stored as MP4 clips (``media.CLIPS``); every other variant is a WebP picture.
CLIP_VARIANTS = frozenset({"clip480", "clip480-5s"})

META_SHA256 = "icedepot-sha256"
META_MTIME = "icedepot-mtime"
META_BATCH = "icedepot-batch"
META_SCHEMA = "icedepot-schema"
META_CAPTURED = "icedepot-captured"

_KEY_TAKEN_CODES = frozenset({"PreconditionFailed", "412"})
_NOT_FOUND_CODES = frozenset({"404", "NoSuchKey", "NotFound"})


class StorageError(Exception):
    """An upload or a check could not be done. The message says why, in plain words."""


class FileChanged(StorageError):
    """The file is not the one that was hashed: nothing was stored."""


class KeyTaken(StorageError):
    """S3 refused the write because an object already exists at the key.

    Carries the checksums of the bytes that were read, so the caller can compare them with
    the object found there.
    """

    def __init__(self, key: str, crc64nvme: str) -> None:
        super().__init__(f"{key} already exists in the archive; it was not overwritten.")
        self.key = key
        self.crc64nvme = crc64nvme


@dataclass(frozen=True)
class Uploaded:
    """What was sent and what S3 answered."""

    key: str
    size: int
    sha256: str
    crc64nvme: str
    version_id: str | None


@dataclass(frozen=True)
class Stored:
    """An object's details as S3 reports them (HeadObject)."""

    key: str
    size: int
    sha256: str | None
    crc64nvme: str | None
    checksum_type: str | None
    storage_class: str
    version_id: str | None
    batch_id: str | None = None
    mtime: str | None = None
    captured: str | None = None


def crc64nvme_b64(value: int) -> str:
    """S3's text form of a CRC64NVME: base64 of its 8 big-endian bytes."""
    return base64.b64encode(value.to_bytes(8, "big")).decode("ascii")


def crc64nvme(data: bytes, previous: int = 0) -> int:
    return int(checksums.crc64nvme(data, previous))


def part_size_for(size: int, minimum: int = PART_SIZE) -> int:
    """64 MiB, or the smallest whole number of MiB that keeps the file within 10,000 parts."""
    needed = -(-size // MAX_PARTS)  # ceiling division
    needed_mib = -(-needed // MIB) * MIB
    return max(minimum, needed_mib)


def metadata(
    sha256: str, mtime_ns: int, batch_id: str, captured: str | None = None
) -> dict[str, str]:
    values = {
        META_SHA256: sha256,
        META_MTIME: str(mtime_ns),
        META_BATCH: batch_id,
        META_SCHEMA: LAYOUT_VERSION,
    }
    if captured and captured.isascii():
        values[META_CAPTURED] = captured
    return values


def _code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", ""))


def _explain(error: ClientError | BotoCoreError) -> str:
    if isinstance(error, BotoCoreError):
        return f"AWS could not be reached or answered in an unexpected way ({type(error).__name__})"
    code = _code(error)
    if code == "BadDigest":
        return "S3 refused the upload: the checksum did not match the bytes it received"
    if code in ("AccessDenied", "403"):
        return "S3 refused the upload: the IceDepot role may not write there (AccessDenied)"
    if code in ("ConditionalRequestConflict", "409"):
        return "S3 reported a conflicting write at the same time; try again"
    return f"S3 refused the request ({code or 'unknown error'})"


def _same_file(handle: BinaryIO, path: Path, size: int, mtime_ns: int) -> bool:
    """True if the open file and the path still have the size and time read at hashing."""
    opened = os.fstat(handle.fileno())
    named = os.stat(path, follow_symlinks=False)
    return all((st.st_size, st.st_mtime_ns) == (size, mtime_ns) for st in (opened, named))


def upload(
    s3: Any,
    bucket: str,
    key: str,
    path: Path,
    *,
    sha256: str,
    size: int,
    mtime_ns: int,
    batch_id: str,
    part_size: int = PART_SIZE,
    storage_class: str = DEEP_ARCHIVE,
    captured: str | None = None,
    pacer: pacing.Pacer | None = None,
) -> Uploaded:
    """Upload one file, never overwriting. Raises FileChanged, KeyTaken or StorageError.

    ``sha256``, ``size`` and ``mtime_ns`` are the values from hashing: the upload is finished
    only if the bytes sent have that SHA-256 and the file still has that size and time.
    ``captured`` is the file's own capture date, kept in ``icedepot-captured``.
    With a ``pacer``, request bodies are sent at its speed limit, and a large file waits
    while it is paused before each part, so no request is left half sent.
    """
    part = part_size_for(size, part_size)
    meta = metadata(sha256, mtime_ns, batch_id, captured)
    try:
        with path.open("rb") as handle:
            if not _same_file(handle, path, size, mtime_ns):
                raise FileChanged(f"{path.name} changed since it was hashed; nothing was stored.")
            if size <= part:
                return _put(
                    s3,
                    bucket,
                    key,
                    handle,
                    path,
                    sha256,
                    size,
                    mtime_ns,
                    meta,
                    storage_class,
                    pacer,
                )
            return _multipart(
                s3,
                bucket,
                key,
                handle,
                path,
                sha256,
                size,
                mtime_ns,
                meta,
                storage_class,
                part,
                pacer,
            )
    except FileNotFoundError:
        raise FileChanged(f"{path.name} is no longer there; nothing was stored.") from None
    except OSError as error:
        raise StorageError(
            f"{path.name} cannot be read: {local_paths.read_problem(error)}; nothing was stored."
        ) from None


def _body(data: bytes, pacer: pacing.Pacer | None) -> bytes | pacing.PacedBody:
    """The request body: the bytes, paced when a speed limit may apply."""
    return data if pacer is None else pacing.PacedBody(data, pacer)


def _put(
    s3: Any,
    bucket: str,
    key: str,
    handle: BinaryIO,
    path: Path,
    sha256: str,
    size: int,
    mtime_ns: int,
    meta: dict[str, str],
    storage_class: str,
    pacer: pacing.Pacer | None = None,
) -> Uploaded:
    data = handle.read(size + 1)
    if (
        len(data) != size
        or hashlib.sha256(data).hexdigest() != sha256
        or not _same_file(handle, path, size, mtime_ns)
    ):
        raise FileChanged(f"{path.name} changed since it was hashed; nothing was stored.")
    crc = crc64nvme_b64(crc64nvme(data))
    try:
        answer = s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=_body(data, pacer),
            StorageClass=storage_class,
            Metadata=meta,
            ChecksumCRC64NVME=crc,
            IfNoneMatch="*",
        )
    except ClientError as error:
        if _code(error) in _KEY_TAKEN_CODES:
            raise KeyTaken(key, crc) from None
        raise StorageError(_explain(error)) from None
    except BotoCoreError as error:
        raise StorageError(_explain(error)) from None
    return Uploaded(key, size, sha256, crc, answer.get("VersionId"))


def _multipart(
    s3: Any,
    bucket: str,
    key: str,
    handle: BinaryIO,
    path: Path,
    sha256: str,
    size: int,
    mtime_ns: int,
    meta: dict[str, str],
    storage_class: str,
    part_size: int,
    pacer: pacing.Pacer | None = None,
) -> Uploaded:
    """Upload in parts; complete only if the bytes sent are the hashed ones.

    An upload that is not completed is left to the bucket's lifecycle rule, which removes
    unfinished uploads after 7 days (IceDepotUser may not abort uploads).
    """
    try:
        upload_id = s3.create_multipart_upload(
            Bucket=bucket,
            Key=key,
            StorageClass=storage_class,
            Metadata=meta,
            ChecksumAlgorithm="CRC64NVME",
            ChecksumType=FULL_OBJECT,
        )["UploadId"]
        digest = hashlib.sha256()
        full = 0
        sent = 0
        parts: list[dict[str, Any]] = []
        while True:
            if pacer is not None and parts:
                pacer.wait()  # paused between parts: the upload stays open until resumed
            data = handle.read(part_size)
            if not data:
                break
            sent += len(data)
            if sent > size:
                raise FileChanged(f"{path.name} grew since it was hashed; nothing was stored.")
            digest.update(data)
            full = crc64nvme(data, full)
            part_crc = crc64nvme_b64(crc64nvme(data))
            number = len(parts) + 1
            answer = s3.upload_part(
                Bucket=bucket,
                Key=key,
                UploadId=upload_id,
                PartNumber=number,
                Body=_body(data, pacer),
                ChecksumCRC64NVME=part_crc,
            )
            parts.append(
                {"PartNumber": number, "ETag": answer["ETag"], "ChecksumCRC64NVME": part_crc}
            )
        if (
            sent != size
            or digest.hexdigest() != sha256
            or not _same_file(handle, path, size, mtime_ns)
        ):
            raise FileChanged(f"{path.name} changed since it was hashed; nothing was stored.")
        crc = crc64nvme_b64(full)
        try:
            answer = s3.complete_multipart_upload(
                Bucket=bucket,
                Key=key,
                UploadId=upload_id,
                MultipartUpload={"Parts": parts},
                ChecksumCRC64NVME=crc,
                ChecksumType=FULL_OBJECT,
                MpuObjectSize=size,
                IfNoneMatch="*",
            )
        except ClientError as error:
            if _code(error) in _KEY_TAKEN_CODES:
                raise KeyTaken(key, crc) from None
            raise
    except ClientError as error:
        raise StorageError(_explain(error)) from None
    except BotoCoreError as error:
        raise StorageError(_explain(error)) from None
    return Uploaded(key, size, sha256, crc, answer.get("VersionId"))


def head(s3: Any, bucket: str, key: str) -> Stored | None:
    """The object's details, or None if there is no object at the key."""
    try:
        answer = s3.head_object(Bucket=bucket, Key=key, ChecksumMode="ENABLED")
    except ClientError as error:
        if _code(error) in _NOT_FOUND_CODES:
            return None
        raise StorageError(_explain(error)) from None
    except BotoCoreError as error:
        raise StorageError(_explain(error)) from None
    meta = {str(k).lower(): str(v) for k, v in (answer.get("Metadata") or {}).items()}
    return Stored(
        key=key,
        size=int(answer.get("ContentLength", -1)),
        sha256=meta.get(META_SHA256),
        crc64nvme=answer.get("ChecksumCRC64NVME"),
        checksum_type=answer.get("ChecksumType"),
        # S3 leaves StorageClass out for STANDARD objects.
        storage_class=str(answer.get("StorageClass") or STANDARD),
        version_id=answer.get("VersionId"),
        batch_id=meta.get(META_BATCH),
        mtime=meta.get(META_MTIME),
        captured=meta.get(META_CAPTURED),
    )


def needs_parts(size: int, part_size: int = PART_SIZE) -> bool:
    """True when the file goes up as a multipart upload."""
    return size > part_size_for(size, part_size)


def file_crc64nvme(path: Path, *, sha256: str, size: int, mtime_ns: int) -> str:
    """CRC64NVME of the file, read locally, after checking it is still the hashed file.

    Used when the object is already in S3, to check it without sending the file again.
    Raises FileChanged or StorageError.
    """
    try:
        with path.open("rb") as handle:
            if not _same_file(handle, path, size, mtime_ns):
                raise FileChanged(f"{path.name} changed since it was hashed.")
            digest = hashlib.sha256()
            crc = 0
            read = 0
            while data := handle.read(MIB):
                read += len(data)
                digest.update(data)
                crc = crc64nvme(data, crc)
            if (
                read != size
                or digest.hexdigest() != sha256
                or not _same_file(handle, path, size, mtime_ns)
            ):
                raise FileChanged(f"{path.name} changed since it was hashed.")
    except FileNotFoundError:
        raise FileChanged(f"{path.name} is no longer there.") from None
    except OSError as error:
        raise StorageError(
            f"{path.name} cannot be read: {local_paths.read_problem(error)}."
        ) from None
    return crc64nvme_b64(crc)


def differences(
    stored: Stored, *, size: int, sha256: str, crc64nvme: str, storage_class: str = DEEP_ARCHIVE
) -> list[str]:
    """What differs between the object S3 holds and the local file. Empty when all match."""
    found: list[str] = []
    if stored.size != size:
        found.append(f"size is {stored.size} bytes in S3, {size} here")
    if stored.crc64nvme != crc64nvme:
        found.append(
            "CRC64NVME checksum differs" if stored.crc64nvme else "S3 reports no CRC64NVME checksum"
        )
    if stored.checksum_type is not None and stored.checksum_type != FULL_OBJECT:
        found.append(f"checksum type is {stored.checksum_type}, not {FULL_OBJECT}")
    if stored.storage_class != storage_class:
        found.append(f"storage class is {stored.storage_class}, not {storage_class}")
    if stored.sha256 != sha256:
        found.append("SHA-256 in the object metadata differs")
    return found


def manifest_key(batch_id: str) -> str:
    return f"{MANIFEST_PREFIX}{batch_id}.jsonl.gz"


def gzip_bytes(data: bytes) -> bytes:
    """gzip with mtime=0, so the same input always gives the same bytes."""
    return gzip.compress(data, mtime=0)


def manifest_bytes(lines: Iterable[Mapping[str, object]]) -> bytes:
    text = "".join(json.dumps(line, ensure_ascii=False, sort_keys=True) + "\n" for line in lines)
    return gzip_bytes(text.encode("utf-8"))


def read_manifest(data: bytes) -> list[dict[str, Any]]:
    return [json.loads(line) for line in gzip.decompress(data).decode("utf-8").splitlines()]


def put_manifest(s3: Any, bucket: str, batch_id: str, lines: Iterable[Mapping[str, object]]) -> str:
    """Write the batch manifest in STANDARD, never overwriting. Returns its key."""
    key = manifest_key(batch_id)
    data = manifest_bytes(lines)
    try:
        s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=data,
            StorageClass=STANDARD,
            ContentType="application/x-ndjson",
            Metadata={META_BATCH: batch_id, META_SCHEMA: LAYOUT_VERSION},
            ChecksumCRC64NVME=crc64nvme_b64(crc64nvme(data)),
            IfNoneMatch="*",
        )
    except ClientError as error:
        if _code(error) in _KEY_TAKEN_CODES:
            raise KeyTaken(key, crc64nvme_b64(crc64nvme(data))) from None
        raise StorageError(_explain(error)) from None
    except BotoCoreError as error:
        raise StorageError(_explain(error)) from None
    return key


def thumbnail_extension(variant: str) -> str:
    """``mp4`` for the preview clip, ``webp`` for every picture variant."""
    return "mp4" if variant in CLIP_VARIANTS else "webp"


def thumbnail_type(variant: str) -> str:
    """The content type a variant is stored and served with."""
    return MP4 if variant in CLIP_VARIANTS else WEBP


def thumbnail_key(sha256: str, variant: str) -> str:
    """``_thumbs/<sha[0:2]>/<sha>/<variant>.<ext>``: shared by every file with that content."""
    return f"{thumbnail_folder(sha256)}{variant}.{thumbnail_extension(variant)}"


# Every variant IceDepot stores under _thumbs/ (media.VARIANTS; a test keeps the two in step).
STORED_VARIANTS = ("s256", "poster", "p1600", "p1024", "p512", "clip480", "clip480-5s")


def thumbnail_folder(sha256: str) -> str:
    """``_thumbs/<sha[0:2]>/<sha>/``: the folder of a content's thumbnails and previews."""
    return f"{THUMBS_PREFIX}{sha256[:2]}/{sha256}/"


def is_thumbnail_key(sha256: str, variant: str, key: str) -> bool:
    """Whether ``key`` is the standard key of ``variant`` for content ``sha256``.

    A catalog row can come from the bucket (a snapshot or a manifest), so a key is trusted
    only when it is exactly the one IceDepot would write for that content and variant.
    """
    return (
        variant in STORED_VARIANTS
        and len(sha256) == 64
        and all(char in "0123456789abcdef" for char in sha256)
        and key == thumbnail_key(sha256, variant)
    )


def put_thumbnail(s3: Any, bucket: str, sha256: str, variant: str, data: bytes) -> tuple[str, int]:
    """Store one thumbnail in STANDARD, never overwriting. Returns its key and size.

    When the key is taken, the object there is kept and its size returned: the key is the
    original's SHA-256, so it shows the same picture. Raises StorageError otherwise.
    """
    key = thumbnail_key(sha256, variant)
    crc = crc64nvme_b64(crc64nvme(data))
    try:
        s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=data,
            StorageClass=STANDARD,
            ContentType=thumbnail_type(variant),
            Metadata={META_SHA256: sha256, META_SCHEMA: LAYOUT_VERSION},
            ChecksumCRC64NVME=crc,
            IfNoneMatch="*",
        )
    except ClientError as error:
        if _code(error) not in _KEY_TAKEN_CODES:
            raise StorageError(_explain(error).replace("the upload", "the thumbnail")) from None
        found = head(s3, bucket, key)
        if found is None:
            raise StorageError(f"S3 reported {key} as taken but does not show it") from None
        return key, found.size
    except BotoCoreError as error:
        raise StorageError(_explain(error)) from None
    return key, len(data)
