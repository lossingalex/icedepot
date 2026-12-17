# SPDX-License-Identifier: Apache-2.0
"""Carrying out an archive plan: specs/archive-upload. moto and temporary folders only."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from icedepot.core import archive, catalog, plan, scanner, storage
from icedepot.core.archive import Outcome
from tests.s3_checksums import BUCKET, REGION, ChecksumStore, emulate_checksums, make_bucket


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
def cat(tmp_path: Path) -> Iterator[catalog.Catalog]:
    with catalog.open_catalog(tmp_path / "app") as opened:
        yield opened


def write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def make_plan(folder: Path, cat: catalog.Catalog, collection: str = "photos") -> plan.ArchivePlan:
    hashes = scanner.hash_files(scanner.scan(folder))
    return plan.build_plan(hashes, collection, cat)


def run(
    folder: Path, s3: Any, cat: catalog.Catalog, **extra: Any
) -> tuple[plan.ArchivePlan, archive.ArchiveResult]:
    archive_plan = make_plan(folder, cat)
    result = archive.carry_out(
        archive_plan, s3, BUCKET, cat, source=folder, part_size=storage.MIN_PART_SIZE, **extra
    )
    return archive_plan, result


def snapshot(folder: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(path.relative_to(folder)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def manifest(s3: Any, result: archive.ArchiveResult) -> list[dict[str, Any]]:
    assert result.manifest_key is not None
    body = s3.get_object(Bucket=BUCKET, Key=result.manifest_key)["Body"].read()
    return storage.read_manifest(body)


def test_batch_id() -> None:
    moment = datetime(2026, 12, 17, 6, 42, 9, tzinfo=UTC)
    batch_id = archive.new_batch_id(moment)
    assert batch_id.startswith("20261217T064209Z-")
    assert len(batch_id) == len("20261217T064209Z-") + 6
    assert archive.new_batch_id(moment) != batch_id


def test_first_archive(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"0123456789")
    write(folder / "Koh Samui" / "IMG_4821.HEIC", b"abcdefghij")
    write(folder / "big.mov", os.urandom(storage.MIN_PART_SIZE + 10))
    write(folder / "copy" / "a.jpg", b"0123456789")
    before = snapshot(folder)
    seen: list[archive.FileResult] = []

    _, result = run(folder, s3, cat, progress=seen.append)

    assert result.ok
    assert [r.outcome for r in seen] == [r.outcome for r in result.results]
    assert {r.rel_path for r in result.archived} == {"a.jpg", "Koh Samui/IMG_4821.HEIC", "big.mov"}
    assert [r.rel_path for r in result.with_outcome(Outcome.ALIAS)] == ["copy/a.jpg"]
    head = s3.head_object(Bucket=BUCKET, Key="data/photos/Koh Samui/IMG_4821.HEIC")
    assert head["StorageClass"] == "DEEP_ARCHIVE"
    assert head["Metadata"]["icedepot-batch"] == result.batch_id
    # Catalog: verified objects, the alias and the finished batch.
    obj = cat.object_by_key("data/photos/a.jpg")
    assert obj is not None
    assert obj.status == catalog.STATUS_VERIFIED
    assert obj.batch_id == result.batch_id
    assert [o.key for o in cat.objects_at_path("photos", "copy/a.jpg")] == ["data/photos/a.jpg"]
    assert result.batch_id is not None
    batch = cat.batch(result.batch_id)
    assert batch is not None
    assert batch.finished_at is not None
    assert batch.files == 3
    assert batch.bytes == 20 + storage.MIN_PART_SIZE + 10
    assert batch.bucket == BUCKET
    copy_mtime = (folder / "copy" / "a.jpg").stat().st_mtime_ns
    assert [r.mtime_ns for r in cat.records_at_path("photos", "copy/a.jpg")] == [copy_mtime]
    # Manifest: one line per object and per alias.
    lines = manifest(s3, result)
    assert sorted((line["type"], line["rel_path"]) for line in lines) == [
        ("alias", "copy/a.jpg"),
        ("object", "Koh Samui/IMG_4821.HEIC"),
        ("object", "a.jpg"),
        ("object", "big.mov"),
    ]
    alias = next(line for line in lines if line["type"] == "alias")
    assert alias["key"] == "data/photos/a.jpg"
    assert alias["mtime_ns"] == copy_mtime
    first = next(line for line in lines if line["rel_path"] == "a.jpg")
    assert first["sha256"] == hashlib.sha256(b"0123456789").hexdigest()
    assert first["storage_class"] == "DEEP_ARCHIVE"
    assert first["version_id"]
    # Local files are only read.
    assert snapshot(folder) == before


def test_second_run_does_nothing(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"one")
    run(folder, s3, cat)
    archive_plan, result = run(folder, s3, cat)
    assert archive_plan.count(plan.Action.ALREADY_ARCHIVED) == 1
    assert result.batch_id is None
    assert result.results == []


def test_duplicate_of_archive_becomes_alias(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    first = tmp_path / "photos"
    write(first / "a.jpg", b"same")
    run(first, s3, cat)
    write(first / "later" / "b.jpg", b"same")
    _, result = run(first, s3, cat)
    assert [(r.rel_path, r.outcome) for r in result.results] == [("later/b.jpg", Outcome.ALIAS)]
    assert [line["type"] for line in manifest(s3, result)] == ["alias"]
    # A path already recorded is not recorded twice.
    obj = cat.object_by_key("data/photos/a.jpg")
    assert obj is not None
    assert cat.has_alias(obj.id, "photos", "later/b.jpg")


def test_alias_recorded_once(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"same")
    run(folder, s3, cat)
    obj = cat.object_by_key("data/photos/a.jpg")
    assert obj is not None
    cat.add_alias(obj.id, "photos", "b.jpg")
    write(folder / "b.jpg", b"same")
    archive_plan = make_plan(folder, cat)
    # b.jpg is now already archived through its alias; force the alias path directly.
    entry = plan.PlanEntry(
        archive_plan.entries[1].file, plan.Action.DUPLICATE_OF_ARCHIVE, obj.key, object_id=obj.id
    )
    forced = plan.ArchivePlan("photos", [entry])
    result = archive.carry_out(forced, s3, BUCKET, cat, source=folder)
    assert [r.outcome for r in result.results] == [Outcome.ALIAS]
    assert result.manifest_key is None


def test_changed_file_leaves_no_record(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"before")
    write(folder / "b.jpg", b"stable")
    write(folder / "copy-of-a.jpg", b"before")
    archive_plan = make_plan(folder, cat)
    write(folder / "a.jpg", b"edited and longer")
    result = archive.carry_out(archive_plan, s3, BUCKET, cat, source=folder)
    outcomes = {r.rel_path: r.outcome for r in result.results}
    assert outcomes == {
        "a.jpg": Outcome.CHANGED,
        "b.jpg": Outcome.UPLOADED,
        "copy-of-a.jpg": Outcome.FAILED,
    }
    assert not result.ok
    assert cat.object_by_key("data/photos/a.jpg") is None
    assert storage.head(s3, BUCKET, "data/photos/a.jpg") is None
    # Next time, a.jpg goes to its own key, not a " (2)" key.
    again = make_plan(folder, cat)
    entry = next(e for e in again.entries if e.rel_path == "a.jpg")
    assert (entry.action, entry.key) == (plan.Action.UPLOAD, "data/photos/a.jpg")


def test_earlier_run_stopped_before_the_catalog(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"content")
    write(folder / "big.mov", os.urandom(storage.MIN_PART_SIZE + 3))
    archive_plan = make_plan(folder, cat)
    for entry in archive_plan.entries:  # stored by a run that stopped before its catalog write
        storage.upload(
            s3,
            BUCKET,
            entry.key,
            entry.file.file.path,
            sha256=entry.file.sha256,
            size=entry.file.size,
            mtime_ns=entry.file.mtime_ns,
            batch_id="old",
            part_size=storage.MIN_PART_SIZE,
        )
    versions = {
        key: s3.head_object(Bucket=BUCKET, Key=key)["VersionId"]
        for key in ("data/photos/a.jpg", "data/photos/big.mov")
    }
    started: list[str] = []
    real_create = s3.create_multipart_upload

    def create(**kwargs: Any) -> Any:
        started.append(kwargs["Key"])
        return real_create(**kwargs)

    s3.create_multipart_upload = create
    result = archive.carry_out(
        archive_plan, s3, BUCKET, cat, source=folder, part_size=storage.MIN_PART_SIZE
    )
    assert [r.outcome for r in result.results] == [Outcome.FOUND, Outcome.FOUND]
    # The large file was looked up first, not sent again.
    assert started == []
    lines = manifest(s3, result)
    assert {line["uploaded_in_batch"] for line in lines} == {"old"}
    assert {line["batch_id"] for line in lines} == {result.batch_id}
    for key, version in versions.items():
        assert s3.head_object(Bucket=BUCKET, Key=key)["VersionId"] == version
        obj = cat.object_by_key(key)
        assert obj is not None
        assert obj.status == catalog.STATUS_VERIFIED


def test_unfinished_row_is_reused(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"content")
    item = make_plan(folder, cat).entries[0].file
    old = cat.add_object(
        key="data/photos/a.jpg",
        collection="photos",
        rel_path="a.jpg",
        size=item.size,
        sha256=item.sha256,
        mtime_ns=1,
        status=catalog.STATUS_UPLOADING,
    )
    _, result = run(folder, s3, cat)
    assert [r.outcome for r in result.results] == [Outcome.UPLOADED]
    obj = cat.object_by_key("data/photos/a.jpg")
    assert obj is not None
    assert (obj.id, obj.status, obj.mtime_ns) == (old.id, catalog.STATUS_VERIFIED, item.mtime_ns)
    assert cat.object_count() == 1


def test_key_taken_by_other_content(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    s3.put_object(Bucket=BUCKET, Key="data/photos/a.jpg", Body=b"someone else")
    s3.put_object(Bucket=BUCKET, Key="data/photos/a (2).jpg", Body=b"also else")
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"mine")
    _, result = run(folder, s3, cat)
    [done] = result.results
    assert (done.outcome, done.key, done.renamed) == (
        Outcome.UPLOADED,
        "data/photos/a (3).jpg",
        True,
    )
    assert result.renamed == [done]
    assert s3.get_object(Bucket=BUCKET, Key="data/photos/a.jpg")["Body"].read() == b"someone else"
    obj = cat.object_by_key("data/photos/a (3).jpg")
    assert obj is not None
    assert obj.rel_path == "a.jpg"


def test_renamed_key_too_long(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(plan, "MAX_KEY_BYTES", len("data/photos/a.jpg"))
    s3.put_object(Bucket=BUCKET, Key="data/photos/a.jpg", Body=b"someone else")
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"mine")
    _, result = run(folder, s3, cat)
    assert [(r.outcome, r.detail) for r in result.results] == [
        (Outcome.FAILED, "key longer than 1,024 bytes")
    ]


def test_too_many_renames(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(archive, "MAX_RENAMES", 1)
    for key in ("data/photos/a.jpg", "data/photos/a (2).jpg"):
        s3.put_object(Bucket=BUCKET, Key=key, Body=b"someone else")
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"mine")
    _, result = run(folder, s3, cat)
    assert [r.outcome for r in result.results] == [Outcome.FAILED]
    assert "no free name" in result.results[0].detail


def test_checksum_mismatch_stays_uploading(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_head = storage.head

    def tampered(client: Any, bucket: str, key: str) -> storage.Stored | None:
        found = real_head(client, bucket, key)
        assert found is not None
        return storage.Stored(**(vars(found) | {"crc64nvme": "AAAAAAAAAAE="}))

    monkeypatch.setattr(storage, "head", tampered)
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"content")
    write(folder / "b.jpg", b"content")
    _, result = run(folder, s3, cat)
    assert [(r.outcome, r.detail) for r in result.results] == [
        (Outcome.NOT_VERIFIED, "CRC64NVME checksum differs"),
        (
            Outcome.FAILED,
            "same content as data/photos/a.jpg, which was not archived; archive again later",
        ),
    ]
    obj = cat.object_by_key("data/photos/a.jpg")
    assert obj is not None
    assert obj.status == catalog.STATUS_UPLOADING
    assert result.manifest_key is None


@pytest.mark.parametrize("found", [None, "error"])
def test_object_cannot_be_checked(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
    found: str | None,
) -> None:
    def head(*_: Any) -> storage.Stored | None:
        if found == "error":
            raise storage.StorageError("S3 refused the request (InternalError)")
        return None

    monkeypatch.setattr(storage, "head", head)
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"content")
    _, result = run(folder, s3, cat)
    [done] = result.results
    assert done.outcome is Outcome.NOT_VERIFIED
    assert ("InternalError" if found else "does not show") in done.detail


def test_key_taken_but_head_fails(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s3.put_object(Bucket=BUCKET, Key="data/photos/a.jpg", Body=b"someone else")

    def head(*_: Any) -> storage.Stored | None:
        raise storage.StorageError("S3 refused the request (InternalError)")

    monkeypatch.setattr(storage, "head", head)
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"mine")
    _, result = run(folder, s3, cat)
    assert [r.outcome for r in result.results] == [Outcome.FAILED]
    assert cat.object_count() == 0


def test_upload_error_does_not_stop_the_others(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_put = s3.put_object

    def flaky(**kwargs: Any) -> Any:
        if kwargs["Key"].endswith("a.jpg"):
            raise ClientError({"Error": {"Code": "InternalError"}}, "PutObject")
        return real_put(**kwargs)

    monkeypatch.setattr(s3, "put_object", flaky)
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"one")
    write(folder / "b.jpg", b"two")
    _, result = run(folder, s3, cat)
    assert [(r.rel_path, r.outcome) for r in result.results] == [
        ("a.jpg", Outcome.FAILED),
        ("b.jpg", Outcome.UPLOADED),
    ]
    assert result.archived_bytes == 3
    assert cat.object_by_key("data/photos/a.jpg") is None


def test_manifest_failure_keeps_objects(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*_: Any, **__: Any) -> str:
        raise storage.StorageError("S3 refused the request (AccessDenied)")

    monkeypatch.setattr(storage, "put_manifest", refuse)
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"one")
    _, result = run(folder, s3, cat)
    assert not result.ok
    assert result.manifest_error == "S3 refused the request (AccessDenied)"
    obj = cat.object_by_key("data/photos/a.jpg")
    assert obj is not None
    assert obj.status == catalog.STATUS_VERIFIED
    assert result.batch_id is not None
    batch = cat.batch(result.batch_id)
    assert batch is not None
    assert batch.report is not None
    assert "AccessDenied" in batch.report


def test_empty_files_are_each_uploaded(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.txt", b"")
    write(folder / "b.txt", b"")
    _, result = run(folder, s3, cat)
    assert [r.outcome for r in result.results] == [Outcome.UPLOADED, Outcome.UPLOADED]


def test_large_file_at_a_taken_key_is_renamed_before_sending(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s3.put_object(Bucket=BUCKET, Key="data/photos/big.mov", Body=b"someone else")
    folder = tmp_path / "photos"
    write(folder / "big.mov", os.urandom(storage.MIN_PART_SIZE + 3))
    started: list[str] = []
    real_create = s3.create_multipart_upload

    def create(**kwargs: Any) -> Any:
        started.append(kwargs["Key"])
        return real_create(**kwargs)

    monkeypatch.setattr(s3, "create_multipart_upload", create)
    _, result = run(folder, s3, cat)
    assert [(r.outcome, r.key) for r in result.results] == [
        (Outcome.UPLOADED, "data/photos/big (2).mov")
    ]
    assert started == ["data/photos/big (2).mov"]


@pytest.mark.parametrize("problem", ["changed", "unreadable"])
def test_large_file_found_but_changed_or_unreadable(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
    problem: str,
) -> None:
    folder = tmp_path / "photos"
    write(folder / "big.mov", os.urandom(storage.MIN_PART_SIZE + 3))
    archive_plan = make_plan(folder, cat)
    entry = archive_plan.entries[0]
    storage.upload(
        s3,
        BUCKET,
        entry.key,
        entry.file.file.path,
        sha256=entry.file.sha256,
        size=entry.file.size,
        mtime_ns=entry.file.mtime_ns,
        batch_id="old",
        part_size=storage.MIN_PART_SIZE,
    )
    if problem == "changed":
        write(folder / "big.mov", os.urandom(storage.MIN_PART_SIZE + 3))
        expected = Outcome.CHANGED
    else:

        def deny(*_: Any, **__: Any) -> Any:
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(Path, "open", deny)
        expected = Outcome.FAILED
    result = archive.carry_out(
        archive_plan, s3, BUCKET, cat, source=folder, part_size=storage.MIN_PART_SIZE
    )
    assert [r.outcome for r in result.results] == [expected]
    assert cat.object_count() == 0


def test_stopped_halfway_then_run_again(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"one")
    write(folder / "b.jpg", b"two")
    write(folder / "c.jpg", b"three")

    def stop_after_first(result: archive.FileResult) -> None:
        raise KeyboardInterrupt

    _, first = run(folder, s3, cat, progress=stop_after_first)
    assert first.interrupted
    assert not first.ok
    assert [(r.rel_path, r.outcome) for r in first.results] == [("a.jpg", Outcome.UPLOADED)]
    assert [line["rel_path"] for line in manifest(s3, first)] == ["a.jpg"]
    assert first.batch_id is not None
    batch = cat.batch(first.batch_id)
    assert batch is not None
    assert batch.finished_at is not None
    assert '"interrupted": true' in (batch.report or "")

    archive_plan, second = run(folder, s3, cat)
    assert archive_plan.count(plan.Action.ALREADY_ARCHIVED) == 1
    assert [(r.rel_path, r.outcome) for r in second.results] == [
        ("b.jpg", Outcome.UPLOADED),
        ("c.jpg", Outcome.UPLOADED),
    ]
    assert second.ok
