# SPDX-License-Identifier: Apache-2.0
"""Runs that end early: specs/archive-upload. moto and temporary folders only."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from icedepot.core import (
    archive,
    catalog,
    marker,
    media,
    plan,
    rebuild,
    scanner,
    snapshot,
    storage,
    sync,
)
from icedepot.core.archive import Outcome
from tests.media_fixtures import photo
from tests.s3_checksums import BUCKET, REGION, ChecksumStore, emulate_checksums, make_bucket


class Killed(BaseException):
    """Stands for the program being closed in the middle of a run."""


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


def run(folder: Path, s3: Any, cat: catalog.Catalog, **extra: Any) -> archive.ArchiveResult:
    archive_plan = plan.build_plan(scanner.hash_files(scanner.scan(folder)), "photos", cat, BUCKET)
    return archive.carry_out(
        archive_plan, s3, BUCKET, cat, source=folder, part_size=storage.MIN_PART_SIZE, **extra
    )


def read_manifest(s3: Any, key: str) -> list[dict[str, Any]]:
    return storage.read_manifest(s3.get_object(Bucket=BUCKET, Key=key)["Body"].read())


def manifests(s3: Any) -> list[str]:
    listed = s3.list_objects_v2(Bucket=BUCKET, Prefix=storage.MANIFEST_PREFIX)
    return [item["Key"] for item in listed.get("Contents", [])]


def killed_after_first(
    folder: Path, s3: Any, cat: catalog.Catalog, monkeypatch: pytest.MonkeyPatch
) -> str:
    """Run until the first file is verified, then end as if the program were closed."""
    with monkeypatch.context() as patch:
        patch.setattr(archive, "_close", lambda *args: None)  # the closing step never runs

        def die(_: archive.FileResult) -> None:
            raise Killed

        with pytest.raises(Killed):
            run(folder, s3, cat, progress=die)
    [batch_id] = cat.batch_ids()
    return batch_id


def test_unexpected_error_still_writes_the_manifest(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"one")
    write(folder / "b.jpg", b"two")

    def fail(_: archive.FileResult) -> None:
        raise RuntimeError("something went wrong")

    with pytest.raises(RuntimeError):
        run(folder, s3, cat, progress=fail)

    [batch_id] = cat.batch_ids()
    batch = cat.batch(batch_id)
    assert batch is not None
    assert batch.finished_at is not None
    assert json.loads(batch.report or "{}")["interrupted"] is True
    [key] = manifests(s3)
    assert [line["rel_path"] for line in read_manifest(s3, key)] == ["a.jpg"]


def test_media_error_never_stops_the_file(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"one")

    def broken(*args: Any, **kwargs: Any) -> media.Prepared:
        raise OSError(22, "Invalid argument")

    result = run(folder, s3, cat, prepare=broken)

    assert result.ok
    [done] = result.results
    assert done.outcome is Outcome.UPLOADED
    assert done.thumbnail_problem.startswith("media not read:")


def test_a_closed_run_is_finished_by_the_next_one(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = tmp_path / "photos"
    folder.mkdir()
    photo(folder / "a.jpg")
    write(folder / "copy" / "a.jpg", (folder / "a.jpg").read_bytes())
    write(folder / "b.jpg", b"two")
    old = killed_after_first(folder, s3, cat, monkeypatch)
    batch = cat.batch(old)
    assert batch is not None
    assert batch.finished_at is None
    assert manifests(s3) == []
    assert [b.id for b in cat.unfinished_batches(BUCKET)] == [old]

    result = run(folder, s3, cat)

    assert result.ok
    assert result.recovered.batches == (old,)
    assert result.recovered.manifests == (storage.manifest_key(old),)
    assert any("1 earlier run" in line for line in archive.recovered_lines(result.recovered))
    # The old batch is finished, its manifest written from the catalog.
    batch = cat.batch(old)
    assert batch is not None
    assert batch.finished_at is not None
    assert batch.files == 1
    report = json.loads(batch.report or "{}")
    assert report["recovered"] is True
    assert report["interrupted"] is True
    [line] = read_manifest(s3, storage.manifest_key(old))
    assert line["type"] == "object"
    assert line["rel_path"] == "a.jpg"
    assert line["batch_id"] == old
    assert line["uploaded_in_batch"] == old
    assert line["storage_class"] == "DEEP_ARCHIVE"
    assert line["crc64nvme"]
    assert line["media"]["kind"] == "photo"
    assert line["media"]["width"] == 400
    assert [thumb["variant"] for thumb in line["thumbs"]]
    # The new run carries on with the rest.
    assert {r.rel_path for r in result.results} == {"copy/a.jpg", "b.jpg"}
    assert cat.unfinished_batches(BUCKET) == []


def test_recovered_manifest_holds_aliases(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"one")
    write(folder / "copy" / "a.jpg", b"one")
    first = run(folder, s3, cat)
    assert first.batch_id is not None
    lines = archive.manifest_lines(cat, first.batch_id)
    written = read_manifest(s3, storage.manifest_key(first.batch_id))
    # The lines rebuilt from the catalog match the ones the run wrote.
    assert [(x["type"], x["rel_path"], x["key"]) for x in lines] == [
        (x["type"], x["rel_path"], x["key"]) for x in written
    ]
    assert lines[1]["mtime_ns"] == written[1]["mtime_ns"]


def test_nothing_left_to_do_still_finishes_a_closed_run(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"one")
    write(folder / "b.jpg", b"two")
    old = killed_after_first(folder, s3, cat, monkeypatch)
    (folder / "b.jpg").unlink()  # test setup only: the folder now holds only archived files

    result = run(folder, s3, cat)

    assert result.batch_id is None
    assert result.recovered.batches == (old,)
    assert manifests(s3) == [storage.manifest_key(old)]


def test_manifest_already_in_the_bucket(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"one")
    write(folder / "b.jpg", b"two")
    old = killed_after_first(folder, s3, cat, monkeypatch)
    # The run wrote its manifest and was closed before it finished the batch.
    storage.put_manifest(s3, BUCKET, old, [{"type": "object", "rel_path": "written first"}])

    recovered = archive.finish_unfinished(s3, BUCKET, cat)

    assert recovered.batches == (old,)
    assert recovered.errors == ()
    [line] = read_manifest(s3, storage.manifest_key(old))
    assert line["rel_path"] == "written first"  # never overwritten
    assert cat.unfinished_batches(BUCKET) == []


def test_manifest_refused_leaves_the_batch_for_next_time(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"one")
    write(folder / "b.jpg", b"two")
    old = killed_after_first(folder, s3, cat, monkeypatch)

    def refuse(*args: Any, **kwargs: Any) -> str:
        raise storage.StorageError("Access Denied")

    monkeypatch.setattr(storage, "put_manifest", refuse)
    recovered = archive.finish_unfinished(s3, BUCKET, cat)

    assert recovered.batches == ()
    assert len(recovered.errors) == 1
    assert "Access Denied" in recovered.errors[0]
    assert [b.id for b in cat.unfinished_batches(BUCKET)] == [old]
    assert "tried again next time" in archive.recovered_lines(recovered)[0]


def test_rebuilt_and_other_bucket_batches_are_left_alone(cat: catalog.Catalog) -> None:
    cat.record_batch(
        "20260101T000000Z-aaaaaa",
        source="rebuilt",
        collection="photos",
        started_at="2026-01-01T00:00:00+00:00",
        bucket=BUCKET,
        report=json.dumps({"rebuilt_from": "object metadata"}),
    )
    cat.start_batch("20260102T000000Z-bbbbbb", "/photos", "photos", "another-bucket")
    cat.start_batch("20260103T000000Z-cccccc", "/photos", "photos", BUCKET)
    assert [b.id for b in cat.unfinished_batches(BUCKET)] == ["20260103T000000Z-cccccc"]


def test_empty_unfinished_batch_is_finished_without_a_manifest(
    s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    cat.start_batch("20260103T000000Z-cccccc", "/photos", "photos", BUCKET)

    recovered = archive.finish_unfinished(s3, BUCKET, cat)

    assert recovered.batches == ("20260103T000000Z-cccccc",)
    assert recovered.manifests == ()
    assert manifests(s3) == []
    batch = cat.batch("20260103T000000Z-cccccc")
    assert batch is not None
    assert batch.finished_at is not None


def test_a_sync_finishes_a_closed_run(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another computer that merges reads the paths of the run in its manifest."""
    one = tmp_path / "one"
    write(tmp_path / "in" / "a.jpg", b"same")
    write(tmp_path / "in" / "copy.jpg", b"same")
    write(tmp_path / "in" / "z.jpg", b"never sent")
    with catalog.open_catalog(one) as cat:
        batch_id = killed_after_first(tmp_path / "in", s3, cat, monkeypatch)
        [found] = cat.all_objects()
        cat.add_alias(found.id, "photos", "copy.jpg", batch_id, 5)
    assert manifests(s3) == []

    class Refused:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def put_object(self, **kwargs: Any) -> Any:
            if str(kwargs["Key"]).startswith("_manifests/"):
                raise ClientError({"Error": {"Code": "SlowDown"}}, "PutObject")
            return s3.put_object(**kwargs)

    # A catalog with paths that no manifest has is not saved: a merge elsewhere forgets them.
    with pytest.raises(sync.SyncError, match="not saved: an archive run that ended early"):
        sync.sync(Refused(), BUCKET, folder=one)
    held = marker.acquire(s3, BUCKET, device="one")
    with pytest.raises(sync.SyncError, match="not saved: an archive run that ended early"):
        sync.save_under_lock(Refused(), BUCKET, held, folder=one)
    held.release()
    assert snapshot.list_snapshots(s3, BUCKET) == []

    with catalog.open_catalog(one) as cat:
        monkeypatch.setattr(archive, "_running", {batch_id})  # a run that is still at work
        [error] = archive.finish_unfinished(s3, BUCKET, cat).errors
        assert "has not ended yet" in error
        monkeypatch.setattr(archive, "_running", set())
        saved = snapshot.save(s3, BUCKET, cat, generation_after=0)  # as an older IceDepot did
    info = sync.bucket_catalog(s3, BUCKET, marker.load(s3, BUCKET))
    assert info is not None and saved.sha256 is not None
    known = sync.Record(info.generation, saved.key, saved.sha256, "2026-12-23T00:00:00+00:00")
    sync.save_record(BUCKET, known, one)
    assert "Finished the records of 1 earlier run" in sync.sync(s3, BUCKET, folder=one).summary()
    assert len(manifests(s3)) == 1
    assert [line["type"] for line in read_manifest(s3, manifests(s3)[0])] == ["object", "alias"]
    with rebuild.rebuild(s3, BUCKET, use_snapshots=False).catalog as again:
        [found] = again.all_objects()
        assert again.alias_paths(found.id) == ["photos/copy.jpg"]
    with catalog.open_catalog(one) as cat:  # the first page reminds of it until the next run
        assert [batch.id for batch in cat.ended_early(BUCKET)] == [batch_id]
        # Also after a run of another folder, which finishes the records of one cut off itself.
        cat.start_batch("later", "/photos/other", "photos", bucket=BUCKET)
        write(tmp_path / "third" / "c.jpg", b"c")
        run(tmp_path / "third", s3, cat)
        assert cat.unfinished_batches(BUCKET) == []
        assert [batch.id for batch in cat.ended_early(BUCKET)] == [batch_id, "later"]
        run(tmp_path / "in", s3, cat)
        assert [batch.id for batch in cat.ended_early(BUCKET)] == ["later"]


