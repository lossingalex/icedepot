# SPDX-License-Identifier: Apache-2.0
"""Carrying out an archive plan: specs/archive-upload. moto and temporary folders only."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws
from PIL import Image

from icedepot.core import archive, catalog, media, pacing, plan, scanner, storage
from icedepot.core.archive import Outcome
from tests.media_fixtures import photo, video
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
    return plan.build_plan(hashes, collection, cat, bucket=BUCKET)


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
    obj = cat.object_by_key("data/photos/a.jpg", bucket=BUCKET)
    assert obj is not None
    assert obj.status == catalog.STATUS_VERIFIED
    assert obj.batch_id == result.batch_id
    assert [o.key for o in cat.objects_at_path("photos", "copy/a.jpg", bucket=BUCKET)] == [
        "data/photos/a.jpg"
    ]
    assert result.batch_id is not None
    batch = cat.batch(result.batch_id)
    assert batch is not None
    assert batch.finished_at is not None
    assert batch.files == 3
    assert batch.bytes == 20 + storage.MIN_PART_SIZE + 10
    assert batch.bucket == BUCKET
    copy_mtime = (folder / "copy" / "a.jpg").stat().st_mtime_ns
    assert [r.mtime_ns for r in cat.records_at_path("photos", "copy/a.jpg", bucket=BUCKET)] == [
        copy_mtime
    ]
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
    obj = cat.object_by_key("data/photos/a.jpg", bucket=BUCKET)
    assert obj is not None
    assert cat.has_alias(obj.id, "photos", "later/b.jpg")


def test_alias_recorded_once(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"same")
    run(folder, s3, cat)
    obj = cat.object_by_key("data/photos/a.jpg", bucket=BUCKET)
    assert obj is not None
    cat.add_alias(obj.id, "photos", "b.jpg")
    write(folder / "b.jpg", b"same")
    archive_plan = make_plan(folder, cat)
    # b.jpg is now already archived through its alias; force the alias path directly.
    entry = plan.PlanEntry(
        archive_plan.entries[1].file, plan.Action.DUPLICATE_OF_ARCHIVE, obj.key, object_id=obj.id
    )
    forced = plan.ArchivePlan("photos", [entry], BUCKET)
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
    assert cat.object_by_key("data/photos/a.jpg", bucket=BUCKET) is None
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
        obj = cat.object_by_key(key, bucket=BUCKET)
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
        bucket=BUCKET,
    )
    _, result = run(folder, s3, cat)
    assert [r.outcome for r in result.results] == [Outcome.UPLOADED]
    obj = cat.object_by_key("data/photos/a.jpg", bucket=BUCKET)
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
    obj = cat.object_by_key("data/photos/a (3).jpg", bucket=BUCKET)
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
    obj = cat.object_by_key("data/photos/a.jpg", bucket=BUCKET)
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
    assert cat.object_by_key("data/photos/a.jpg", bucket=BUCKET) is None


def test_manifest_failure_keeps_objects(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*_: Any, **__: Any) -> str:
        raise storage.StorageError("S3 refused the request (AccessDenied)")

    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"one")
    write(folder / "copy" / "a.jpg", b"one")
    with monkeypatch.context() as patch:
        patch.setattr(storage, "put_manifest", refuse)
        _, result = run(folder, s3, cat)
    assert not result.ok
    assert result.manifest_error == "S3 refused the request (AccessDenied)"
    obj = cat.object_by_key("data/photos/a.jpg", bucket=BUCKET)
    assert obj is not None
    assert obj.status == catalog.STATUS_VERIFIED
    assert result.batch_id is not None
    # The next run writes it, with the path of the copy too: a rebuild needs both.
    assert [batch.id for batch in cat.unfinished_batches(BUCKET)] == [result.batch_id]
    write(folder / "b.jpg", b"two")
    _, later = run(folder, s3, cat)
    assert later.recovered.batches == (result.batch_id,) and later.manifest_key is not None
    [manifest] = later.recovered.manifests
    lines = gzip.decompress(s3.get_object(Bucket=BUCKET, Key=manifest)["Body"].read())
    assert [json.loads(line)["rel_path"] for line in lines.splitlines() if line] == [
        "a.jpg",
        "copy/a.jpg",
    ]
    assert list(cat.unfinished_batches(BUCKET)) == []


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


def test_stop_check_ends_the_run_before_the_next_file(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"one")
    write(folder / "b.jpg", b"two")
    write(folder / "c.jpg", b"three")
    done: list[str] = []

    _, first = run(
        folder, s3, cat, progress=lambda r: done.append(r.rel_path), stop=lambda: bool(done)
    )
    assert first.interrupted
    assert [(r.rel_path, r.outcome) for r in first.results] == [("a.jpg", Outcome.UPLOADED)]
    assert [line["rel_path"] for line in manifest(s3, first)] == ["a.jpg"]
    assert first.batch_id is not None
    batch = cat.batch(first.batch_id)
    assert batch is not None
    assert '"interrupted": true' in (batch.report or "")

    archive_plan, second = run(folder, s3, cat, stop=lambda: False)
    assert archive_plan.count(plan.Action.ALREADY_ARCHIVED) == 1
    assert [r.rel_path for r in second.results] == ["b.jpg", "c.jpg"]
    assert second.ok


def test_paused_run_sends_nothing_until_resumed(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    """specs/archive-upload, "Pause and resume a run": paused after the first file."""
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"one")
    write(folder / "b.jpg", b"two")
    write(folder / "c.jpg", b"three")
    pacer = pacing.Pacer()
    sent: list[str] = []
    s3.meta.events.register(
        "provide-client-params.s3.PutObject", lambda params, **_: sent.append(params["Key"])
    )
    seen_while_paused: list[list[str]] = []

    def wait() -> None:
        if pacer.paused:
            seen_while_paused.append(list(sent))
            pacer.resume()

    pacer.wait = wait  # type: ignore[method-assign]
    _, result = run(folder, s3, cat, pacer=pacer, progress=lambda r: pacer.pause())
    assert result.ok
    assert [r.rel_path for r in result.results] == ["a.jpg", "b.jpg", "c.jpg"]
    # Each pause came after one more file, and nothing was sent while paused.
    data_keys = [[k for k in keys if k.startswith("data/")] for keys in seen_while_paused]
    assert [len(keys) for keys in data_keys] == [1, 2]


def test_stop_while_paused_ends_as_a_stopped_run(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    """Stopping a paused run resumes it first, then the stop check ends it."""
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"one")
    write(folder / "b.jpg", b"two")
    pacer = pacing.Pacer()
    stopped: list[bool] = []

    def wait() -> None:
        if pacer.paused:
            stopped.append(True)  # the caller's stop: resume, then the stop check is true
            pacer.resume()

    pacer.wait = wait  # type: ignore[method-assign]
    _, result = run(
        folder, s3, cat, pacer=pacer, progress=lambda r: pacer.pause(), stop=lambda: bool(stopped)
    )
    assert result.interrupted
    assert [r.rel_path for r in result.results] == ["a.jpg"]


# --- Thumbnails and media (specs/thumbnails, archive-upload) ----------------------


def sha_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_photo_and_video_get_thumbnails_media_and_capture_date(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    jpg = photo(folder / "a.jpg", taken="2019:07:14 16:12:33", offset="+07:00")
    mp4 = video(folder / "clip.mp4", (320, 240), 3, created="2019-07-14T09:12:33Z")
    write(folder / "notes.txt", b"text")
    write(folder / "copy" / "a.jpg", jpg.read_bytes())
    before = snapshot(folder)

    _, result = run(folder, s3, cat)

    assert result.ok
    assert result.thumbnails_made == 3
    assert result.without_thumbnail == []
    assert result.previews_made == 2
    assert result.without_preview == []
    head = s3.head_object(Bucket=BUCKET, Key="data/photos/a.jpg")
    assert head["Metadata"]["icedepot-captured"] == "2019-07-14T16:12:33+07:00"
    notes = s3.head_object(Bucket=BUCKET, Key="data/photos/notes.txt")
    assert "icedepot-captured" not in notes["Metadata"]
    jpg_key = storage.thumbnail_key(sha_of(jpg), media.GRID)
    thumb = s3.head_object(Bucket=BUCKET, Key=jpg_key)
    assert thumb.get("StorageClass", "STANDARD") == "STANDARD"
    assert thumb["ContentType"] == "image/webp"
    for variant in (media.GRID, media.POSTER, media.CLIP_5S):
        s3.head_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha_of(mp4), variant))
    # Catalog
    obj = cat.object_by_key("data/photos/a.jpg", bucket=BUCKET)
    assert obj is not None
    record = cat.media_for(obj.id)
    assert record is not None
    assert (record.kind, record.captured_at, record.captured_from) == (
        "photo",
        "2019-07-14T16:12:33+07:00",
        "exif",
    )
    preview_key = storage.thumbnail_key(sha_of(jpg), media.P512)
    assert [(t.variant, t.key) for t in cat.thumbs_for(obj.id)] == [
        ("p512", preview_key),
        ("s256", jpg_key),
    ]
    film = cat.object_by_key("data/photos/clip.mp4", bucket=BUCKET)
    assert film is not None
    assert [t.variant for t in cat.thumbs_for(film.id)] == ["clip480-5s", "poster", "s256"]
    text = cat.object_by_key("data/photos/notes.txt", bucket=BUCKET)
    assert text is not None
    assert cat.media_for(text.id) is None
    # Manifest
    lines = {line["rel_path"]: line for line in manifest(s3, result)}
    assert lines["a.jpg"]["media"]["captured_at"] == "2019-07-14T16:12:33+07:00"
    assert lines["a.jpg"]["media"]["width"] == 400
    preview = s3.head_object(Bucket=BUCKET, Key=preview_key)
    assert preview["ContentType"] == "image/webp"
    assert sorted(lines["a.jpg"]["thumbs"], key=lambda t: t["variant"]) == [
        {"variant": "p512", "key": preview_key, "bytes": preview["ContentLength"]},
        {"variant": "s256", "key": jpg_key, "bytes": thumb["ContentLength"]},
    ]
    clip = s3.head_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha_of(mp4), media.CLIP_5S))
    assert clip["ContentType"] == "video/mp4"
    assert clip["ContentLength"] > 0
    assert lines["clip.mp4"]["media"]["duration_s"] == pytest.approx(3.0)
    assert "media" not in lines["notes.txt"]
    assert "thumbs" not in lines["copy/a.jpg"]
    assert snapshot(folder) == before


def test_failed_upload_leaves_no_thumbnail(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_put = s3.put_object

    def refuse_originals(**kwargs: Any) -> Any:
        if kwargs["Key"].startswith("data/"):
            raise ClientError({"Error": {"Code": "InternalError"}}, "PutObject")
        return real_put(**kwargs)

    monkeypatch.setattr(s3, "put_object", refuse_originals)
    folder = tmp_path / "photos"
    photo(folder / "a.jpg")
    _, result = run(folder, s3, cat)
    assert [r.outcome for r in result.results] == [Outcome.FAILED]
    assert result.thumbnails_made == 0
    listed = s3.list_objects_v2(Bucket=BUCKET, Prefix="_thumbs/")
    assert listed.get("KeyCount", 0) == 0
    assert cat.object_by_key("data/photos/a.jpg", bucket=BUCKET) is None


def test_thumbnail_already_there_is_kept_and_recorded(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    jpg = photo(folder / "a.jpg")
    key, _ = storage.put_thumbnail(s3, BUCKET, sha_of(jpg), media.GRID, b"earlier")
    _, result = run(folder, s3, cat, previews=media.NO_PREVIEWS)
    assert result.ok
    assert result.thumbnails_made == 1
    assert s3.get_object(Bucket=BUCKET, Key=key)["Body"].read() == b"earlier"
    obj = cat.object_by_key("data/photos/a.jpg", bucket=BUCKET)
    assert obj is not None
    assert [(t.key, t.bytes) for t in cat.thumbs_for(obj.id)] == [(key, 7)]


def test_s3_refuses_a_thumbnail(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_put = s3.put_object

    def refuse_thumbnails(**kwargs: Any) -> Any:
        if kwargs["Key"].startswith("_thumbs/"):
            raise ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject")
        return real_put(**kwargs)

    monkeypatch.setattr(s3, "put_object", refuse_thumbnails)
    folder = tmp_path / "photos"
    photo(folder / "a.jpg")
    _, result = run(folder, s3, cat)
    assert result.ok
    assert [r.outcome for r in result.results] == [Outcome.UPLOADED]
    assert [r.rel_path for r in result.without_thumbnail] == ["a.jpg"]
    assert result.without_thumbnail[0].thumbnail_problem.startswith("thumbnail not stored:")
    obj = cat.object_by_key("data/photos/a.jpg", bucket=BUCKET)
    assert obj is not None
    assert obj.status == catalog.STATUS_VERIFIED
    assert cat.media_for(obj.id) is not None
    assert cat.thumbs_for(obj.id) == []


def test_stopped_during_thumbnails_keeps_the_verified_file_in_the_manifest(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def stop(*args: Any, **kwargs: Any) -> Any:
        raise KeyboardInterrupt

    monkeypatch.setattr(storage, "put_thumbnail", stop)
    folder = tmp_path / "photos"
    photo(folder / "a.jpg")
    _, result = run(folder, s3, cat)
    assert result.interrupted
    obj = cat.object_by_key("data/photos/a.jpg", bucket=BUCKET)
    assert obj is not None
    assert obj.status == catalog.STATUS_VERIFIED
    lines = manifest(s3, result)
    assert [line["rel_path"] for line in lines] == ["a.jpg"]
    assert "media" in lines[0]
    assert "thumbs" not in lines[0]


def test_damaged_photo_is_archived_without_thumbnail(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    write(folder / "broken.jpg", b"not a picture")
    _, result = run(folder, s3, cat)
    assert result.ok
    assert [r.outcome for r in result.results] == [Outcome.UPLOADED]
    assert result.without_thumbnail[0].thumbnail_problem.startswith("the picture cannot be read")
    obj = cat.object_by_key("data/photos/broken.jpg", bucket=BUCKET)
    assert obj is not None
    record = cat.media_for(obj.id)
    assert record is not None
    assert record.captured_from == "file"
    batch = cat.batch(result.batch_id or "")
    assert batch is not None
    assert batch.report is not None
    assert '"without_thumbnail": 1' in batch.report


def test_found_object_gets_its_thumbnail(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    jpg = photo(folder / "a.jpg")
    facts = jpg.stat()
    storage.upload(
        s3,
        BUCKET,
        "data/photos/a.jpg",
        jpg,
        sha256=sha_of(jpg),
        size=facts.st_size,
        mtime_ns=facts.st_mtime_ns,
        batch_id="earlier",
    )
    _, result = run(folder, s3, cat, previews=media.NO_PREVIEWS)
    assert [r.outcome for r in result.results] == [Outcome.FOUND]
    assert result.thumbnails_made == 1
    obj = cat.object_by_key("data/photos/a.jpg", bucket=BUCKET)
    assert obj is not None
    assert [t.variant for t in cat.thumbs_for(obj.id)] == ["s256"]


# --- Previews -----------------------------------------------------------------


def test_previews_can_be_turned_off(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    jpg = photo(folder / "a.jpg")
    mp4 = video(folder / "clip.mp4", (320, 240), 1)
    _, result = run(folder, s3, cat, previews=media.Previews(photos=True, clips=False))
    assert result.previews_made == 1
    assert result.without_preview == []
    s3.head_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha_of(jpg), media.P512))
    with pytest.raises(ClientError):
        s3.head_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha_of(mp4), media.CLIP_5S))
    batch = cat.batch(result.batch_id or "")
    assert batch is not None
    assert batch.report is not None
    assert '"previews": 1' in batch.report


def test_runs_with_other_preview_choices_mix_in_one_archive(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    first = tmp_path / "first"
    small = photo(first / "a.jpg", (1200, 900))
    short = video(first / "a.mp4", (320, 240), 1)
    _, result = run(first, s3, cat)
    assert result.previews_made == 2
    kept = s3.get_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha_of(small), media.P512))
    kept_bytes = kept["Body"].read()

    second = tmp_path / "second"
    large = photo(second / "b.jpg", (1200, 900), taken="2020:01:02 03:04:05")
    long = video(second / "b.mp4", (320, 240), 2)
    write(second / "copy of a.jpg", small.read_bytes())
    larger = media.Previews(photo_size=1024, clip_seconds=10)
    _, result = run(second, s3, cat, previews=larger)
    assert result.ok
    assert result.previews_made == 2

    def variants(key: str) -> list[str]:
        found = cat.object_by_key(key, bucket=BUCKET)
        assert found is not None
        return [t.variant for t in cat.thumbs_for(found.id)]

    assert variants("data/photos/a.jpg") == ["p512", "s256"]
    assert variants("data/photos/a.mp4") == ["clip480-5s", "poster", "s256"]
    assert variants("data/photos/b.jpg") == ["p1024", "s256"]
    assert variants("data/photos/b.mp4") == ["clip480", "poster", "s256"]
    # The copy is recorded as another path of a.jpg: its preview is neither remade nor replaced.
    with pytest.raises(ClientError):
        s3.head_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha_of(small), media.P1024))
    again = s3.get_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha_of(small), media.P512))
    assert again["Body"].read() == kept_bytes
    assert Image.open(io.BytesIO(kept_bytes)).size == (512, 384)
    s3.head_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha_of(large), media.P1024))
    s3.head_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha_of(long), media.CLIP_10S))
    assert storage.thumbnail_key(sha_of(short), media.CLIP_5S).endswith("/clip480-5s.mp4")


def test_pdf_gets_a_thumbnail_and_preview_of_its_first_page(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "papers"
    folder.mkdir()
    page = folder / "letter.pdf"
    Image.new("RGB", (600, 800), "white").save(page, "PDF", resolution=72)
    write(folder / "notes.docx", b"not a picture")
    before = snapshot(folder)
    _, result = run(folder, s3, cat)
    assert result.ok
    assert (result.thumbnails_made, result.previews_made) == (1, 1)
    found = cat.object_by_key("data/photos/letter.pdf", bucket=BUCKET)
    assert found is not None
    assert [t.variant for t in cat.thumbs_for(found.id)] == ["p512", "s256"]
    record = cat.media_for(found.id)
    assert record is not None
    assert record.kind == media.OTHER
    preview = s3.get_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha_of(page), media.P512))
    assert preview["ContentType"] == "image/webp"
    assert Image.open(io.BytesIO(preview["Body"].read())).size == (384, 512)
    docx = cat.object_by_key("data/photos/notes.docx", bucket=BUCKET)
    assert docx is not None
    assert cat.thumbs_for(docx.id) == []
    assert snapshot(folder) == before


def test_s3_refuses_a_preview_but_keeps_the_thumbnail(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_put = s3.put_object

    def refuse_clips(**kwargs: Any) -> Any:
        if kwargs["Key"].endswith(".mp4") and kwargs["Key"].startswith("_thumbs/"):
            raise ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject")
        return real_put(**kwargs)

    monkeypatch.setattr(s3, "put_object", refuse_clips)
    folder = tmp_path / "photos"
    video(folder / "clip.mp4", (320, 240), 1)
    _, result = run(folder, s3, cat)
    assert result.ok
    assert result.without_thumbnail == []
    assert result.previews_made == 0
    assert [r.rel_path for r in result.without_preview] == ["clip.mp4"]
    assert result.without_preview[0].preview_problem.startswith("preview not stored:")
    film = cat.object_by_key("data/photos/clip.mp4", bucket=BUCKET)
    assert film is not None
    assert film.status == catalog.STATUS_VERIFIED
    assert [t.variant for t in cat.thumbs_for(film.id)] == ["poster", "s256"]


def test_video_without_ffmpeg_is_archived_without_preview(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(media, "default_tools", lambda: media.Tools(system="linux"))
    folder = tmp_path / "photos"
    video(folder / "clip.mp4", (320, 240), 1)
    _, result = run(folder, s3, cat)
    assert [r.outcome for r in result.results] == [Outcome.UPLOADED]
    assert result.previews_made == 0
    # No poster and no clip: each list says why.
    assert [r.rel_path for r in result.without_thumbnail] == ["clip.mp4"]
    assert result.without_preview[0].preview_problem == media.NO_FFMPEG_CLIP
