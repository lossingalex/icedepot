# SPDX-License-Identifier: Apache-2.0
"""S3 writes and checks: specs/archive-upload. moto and temporary folders only."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from icedepot.core import media, pacing, storage
from tests.s3_checksums import (
    BUCKET,
    REGION,
    ChecksumStore,
    crc_b64,
    emulate_checksums,
    make_bucket,
)

SMALL_PART = storage.MIN_PART_SIZE


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        yield client


@pytest.fixture
def checksums(s3: Any) -> ChecksumStore:
    return emulate_checksums(s3)


def write(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def facts(path: Path) -> dict[str, Any]:
    st = path.stat()
    return {
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "size": st.st_size,
        "mtime_ns": st.st_mtime_ns,
    }


def upload(s3: Any, path: Path, key: str = "data/photos/a.jpg", **extra: Any) -> storage.Uploaded:
    values = facts(path) | extra
    return storage.upload(s3, BUCKET, key, path, batch_id="b1", part_size=SMALL_PART, **values)


def test_crc_text_form() -> None:
    assert storage.crc64nvme_b64(0) == "AAAAAAAAAAA="
    assert storage.crc64nvme_b64(storage.crc64nvme(b"abc")) == crc_b64(b"abc")
    whole = storage.crc64nvme(b"hello world")
    assert storage.crc64nvme(b" world", storage.crc64nvme(b"hello")) == whole


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        (0, storage.PART_SIZE),
        (storage.MAX_PARTS * storage.PART_SIZE, storage.PART_SIZE),
        (storage.MAX_PARTS * storage.PART_SIZE + 1, 65 * storage.MIB),
        (5 * 10**12, 477 * storage.MIB),
    ],
)
def test_part_size(size: int, expected: int) -> None:
    part = storage.part_size_for(size)
    assert part == expected
    assert -(-size // part) <= storage.MAX_PARTS


def test_small_file(tmp_path: Path, s3: Any, checksums: ChecksumStore) -> None:
    path = write(tmp_path / "a.jpg", b"photo bytes")
    sent = upload(s3, path)
    assert sent.crc64nvme == crc_b64(b"photo bytes")
    assert sent.version_id
    head = s3.head_object(Bucket=BUCKET, Key="data/photos/a.jpg")
    assert head["StorageClass"] == "DEEP_ARCHIVE"
    assert head["Metadata"] == {
        "icedepot-sha256": hashlib.sha256(b"photo bytes").hexdigest(),
        "icedepot-mtime": str(path.stat().st_mtime_ns),
        "icedepot-batch": "b1",
        "icedepot-schema": "1",
    }
    stored = storage.head(s3, BUCKET, "data/photos/a.jpg")
    assert stored is not None
    assert (
        storage.differences(
            stored, **{k: facts(path)[k] for k in ("size", "sha256")}, crc64nvme=sent.crc64nvme
        )
        == []
    )


def test_empty_file(tmp_path: Path, s3: Any, checksums: ChecksumStore) -> None:
    path = write(tmp_path / "empty.txt", b"")
    sent = upload(s3, path, key="data/photos/empty.txt")
    assert sent.size == 0
    assert sent.crc64nvme == "AAAAAAAAAAA="
    stored = storage.head(s3, BUCKET, "data/photos/empty.txt")
    assert stored is not None
    assert stored.size == 0


def test_multipart(tmp_path: Path, s3: Any, checksums: ChecksumStore) -> None:
    content = os.urandom(2 * SMALL_PART + 123)
    path = write(tmp_path / "video.mov", content)
    sent = upload(s3, path, key="data/photos/video.mov")
    assert sent.crc64nvme == crc_b64(content)
    stored = storage.head(s3, BUCKET, "data/photos/video.mov")
    assert stored is not None
    assert stored.storage_class == "DEEP_ARCHIVE"
    assert stored.checksum_type == "FULL_OBJECT"
    assert (
        storage.differences(
            stored,
            size=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            crc64nvme=sent.crc64nvme,
        )
        == []
    )
    # Deep Archive objects cannot be read back; a STANDARD copy shows the parts join up.
    upload(s3, path, key="data/photos/copy.mov", storage_class="STANDARD")
    assert s3.get_object(Bucket=BUCKET, Key="data/photos/copy.mov")["Body"].read() == content


def test_changed_before_upload(tmp_path: Path, s3: Any, checksums: ChecksumStore) -> None:
    path = write(tmp_path / "a.jpg", b"before")
    old = facts(path)
    path.write_bytes(b"after!")
    os.utime(path, ns=(old["mtime_ns"], old["mtime_ns"]))  # same size and time, other bytes
    with pytest.raises(storage.FileChanged):
        storage.upload(s3, BUCKET, "data/photos/a.jpg", path, batch_id="b1", **old)
    assert storage.head(s3, BUCKET, "data/photos/a.jpg") is None


def test_changed_size(tmp_path: Path, s3: Any, checksums: ChecksumStore) -> None:
    path = write(tmp_path / "a.jpg", b"before")
    old = facts(path)
    path.write_bytes(b"longer now")
    with pytest.raises(storage.FileChanged):
        storage.upload(s3, BUCKET, "data/photos/a.jpg", path, batch_id="b1", **old)
    assert storage.head(s3, BUCKET, "data/photos/a.jpg") is None


def test_gone_before_upload(tmp_path: Path, s3: Any) -> None:
    path = tmp_path / "gone.jpg"
    with pytest.raises(storage.FileChanged):
        storage.upload(
            s3,
            BUCKET,
            "data/x/gone.jpg",
            path,
            sha256="0" * 64,
            size=1,
            mtime_ns=1,
            batch_id="b1",
        )


def test_changed_during_multipart(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = os.urandom(2 * SMALL_PART)
    path = write(tmp_path / "video.mov", content)
    old = facts(path)
    real_upload_part = s3.upload_part
    calls = 0

    def edit_after_first_part(**kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        answer = real_upload_part(**kwargs)
        if calls == 1:
            with path.open("r+b") as handle:  # same size and time, other bytes
                handle.seek(SMALL_PART)
                handle.write(b"edited")
            os.utime(path, ns=(old["mtime_ns"], old["mtime_ns"]))
        return answer

    monkeypatch.setattr(s3, "upload_part", edit_after_first_part)
    with pytest.raises(storage.FileChanged):
        storage.upload(
            s3, BUCKET, "data/photos/video.mov", path, batch_id="b1", part_size=SMALL_PART, **old
        )
    assert storage.head(s3, BUCKET, "data/photos/video.mov") is None


def test_key_taken_single(tmp_path: Path, s3: Any, checksums: ChecksumStore) -> None:
    s3.put_object(Bucket=BUCKET, Key="data/photos/a.jpg", Body=b"other")
    path = write(tmp_path / "a.jpg", b"mine")
    with pytest.raises(storage.KeyTaken) as raised:
        upload(s3, path)
    assert raised.value.crc64nvme == crc_b64(b"mine")
    body = s3.get_object(Bucket=BUCKET, Key="data/photos/a.jpg")["Body"].read()
    assert body == b"other"


def test_key_taken_multipart(tmp_path: Path, s3: Any, checksums: ChecksumStore) -> None:
    s3.put_object(Bucket=BUCKET, Key="data/photos/v.mov", Body=b"other")
    content = os.urandom(SMALL_PART + 10)
    path = write(tmp_path / "v.mov", content)
    with pytest.raises(storage.KeyTaken) as raised:
        upload(s3, path, key="data/photos/v.mov")
    assert raised.value.crc64nvme == crc_b64(content)
    assert s3.get_object(Bucket=BUCKET, Key="data/photos/v.mov")["Body"].read() == b"other"


def test_bad_digest_is_reported(tmp_path: Path, s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write(tmp_path / "a.jpg", b"photo")

    def refuse(**_: Any) -> Any:
        raise ClientError({"Error": {"Code": "BadDigest"}}, "PutObject")

    monkeypatch.setattr(s3, "put_object", refuse)
    with pytest.raises(storage.StorageError, match="checksum did not match"):
        upload(s3, path)


def test_emulated_s3_refuses_a_wrong_checksum(s3: Any, checksums: ChecksumStore) -> None:
    with pytest.raises(ClientError, match="BadDigest"):
        s3.put_object(Bucket=BUCKET, Key="data/x", Body=b"abc", ChecksumCRC64NVME=crc_b64(b"abd"))


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ("AccessDenied", "may not write"),
        ("ConditionalRequestConflict", "conflicting write"),
        ("SlowDown", "SlowDown"),
    ],
)
def test_other_errors(
    tmp_path: Path, s3: Any, monkeypatch: pytest.MonkeyPatch, code: str, message: str
) -> None:
    path = write(tmp_path / "a.jpg", b"photo")

    def refuse(**_: Any) -> Any:
        raise ClientError({"Error": {"Code": code}}, "PutObject")

    monkeypatch.setattr(s3, "put_object", refuse)
    with pytest.raises(storage.StorageError, match=message):
        upload(s3, path)


def test_multipart_error_is_reported(
    tmp_path: Path, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write(tmp_path / "v.mov", os.urandom(SMALL_PART + 1))

    def refuse(**_: Any) -> Any:
        raise ClientError({"Error": {"Code": "InternalError"}}, "UploadPart")

    monkeypatch.setattr(s3, "upload_part", refuse)
    with pytest.raises(storage.StorageError, match="InternalError"):
        upload(s3, path, key="data/photos/v.mov")


def test_unreadable_file(tmp_path: Path, s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write(tmp_path / "a.jpg", b"photo")
    values = facts(path)

    def deny(*_: Any, **__: Any) -> Any:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "open", deny)
    with pytest.raises(storage.StorageError, match="cannot be read"):
        storage.upload(s3, BUCKET, "data/photos/a.jpg", path, batch_id="b1", **values)


def test_head_missing_and_denied(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    assert storage.head(s3, BUCKET, "data/none") is None

    def deny(**_: Any) -> Any:
        raise ClientError({"Error": {"Code": "403"}}, "HeadObject")

    monkeypatch.setattr(s3, "head_object", deny)
    with pytest.raises(storage.StorageError):
        storage.head(s3, BUCKET, "data/none")


def test_head_standard_object(s3: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key="_manifests/x", Body=b"x")
    stored = storage.head(s3, BUCKET, "_manifests/x")
    assert stored is not None
    assert stored.storage_class == "STANDARD"


def stored(**changes: Any) -> storage.Stored:
    values: dict[str, Any] = {
        "key": "data/a",
        "size": 5,
        "sha256": "aa",
        "crc64nvme": "crc=",
        "checksum_type": "FULL_OBJECT",
        "storage_class": "DEEP_ARCHIVE",
        "version_id": "v1",
    }
    return storage.Stored(**(values | changes))


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, []),
        ({"checksum_type": None}, []),
        ({"size": 6}, ["size is 6 bytes in S3, 5 here"]),
        ({"crc64nvme": "other="}, ["CRC64NVME checksum differs"]),
        ({"crc64nvme": None}, ["S3 reports no CRC64NVME checksum"]),
        ({"checksum_type": "COMPOSITE"}, ["checksum type is COMPOSITE, not FULL_OBJECT"]),
        ({"storage_class": "STANDARD"}, ["storage class is STANDARD, not DEEP_ARCHIVE"]),
        ({"sha256": "bb"}, ["SHA-256 in the object metadata differs"]),
        ({"sha256": None}, ["SHA-256 in the object metadata differs"]),
    ],
)
def test_differences(changes: dict[str, Any], expected: list[str]) -> None:
    assert storage.differences(stored(**changes), size=5, sha256="aa", crc64nvme="crc=") == expected


def test_manifest_round_trip(s3: Any, checksums: ChecksumStore) -> None:
    lines = [
        {"type": "object", "key": "data/p/é.jpg", "size": 3},
        {"type": "alias", "key": "data/p/é.jpg", "rel_path": "copy/é.jpg"},
    ]
    key = storage.put_manifest(s3, BUCKET, "20261217T000000Z-abcdef", lines)
    assert key == "_manifests/20261217T000000Z-abcdef.jsonl.gz"
    answer = s3.get_object(Bucket=BUCKET, Key=key)
    assert answer["ContentType"] == "application/x-ndjson"
    assert answer.get("StorageClass", "STANDARD") == "STANDARD"
    assert storage.read_manifest(answer["Body"].read()) == lines
    assert storage.manifest_bytes(lines) == storage.manifest_bytes(lines)
    with pytest.raises(storage.KeyTaken):
        storage.put_manifest(s3, BUCKET, "20261217T000000Z-abcdef", lines)


def test_manifest_error(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(**_: Any) -> Any:
        raise ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject")

    monkeypatch.setattr(s3, "put_object", refuse)
    with pytest.raises(storage.StorageError):
        storage.put_manifest(s3, BUCKET, "b", [{"type": "object"}])


def test_needs_parts() -> None:
    assert not storage.needs_parts(storage.PART_SIZE)
    assert storage.needs_parts(storage.PART_SIZE + 1)
    assert storage.needs_parts(SMALL_PART + 1, SMALL_PART)


def test_file_crc64nvme(tmp_path: Path) -> None:
    path = write(tmp_path / "big.mov", os.urandom(3 * storage.MIB + 5))
    values = facts(path)
    assert storage.file_crc64nvme(path, **values) == crc_b64(path.read_bytes())
    path.write_bytes(os.urandom(3 * storage.MIB + 5))
    os.utime(path, ns=(values["mtime_ns"], values["mtime_ns"]))
    with pytest.raises(storage.FileChanged):
        storage.file_crc64nvme(path, **values)
    other = facts(path)
    path.write_bytes(b"short")
    with pytest.raises(storage.FileChanged):
        storage.file_crc64nvme(path, **other)
    with pytest.raises(storage.FileChanged):
        storage.file_crc64nvme(tmp_path / "gone", sha256="0", size=1, mtime_ns=1)


def test_head_reads_the_batch(s3: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key="data/x", Body=b"x", Metadata={"icedepot-batch": "b7"})
    found = storage.head(s3, BUCKET, "data/x")
    assert found is not None
    assert found.batch_id == "b7"


# --- Capture date and thumbnails ------------------------------------------------


def test_capture_date_in_the_metadata(tmp_path: Path, s3: Any, checksums: ChecksumStore) -> None:
    path = write(tmp_path / "a.jpg", b"photo bytes")
    upload(s3, path, captured="2019-07-14T16:12:33+07:00")
    head = s3.head_object(Bucket=BUCKET, Key="data/photos/a.jpg")
    assert head["Metadata"]["icedepot-captured"] == "2019-07-14T16:12:33+07:00"


def test_capture_date_in_a_multipart_upload(
    tmp_path: Path, s3: Any, checksums: ChecksumStore
) -> None:
    path = write(tmp_path / "v.mov", os.urandom(SMALL_PART + 1))
    upload(s3, path, key="data/photos/v.mov", captured="2019-07-14T09:12:33Z")
    head = s3.head_object(Bucket=BUCKET, Key="data/photos/v.mov")
    assert head["Metadata"]["icedepot-captured"] == "2019-07-14T09:12:33Z"


def test_no_capture_date_and_non_ascii_dates_are_left_out() -> None:
    assert storage.META_CAPTURED not in storage.metadata("a" * 64, 1, "b1")
    assert storage.META_CAPTURED not in storage.metadata("a" * 64, 1, "b1", "2019-07-14T\u0661")


SHA = "3f9a" + "0" * 60


def test_thumbnail_key() -> None:
    assert storage.thumbnail_key(SHA, "s256") == f"_thumbs/3f/{SHA}/s256.webp"


def test_put_thumbnail(s3: Any, checksums: ChecksumStore) -> None:
    key, size = storage.put_thumbnail(s3, BUCKET, SHA, "s256", b"webp bytes")
    assert (key, size) == (f"_thumbs/3f/{SHA}/s256.webp", 10)
    head = s3.head_object(Bucket=BUCKET, Key=key, ChecksumMode="ENABLED")
    assert head.get("StorageClass", "STANDARD") == "STANDARD"
    assert head["ContentType"] == "image/webp"
    assert head["Metadata"] == {"icedepot-sha256": SHA, "icedepot-schema": "1"}
    assert head["ChecksumCRC64NVME"] == crc_b64(b"webp bytes")


def test_thumbnail_already_there_is_kept(s3: Any, checksums: ChecksumStore) -> None:
    storage.put_thumbnail(s3, BUCKET, SHA, "s256", b"first")
    key, size = storage.put_thumbnail(s3, BUCKET, SHA, "s256", b"second, longer")
    assert size == 5
    assert s3.get_object(Bucket=BUCKET, Key=key)["Body"].read() == b"first"


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject"), "may not write"),
        (ClientError({"Error": {"Code": "SlowDown"}}, "PutObject"), "SlowDown"),
    ],
)
def test_thumbnail_refused(
    s3: Any, monkeypatch: pytest.MonkeyPatch, error: Exception, message: str
) -> None:
    def refuse(**_: Any) -> Any:
        raise error

    monkeypatch.setattr(s3, "put_object", refuse)
    with pytest.raises(storage.StorageError, match=message):
        storage.put_thumbnail(s3, BUCKET, SHA, "s256", b"x")


def test_thumbnail_network_error(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from botocore.exceptions import EndpointConnectionError

    def offline(**_: Any) -> Any:
        raise EndpointConnectionError(endpoint_url="https://s3.amazonaws.com")

    monkeypatch.setattr(s3, "put_object", offline)
    with pytest.raises(storage.StorageError, match="could not be reached"):
        storage.put_thumbnail(s3, BUCKET, SHA, "s256", b"x")


def test_thumbnail_taken_but_not_shown(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def taken(**_: Any) -> Any:
        raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")

    monkeypatch.setattr(s3, "put_object", taken)
    with pytest.raises(storage.StorageError, match="does not show it"):
        storage.put_thumbnail(s3, BUCKET, SHA, "s256", b"x")


def test_paced_uploads_store_the_same_bytes(
    tmp_path: Path, s3: Any, checksums: ChecksumStore
) -> None:
    pacer = pacing.Pacer(10_000)
    small = write(tmp_path / "a.jpg", b"photo bytes")
    sent = upload(s3, small, pacer=pacer)
    assert sent.crc64nvme == crc_b64(b"photo bytes")
    content = os.urandom(2 * SMALL_PART + 123)
    big = write(tmp_path / "video.mov", content)
    sent = upload(s3, big, key="data/photos/copy.mov", storage_class="STANDARD", pacer=pacer)
    assert sent.crc64nvme == crc_b64(content)
    assert s3.get_object(Bucket=BUCKET, Key="data/photos/copy.mov")["Body"].read() == content


def test_pause_waits_between_parts(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Paused after the first part: no other part is sent until it is resumed."""
    pacer = pacing.Pacer()
    parts: list[int] = []
    waits: list[tuple[int, bool]] = []

    def count_part(params: dict[str, Any], **_: Any) -> None:
        parts.append(params["PartNumber"])
        if params["PartNumber"] == 1:
            pacer.pause()

    def wait() -> None:
        waits.append((len(parts), pacer.paused))
        pacer.resume()

    s3.meta.events.register("provide-client-params.s3.UploadPart", count_part)
    monkeypatch.setattr(pacer, "wait", wait)
    content = os.urandom(2 * SMALL_PART + 123)
    path = write(tmp_path / "video.mov", content)
    sent = upload(s3, path, key="data/photos/video.mov", pacer=pacer)
    assert parts == [1, 2, 3]
    # Between parts and before completing, never before the first; paused only once.
    assert waits == [(1, True), (2, False), (3, False)]
    assert sent.crc64nvme == crc_b64(content)