def test_the_next_photos_import_goes_on_with_the_one_cut_off(tmp_path: Path, s3: Any) -> None:
    """It exports to a new folder each time, so the folder is never the same again."""
    with catalog.open_catalog(tmp_path / "one") as cat:
        for batch, source, collection in (
            ("import", "/staging/chunk-20261225-101500", "apple-photos"),
            ("other", "/staging/chunk-20261225-101500", "Trips"),
            ("folder", "/photos", "apple-photos"),
        ):
            cat.start_batch(batch, source, collection, bucket=BUCKET)
        archive.go_on(s3, BUCKET, cat, "/staging/chunk-20261226-090000-2", "apple-photos")
        assert [batch.id for batch in cat.ended_early(BUCKET)] == ["folder", "other"]


def test_the_file_of_a_copy_is_found_by_its_key(tmp_path: Path, s3: Any, checksums: Any) -> None:
    """A sync between the plan and the upload can give the files other numbers."""
    with catalog.open_catalog(tmp_path / "one") as cat:
        write(tmp_path / "in" / "a.txt", b"a")
        write(tmp_path / "in" / "b.txt", b"b")
        run(tmp_path / "in", s3, cat)
        write(tmp_path / "work" / "copy.txt", b"b")
        hashed = scanner.hash_files(scanner.scan(tmp_path / "work"))
        made = plan.build_plan(hashed, "work", cat, bucket=BUCKET)
        with cat.bucket_copy(BUCKET) as old, catalog.open_in_memory() as synced:
            # The same files, recorded in the other order.
            for batch_id in old.batch_ids():
                synced.start_batch(batch_id, "x", "photos", BUCKET)
            for item in reversed(old.all_objects()):
                synced.add_object(
                    bucket=BUCKET,
                    key=item.key,
                    collection=item.collection,
                    rel_path=item.rel_path,
                    size=item.size,
                    sha256=item.sha256,
                    mtime_ns=item.mtime_ns,
                    status=item.status,
                    batch_id=item.batch_id,
                )
            cat.replace_bucket(synced, BUCKET)
        archive.carry_out(made, s3, BUCKET, cat, source=tmp_path / "work")
        found = {item.rel_path: cat.alias_paths(item.id) for item in cat.all_objects()}
        assert found == {"a.txt": [], "b.txt": ["work/copy.txt"]}
        # A file deleted meanwhile has no copy any more.
        [b] = [item for item in cat.all_objects() if item.rel_path == "b.txt"]
        cat.remove_object(b.id)
        result = archive.carry_out(made, s3, BUCKET, cat, source=tmp_path / "work")
        assert [one.outcome for one in result.results] == [Outcome.FAILED]


@pytest.mark.parametrize(
    "report", ['{"counts": {"failed": 1e999}}', "[" * 200_000, "[]", '{"counts": 3}', "no", None]
)
def test_a_summary_that_is_not_ours_says_nothing(report: str | None) -> None:
    assert archive.not_done(report) == (0, False)