def test_thumbnail_key_check() -> None:
    sha = "3f" * 32
    for variant in media.VARIANTS:
        assert storage.is_thumbnail_key(sha, variant, storage.thumbnail_key(sha, variant))
    assert storage.STORED_VARIANTS == media.VARIANTS
    assert storage.thumbnail_key(sha, "clip480").endswith("/clip480.mp4")
    assert storage.thumbnail_key(sha, "clip480-5s").endswith("/clip480-5s.mp4")
    for variant in ("p512", "p1024", "p1600"):
        assert storage.thumbnail_key(sha, variant).endswith(f"/{variant}.webp")
        assert storage.thumbnail_type(variant) == "image/webp"
    assert storage.thumbnail_type("clip480-5s") == "video/mp4"
    assert not storage.is_thumbnail_key(sha, "p2048", f"_thumbs/3f/{sha}/p2048.webp")
    assert not storage.is_thumbnail_key(sha, "s256", "data/photos/b.jpg")
    assert not storage.is_thumbnail_key(sha, "s256", f"_thumbs/00/{sha}/s256.webp")
    assert not storage.is_thumbnail_key(sha, "s256", f"_thumbs/3f/{sha}/s256.mp4")
    assert not storage.is_thumbnail_key(sha, "clip480", storage.thumbnail_key(sha, "s256"))
    assert not storage.is_thumbnail_key(sha, "big", f"_thumbs/3f/{sha}/big.webp")
    assert not storage.is_thumbnail_key("../" * 4, "s256", storage.thumbnail_key("../" * 4, "s256"))
    assert not storage.is_thumbnail_key("", "s256", "_thumbs///s256.webp")
