# SPDX-License-Identifier: Apache-2.0
"""Catalog sync between computers: specs/catalog-sync. moto and temporary folders only."""

from __future__ import annotations

import gzip
import json
import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from icedepot.core import bucket_files, catalog, deletions, marker, snapshot, storage, sync
from tests.s3_checksums import BUCKET, REGION, make_bucket

SHA = "ab" * 32
UP_TO_DATE = sync.Action.UP_TO_DATE


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        yield client


def add(folder: Path, name: str, sha: str = SHA) -> None:
    """Record a verified object on the computer whose app data folder is ``folder``."""
    with catalog.open_catalog(folder) as cat:
        cat.add_object(
            bucket=BUCKET,
            key=f"data/p/{name}",
            collection="p",
            rel_path=name,
            size=3,
            sha256=sha,
            mtime_ns=1,
            status=catalog.STATUS_VERIFIED,
        )


def keys(folder: Path) -> list[str]:
    with catalog.open_read_only(folder) as cat:
        return sorted(obj.key for obj in cat.all_objects())


def listing(s3: Any, prefix: str) -> list[tuple[str, str]]:
    found = s3.list_object_versions(Bucket=BUCKET, Prefix=prefix).get("Versions", [])
    return sorted((str(v["Key"]), str(v["VersionId"])) for v in found)


def put_data(s3: Any, name: str, sha: str) -> None:
    """An object archived by another computer, with its IceDepot metadata, and its manifest."""
    key = f"data/p/{name}"
    s3.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=b"abc",
        Metadata={storage.META_SHA256: sha, "icedepot-mtime": "1"},
    )


@pytest.mark.parametrize(
    ("device", "saved_at", "expected"),
    [
        ("laptop", "2026-12-17T10:00:00Z", " saved by laptop SOON"),
        ("laptop", "", " saved by laptop"),
        ("", "2026-12-17T10:00:00Z", " saved SOON"),
        ("", "", ""),
    ],
)
def test_the_downloaded_line_says_what_is_known(device: str, saved_at: str, expected: str) -> None:
    result = sync.SyncResult(sync.Action.DOWNLOADED, BUCKET, device=device, saved_at=saved_at)
    line = result.summary(lambda _text: "SOON")
    assert line == f"Downloaded the catalog{expected} (0 objects)."


def test_nothing_on_either_side(tmp_path: Path, s3: Any) -> None:
    result = sync.sync(s3, BUCKET, folder=tmp_path)
    assert result.action is sync.Action.NOTHING
    assert not catalog.catalog_path(tmp_path).exists()
    assert not sync.state_path(tmp_path).exists()


def test_upload_then_up_to_date(tmp_path: Path, s3: Any) -> None:
    add(tmp_path, "a.jpg")
    first = sync.sync(s3, BUCKET, folder=tmp_path, device="desktop")
    assert first.action is sync.Action.UPLOADED
    assert first.generation == 1
    found = marker.load(s3, BUCKET)
    assert found.marker.catalog is not None
    assert found.marker.catalog.snapshot == first.snapshot
    assert found.marker.lock is None
    record = sync.load_records(tmp_path)[BUCKET]
    assert record.generation == 1
    assert record.snapshot == first.snapshot
    second = sync.sync(s3, BUCKET, folder=tmp_path, device="desktop")
    assert second.action is sync.Action.UP_TO_DATE
    assert second.summary() == "Catalog up to date with the bucket."


def test_the_time_of_the_last_match_moves_on_when_nothing_is_new(tmp_path: Path, s3: Any) -> None:
    add(tmp_path, "a.jpg")
    morning, noon, evening = (datetime(2026, 12, 25, hour, tzinfo=UTC) for hour in (8, 12, 20))
    sync.sync(s3, BUCKET, folder=tmp_path, clock=lambda: morning)
    before = sync.load_records(tmp_path)[BUCKET]
    assert before.synced_at == "2026-12-25T08:00:00Z"
    assert sync.sync(s3, BUCKET, folder=tmp_path, clock=lambda: noon).action is UP_TO_DATE
    assert sync.load_records(tmp_path)[BUCKET] == replace(before, synced_at="2026-12-25T12:00:00Z")
    # Not when another IceDepot on this computer synced in the meantime.
    newer = replace(before, generation=9)
    sync.save_record(BUCKET, newer, tmp_path)
    sync._matched_again(BUCKET, before, tmp_path, evening)
    assert sync.load_records(tmp_path)[BUCKET] == newer
    # And a record that cannot be written does not stop the sync.
    sync.save_record(BUCKET, before, tmp_path)
    with pytest.MonkeyPatch.context() as full:

        def refused(*_: object) -> None:
            raise sync.SyncError("cannot be written")

        full.setattr(sync, "save_record", refused)
        assert sync.sync(s3, BUCKET, folder=tmp_path, clock=lambda: evening).action is UP_TO_DATE
    assert sync.load_records(tmp_path)[BUCKET] == before


def test_local_newer_after_a_run_without_snapshot(tmp_path: Path, s3: Any) -> None:
    add(tmp_path, "a.jpg")
    sync.sync(s3, BUCKET, folder=tmp_path, device="desktop")
    add(tmp_path, "b.jpg", "cd" * 32)
    result = sync.sync(s3, BUCKET, folder=tmp_path, device="desktop")
    assert result.action is sync.Action.UPLOADED
    assert result.generation == 2
    named = marker.load(s3, BUCKET).marker.catalog
    assert named is not None and named.generation == 2 and named.snapshot == result.snapshot
    assert "Uploaded this computer's catalog" in result.summary()


def test_download_on_a_second_computer(tmp_path: Path, s3: Any) -> None:
    desktop, laptop = tmp_path / "desktop", tmp_path / "laptop"
    add(desktop, "a.jpg")
    sync.sync(s3, BUCKET, folder=desktop, device="desktop")
    before = listing(s3, "")
    result = sync.sync(s3, BUCKET, folder=laptop, device="laptop")
    assert result.action is sync.Action.DOWNLOADED
    assert result.device == "desktop"
    assert "saved by desktop at 20" in result.summary()
    assert keys(laptop) == ["data/p/a.jpg"]
    assert listing(s3, "") == before  # nothing written to the bucket
    assert sync.sync(s3, BUCKET, folder=laptop).action is sync.Action.UP_TO_DATE


def test_download_while_another_computer_holds_the_lock(tmp_path: Path, s3: Any) -> None:
    desktop, laptop = tmp_path / "desktop", tmp_path / "laptop"
    add(desktop, "a.jpg")
    sync.sync(s3, BUCKET, folder=desktop, device="desktop")
    marker.acquire(s3, BUCKET, device="desktop")
    before = listing(s3, "")
    result = sync.sync(s3, BUCKET, folder=laptop, device="laptop")
    assert result.action is sync.Action.DOWNLOADED
    assert listing(s3, "") == before


def test_lost_local_catalog_downloads_and_uploads_nothing(tmp_path: Path, s3: Any) -> None:
    add(tmp_path, "a.jpg")
    sync.sync(s3, BUCKET, folder=tmp_path, device="desktop")
    snapshots_before = snapshot.list_snapshots(s3, BUCKET)
    lost = tmp_path / "lost"
    lost.mkdir()
    catalog.catalog_path(tmp_path).rename(lost / "catalog.sqlite")
    result = sync.sync(s3, BUCKET, folder=tmp_path, device="desktop")
    assert result.action is sync.Action.DOWNLOADED
    assert keys(tmp_path) == ["data/p/a.jpg"]
    assert snapshot.list_snapshots(s3, BUCKET) == snapshots_before


def test_marker_without_catalog_uses_the_newest_snapshot(tmp_path: Path, s3: Any) -> None:
    desktop, laptop = tmp_path / "desktop", tmp_path / "laptop"
    add(desktop, "a.jpg")
    with catalog.open_read_only(desktop) as cat:
        snapshot.save(s3, BUCKET, cat)
    assert marker.load(s3, BUCKET).marker.catalog is None
    result = sync.sync(s3, BUCKET, folder=laptop, device="laptop")
    assert result.action is sync.Action.DOWNLOADED
    assert result.generation == 1
    assert keys(laptop) == ["data/p/a.jpg"]


def test_damaged_snapshot_stops_with_nothing_changed(tmp_path: Path, s3: Any) -> None:
    desktop, laptop = tmp_path / "desktop", tmp_path / "laptop"
    add(desktop, "a.jpg")
    first = sync.sync(s3, BUCKET, folder=desktop, device="desktop")
    assert first.snapshot is not None
    bad = snapshot.snapshot_key(datetime(2030, 1, 1, tzinfo=UTC))
    s3.put_object(Bucket=BUCKET, Key=bad, Body=b"not gzip")
    found = marker.load(s3, BUCKET)
    assert found.marker.catalog is not None and found.etag is not None
    info = marker.CatalogInfo(5, bad, "desktop", "2030-01-01T00:00:00Z")
    bucket_files.write(
        s3,
        BUCKET,
        bucket_files.MARKER_KEY,
        marker.Marker(catalog=info).to_bytes(),
        content_type=marker.CONTENT_TYPE,
        metadata={},
        replacing=found.etag,
    )
    with pytest.raises(sync.SyncError, match="icedepot rebuild-catalog"):
        sync.sync(s3, BUCKET, folder=laptop, device="laptop")
    assert keys(laptop) == []
    assert BUCKET not in sync.load_records(laptop)


def test_newer_layout_stops(tmp_path: Path, s3: Any) -> None:
    document = {"icedepot": marker.KIND, "layout_version": marker.LAYOUT_VERSION + 1}
    s3.put_object(Bucket=BUCKET, Key=bucket_files.MARKER_KEY, Body=json.dumps(document).encode())
    with pytest.raises(sync.SyncError, match="newer IceDepot"):
        sync.sync(s3, BUCKET, folder=tmp_path)


def test_local_changes_left_for_later_while_locked(tmp_path: Path, s3: Any) -> None:
    add(tmp_path, "a.jpg")
    marker.acquire(s3, BUCKET, device="laptop")
    before = listing(s3, "")
    result = sync.sync(s3, BUCKET, folder=tmp_path, device="desktop")
    assert result.action is sync.Action.BUSY
    assert result.lock is not None and result.lock.device == "laptop"
    assert "in use by laptop" in result.summary()
    assert listing(s3, "") == before
    assert not sync.state_path(tmp_path).exists()


def manifest(s3: Any, batch: str, name: str, sha: str) -> None:
    line = {
        "key": f"data/p/{name}",
        "collection": "p",
        "rel_path": name,
        "size": 3,
        "sha256": sha,
        "mtime_ns": 1,
    }
    s3.put_object(
        Bucket=BUCKET,
        Key=f"_manifests/{batch}.jsonl.gz",
        Body=gzip.compress((json.dumps(line) + "\n").encode()),
        IfNoneMatch="*",
    )


def test_both_changed_merge(tmp_path: Path, s3: Any) -> None:
    desktop, laptop = tmp_path / "desktop", tmp_path / "laptop"
    add(desktop, "a.jpg")
    sync.sync(s3, BUCKET, folder=desktop, device="desktop")
    sync.sync(s3, BUCKET, folder=laptop, device="laptop")
    # The desktop archives b.jpg (object, manifest, snapshot).
    put_data(s3, "a.jpg", SHA)
    put_data(s3, "b.jpg", "cd" * 32)
    manifest(s3, "20261217T100000Z-aaaaaa", "b.jpg", "cd" * 32)
    add(desktop, "b.jpg", "cd" * 32)
    assert sync.sync(s3, BUCKET, folder=desktop, device="desktop").action is sync.Action.UPLOADED
    # The laptop archived c.jpg but saved no snapshot.
    put_data(s3, "c.jpg", "ef" * 32)
    manifest(s3, "20261217T110000Z-bbbbbb", "c.jpg", "ef" * 32)
    add(laptop, "c.jpg", "ef" * 32)
    data_before = listing(s3, "data/")
    manifests_before = listing(s3, "_manifests/")

    result = sync.sync(s3, BUCKET, folder=laptop, device="laptop")
    assert result.action is sync.Action.MERGED
    assert keys(laptop) == ["data/p/a.jpg", "data/p/b.jpg", "data/p/c.jpg"]
    assert result.added == 1
    assert "both had changes: merged them" in result.summary()
    assert result.kept is not None and result.kept.name.startswith("catalog-before-sync-")
    with sqlite3.connect(result.kept) as kept:
        assert sorted(row[0] for row in kept.execute("SELECT key FROM objects")) == [
            "data/p/a.jpg",
            "data/p/c.jpg",
        ]
    assert listing(s3, "data/") == data_before
    assert listing(s3, "_manifests/") == manifests_before
    found = marker.load(s3, BUCKET).marker
    assert found.catalog is not None and found.catalog.snapshot == result.snapshot
    assert found.lock is None
    # The desktop then downloads the merged catalog.
    down = sync.sync(s3, BUCKET, folder=desktop, device="desktop")
    assert down.action is sync.Action.DOWNLOADED
    assert keys(desktop) == ["data/p/a.jpg", "data/p/b.jpg", "data/p/c.jpg"]
    assert sync.sync(s3, BUCKET, folder=laptop).action is sync.Action.UP_TO_DATE


def test_merge_left_for_later_while_locked(tmp_path: Path, s3: Any) -> None:
    desktop, laptop = tmp_path / "desktop", tmp_path / "laptop"
    add(desktop, "a.jpg")
    sync.sync(s3, BUCKET, folder=desktop, device="desktop")
    add(laptop, "c.jpg", "ef" * 32)  # never synced and not empty
    marker.acquire(s3, BUCKET, device="desktop")
    before = listing(s3, "")
    result = sync.sync(s3, BUCKET, folder=laptop, device="laptop")
    assert result.action is sync.Action.BUSY
    assert keys(laptop) == ["data/p/c.jpg"]
    assert listing(s3, "") == before
    assert not list(laptop.glob("catalog-before-sync-*"))


def test_records_tolerate_bad_files(tmp_path: Path) -> None:
    assert sync.load_records(tmp_path) == {}
    sync.state_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
    sync.state_path(tmp_path).write_text("{not json", encoding="utf-8")
    assert sync.load_records(tmp_path) == {}
    good = sync.Record(3, snapshot.snapshot_key(), SHA, "2026-12-17T00:00:00Z")
    document = {
        "icedepot": sync.STATE_KIND,
        "buckets": {
            "good": vars(good),
            "bad-generation": {**vars(good), "generation": -1},
            "bad-key": {**vars(good), "snapshot": "data/a.jpg"},
            "missing": {"generation": 1},
            "not-an-object": 3,
        },
    }
    sync.state_path(tmp_path).write_text(json.dumps(document), encoding="utf-8")
    assert sync.load_records(tmp_path) == {"good": good}
    sync.save_record("other", good, tmp_path)
    assert set(sync.load_records(tmp_path)) == {"good", "other"}
    sync.state_path(tmp_path).write_text(json.dumps({"icedepot": "x"}), encoding="utf-8")
    assert sync.load_records(tmp_path) == {}


def test_record_that_cannot_be_written(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    good = sync.Record(1, snapshot.snapshot_key(), SHA, "2026-12-17T00:00:00Z")
    with pytest.raises(sync.SyncError, match="cannot be written"):
        sync.save_record(BUCKET, good, blocker)


# Snapshots under the lock (specs/catalog-sync: snapshots under the lock merge first)


def archive_on(s3: Any, folder: Path, name: str, sha: str, batch: str, device: str) -> Any:
    """What an archive run does: under the lock, upload a file and its manifest, record it,
    save the snapshot (merging first when needed), release and record it."""
    held = marker.acquire(s3, BUCKET, device=device)
    with held.keep_alive():
        put_data(s3, name, sha)
        manifest(s3, batch, name, sha)
        add(folder, name, sha)
        settled = sync.save_under_lock(s3, BUCKET, held, folder=folder)
    assert held.release(sync.catalog_info(held, settled.saved))
    assert sync.note_released(BUCKET, held, settled.saved, folder=folder)
    return settled


def snapshot_keys(s3: Any, key: str) -> list[str]:
    with snapshot.read(s3, BUCKET, key) as held:
        return sorted(obj.key for obj in held.all_objects())


def test_two_computers_archive_in_turn(tmp_path: Path, s3: Any) -> None:
    """The audit's scenario: no computer's batch is dropped from either catalog."""
    one, two = tmp_path / "one", tmp_path / "two"
    archive_on(s3, one, "seed.jpg", SHA, "20261217T090000Z-000000", "one")
    assert sync.sync(s3, BUCKET, folder=two, device="two").action is sync.Action.DOWNLOADED
    assert sync.sync(s3, BUCKET, folder=one, device="one").action is sync.Action.UP_TO_DATE

    first = archive_on(s3, one, "b1.jpg", "cd" * 32, "20261217T100000Z-111111", "one")
    assert first.merged is None  # nothing newer in the bucket: saved as it is
    data_before = dict(listing(s3, "data/"))
    second = archive_on(s3, two, "b2.jpg", "ef" * 32, "20261217T110000Z-222222", "two")
    assert second.merged is not None  # one saved a newer catalog: merged first
    assert second.merged.added == 1
    assert second.merged.kept is not None
    assert any("merged it first" in line for line in sync.merge_lines(second.merged))
    data_after = dict(listing(s3, "data/"))
    data_after.pop("data/p/b2.jpg")  # the one file this run archived
    assert data_after == data_before  # the merge wrote nothing under data/

    everything = ["data/p/b1.jpg", "data/p/b2.jpg", "data/p/seed.jpg"]
    named = marker.load(s3, BUCKET).marker.catalog
    assert named is not None and named.snapshot == second.saved.key
    assert snapshot_keys(s3, second.saved.key) == everything
    assert keys(two) == everything
    assert sync.sync(s3, BUCKET, folder=one, device="one").action is sync.Action.DOWNLOADED
    assert sync.sync(s3, BUCKET, folder=two, device="two").action is sync.Action.UP_TO_DATE
    assert keys(one) == everything


def test_snapshot_under_the_lock_without_record_merges(tmp_path: Path, s3: Any) -> None:
    one, two = tmp_path / "one", tmp_path / "two"
    archive_on(s3, one, "seed.jpg", SHA, "20261217T090000Z-000000", "one")
    # Two never synced: its first archive keeps the bucket's catalog too.
    second = archive_on(s3, two, "b2.jpg", "ef" * 32, "20261217T110000Z-222222", "two")
    assert second.merged is not None
    assert keys(two) == ["data/p/b2.jpg", "data/p/seed.jpg"]


def test_lost_lock_saves_no_snapshot(tmp_path: Path, s3: Any) -> None:
    add(tmp_path, "a.jpg")
    held = marker.acquire(s3, BUCKET, device="one")
    s3.delete_object(Bucket=BUCKET, Key=bucket_files.MARKER_KEY)
    marker.acquire(s3, BUCKET, device="two")  # another run took the lock over
    with pytest.raises(sync.LockLost, match="no catalog snapshot was saved"):
        sync.save_under_lock(s3, BUCKET, held, folder=tmp_path)
    assert snapshot.list_snapshots(s3, BUCKET) == []
    held.lost = True
    with pytest.raises(sync.LockLost):
        sync.save_under_lock(s3, BUCKET, held, folder=tmp_path)


def test_snapshot_failure_names_the_reason(tmp_path: Path, s3: Any) -> None:
    error = sync.SyncError(f"{sync.SNAPSHOT_NOT_SAVED}S3 refused")
    assert sync.snapshot_problem(error) == "S3 refused"
    assert sync.snapshot_problem(sync.SyncError("other")) == "other"


OTHER = "icedepot-123456789012-eu-west-1"


def add_other(folder: Path, name: str) -> None:
    with catalog.open_catalog(folder) as cat:
        cat.add_object(
            bucket=OTHER,
            key=f"data/p/{name}",
            collection="p",
            rel_path=name,
            size=3,
            sha256="99" * 32,
            mtime_ns=1,
            status=catalog.STATUS_VERIFIED,
        )


def test_two_buckets_on_one_computer(tmp_path: Path, s3: Any) -> None:
    desktop, laptop = tmp_path / "desktop", tmp_path / "laptop"
    add(desktop, "a.jpg")
    add_other(desktop, "x.jpg")
    up = sync.sync(s3, BUCKET, folder=desktop, device="desktop")
    assert up.action is sync.Action.UPLOADED
    assert up.objects == 1
    assert snapshot_keys(s3, str(up.snapshot)) == ["data/p/a.jpg"]  # x.jpg stays home
    # A change in the other bucket is not a change in this one.
    add_other(desktop, "y.jpg")
    assert sync.sync(s3, BUCKET, folder=desktop).action is sync.Action.UP_TO_DATE
    # The laptop holds its own record in the other bucket, then downloads this bucket.
    add_other(laptop, "z.jpg")
    down = sync.sync(s3, BUCKET, folder=laptop, device="laptop")
    assert down.action is sync.Action.DOWNLOADED
    assert keys(laptop) == ["data/p/a.jpg", "data/p/z.jpg"]
    with catalog.open_read_only(laptop) as cat:
        assert cat.object_by_key("data/p/z.jpg", OTHER) is not None
        assert cat.object_by_key("data/p/a.jpg", BUCKET) is not None


def test_older_snapshot_with_two_buckets(tmp_path: Path, s3: Any) -> None:
    """A snapshot from an older IceDepot holds every bucket: only this bucket's rows are used."""
    desktop, laptop = tmp_path / "desktop", tmp_path / "laptop"
    add(desktop, "a.jpg")
    add_other(desktop, "x.jpg")
    with catalog.open_read_only(desktop) as cat:
        whole = cat.image()
    s3.put_object(Bucket=BUCKET, Key=snapshot.snapshot_key(), Body=gzip.compress(whole))
    add_other(laptop, "z.jpg")
    result = sync.sync(s3, BUCKET, folder=laptop, device="laptop")
    assert result.action is sync.Action.DOWNLOADED
    assert keys(laptop) == ["data/p/a.jpg", "data/p/z.jpg"]


def test_merge_leaves_out_planted_thumbnail_keys(tmp_path: Path, s3: Any) -> None:
    """M5/M6 audit, H1: rows naming another file's key, from a manifest or already in the
    local catalog, are not kept by a merge and are listed as warnings."""
    desktop, laptop = tmp_path / "desktop", tmp_path / "laptop"
    add(desktop, "a.jpg")
    sync.sync(s3, BUCKET, folder=desktop, device="desktop")
    sync.sync(s3, BUCKET, folder=laptop, device="laptop")
    put_data(s3, "a.jpg", SHA)
    put_data(s3, "b.jpg", "cd" * 32)
    line = {
        "type": "object",
        "key": "data/p/b.jpg",
        "collection": "p",
        "rel_path": "b.jpg",
        "size": 3,
        "sha256": "cd" * 32,
        "mtime_ns": 1,
        "thumbs": [{"variant": "s256", "key": "data/p/a.jpg", "bytes": 1}],
    }
    s3.put_object(
        Bucket=BUCKET,
        Key="_manifests/20261217T100000Z-aaaaaa.jsonl.gz",
        Body=gzip.compress((json.dumps(line) + "\n").encode()),
        IfNoneMatch="*",
    )
    add(desktop, "b.jpg", "cd" * 32)
    assert sync.sync(s3, BUCKET, folder=desktop, device="desktop").action is sync.Action.UPLOADED
    put_data(s3, "c.jpg", "ef" * 32)
    manifest(s3, "20261217T110000Z-bbbbbb", "c.jpg", "ef" * 32)
    add(laptop, "c.jpg", "ef" * 32)
    with catalog.open_catalog(laptop) as cat:
        c = cat.object_by_key("data/p/c.jpg", BUCKET)
        assert c is not None
        cat.add_thumb(c.id, "p1600", "data/p/a.jpg", 1)  # planted before this fix

    result = sync.sync(s3, BUCKET, folder=laptop, device="laptop")
    assert result.action is sync.Action.MERGED
    warnings = "\n".join(result.warnings)
    assert "data/p/b.jpg: thumbnail record with an unexpected key, not kept: s256" in warnings
    assert (
        "Thumbnail record with an unexpected key, not kept: data/p/c.jpg: p1600 data/p/a.jpg"
        in result.warnings
    )
    with catalog.open_read_only(laptop) as cat:
        for obj in cat.all_objects():
            assert all(t.key.startswith("_thumbs/") for t in cat.thumbs_for(obj.id))


def record_of_a_delete(s3: Any, name: str) -> None:
    """What another computer leaves when it is cut off after a delete, before it saves a catalog."""
    gone = [{"key": f"data/p/{name}"}]
    deletions.write(s3, BUCKET, datetime.now(UTC), "laptop", objects=gone)
    s3.delete_object(Bucket=BUCKET, Key=f"data/p/{name}")


def two_files(s3: Any, folder: Path) -> None:
    for name in ("a.jpg", "b.jpg"):
        put_data(s3, name, SHA)
        add(folder, name)
    assert sync.sync(s3, BUCKET, folder=folder).action is sync.Action.UPLOADED


def test_a_look_tells_whether_something_is_new(tmp_path: Path, s3: Any) -> None:
    one, two = tmp_path / "one", tmp_path / "two"
    assert not sync.look(s3, BUCKET, folder=one)  # never synced
    two_files(s3, one)
    assert sync.look(s3, BUCKET, folder=one)
    sync.sync(s3, BUCKET, folder=two)
    put_data(s3, "c.jpg", "cd" * 32)
    add(two, "c.jpg", "cd" * 32)
    sync.sync(s3, BUCKET, folder=two)
    assert not sync.look(s3, BUCKET, folder=one) and sync.look(s3, BUCKET, folder=two)
    s3.delete_object(Bucket=BUCKET, Key="icedepot.json")
    s3.put_object(Bucket=BUCKET, Key="icedepot.json", Body=b"{")
    with pytest.raises(sync.SyncError):
        sync.look(s3, BUCKET, folder=two)


def test_a_delete_that_was_cut_off_is_taken_in(tmp_path: Path, s3: Any) -> None:
    two_files(s3, tmp_path)
    record_of_a_delete(s3, "a.jpg")
    assert not sync.look(s3, BUCKET, folder=tmp_path)
    held = marker.acquire(s3, BUCKET, device="laptop")
    busy = sync.sync(s3, BUCKET, folder=tmp_path)
    assert busy.action is sync.Action.BUSY and "in use by laptop" in busy.summary()
    held.release(None)
    assert sync.sync(s3, BUCKET, folder=tmp_path).action is sync.Action.MERGED
    assert keys(tmp_path) == ["data/p/b.jpg"]
    assert sync.look(s3, BUCKET, folder=tmp_path)
    assert sync.sync(s3, BUCKET, folder=tmp_path).action is UP_TO_DATE


def test_a_record_that_changes_nothing_is_counted(tmp_path: Path, s3: Any) -> None:
    """The delete was cut off before the first file went: one merge, not one at each sync."""
    two_files(s3, tmp_path)
    deletions.write(s3, BUCKET, datetime.now(UTC), "laptop", objects=[{"key": "data/p/a.jpg"}])
    assert sync.sync(s3, BUCKET, folder=tmp_path).action is sync.Action.MERGED
    assert keys(tmp_path) == ["data/p/a.jpg", "data/p/b.jpg"]
    assert sync.look(s3, BUCKET, folder=tmp_path)
    assert sync.sync(s3, BUCKET, folder=tmp_path).action is UP_TO_DATE


def test_a_catalog_removed_by_hand_is_saved_again(tmp_path: Path, s3: Any) -> None:
    two_files(s3, tmp_path)
    record_of_a_delete(s3, "a.jpg")
    sync.sync(s3, BUCKET, folder=tmp_path)
    for snap in snapshot.list_snapshots(s3, BUCKET):
        s3.delete_object(Bucket=BUCKET, Key=snap.key)
    assert not sync.look(s3, BUCKET, folder=tmp_path)
    assert sync.sync(s3, BUCKET, folder=tmp_path).action is sync.Action.MERGED
    assert sync.look(s3, BUCKET, folder=tmp_path)


@pytest.mark.parametrize("computer", ["new", "behind", "lost its catalog"])
def test_a_cut_off_delete_is_merged_into_the_catalog_of_the_bucket(
    tmp_path: Path, s3: Any, computer: str
) -> None:
    """Not into an older one: the manifests do not tell the folder and the result of a run."""
    one, two = tmp_path / "one", tmp_path / "two"
    run, report = "20261225T100000Z-aaaaaa", '{"counts": {"failed": 1}}'
    two_files(s3, one)
    if computer == "behind":
        sync.sync(s3, BUCKET, folder=two)
    with catalog.open_catalog(one) as cat:
        cat.start_batch(run, "/Users/me/Pictures", "p", bucket=BUCKET)
        cat.finish_batch(run, files=1, size=3, report=report)
    archive_on(s3, one, "c.jpg", "cd" * 32, run, "desktop")
    if computer == "lost its catalog":
        sync.sync(s3, BUCKET, folder=two)
        catalog.catalog_path(two).unlink()
    record_of_a_delete(s3, "a.jpg")
    assert sync.sync(s3, BUCKET, folder=two).action is sync.Action.MERGED
    assert keys(two) == ["data/p/b.jpg", "data/p/c.jpg"]
    with catalog.open_read_only(two) as cat:
        assert cat.query("SELECT source, report FROM batches") == [("/Users/me/Pictures", report)]


@pytest.mark.parametrize("deleting", [False, True])
def test_a_run_here_takes_in_a_delete_that_was_cut_off(
    tmp_path: Path, s3: Any, deleting: bool
) -> None:
    two_files(s3, tmp_path)
    record_of_a_delete(s3, "a.jpg")
    held = marker.acquire(s3, BUCKET)
    assert sync.missed_delete(s3, BUCKET, held)
    if deleting:  # it looks at the start, before its own records
        with catalog.open_catalog(tmp_path) as cat:
            assert sync.settle(s3, BUCKET, held, cat, folder=tmp_path)
    settled = sync.save_under_lock(s3, BUCKET, held, folder=tmp_path, deleting=deleting)
    assert (settled.merged is None) is deleting
    assert keys(tmp_path) == ["data/p/b.jpg"]
    held.release(sync.catalog_info(held, settled.saved))
    sync.note_released(BUCKET, held, settled.saved, folder=tmp_path)
    assert sync.look(s3, BUCKET, folder=tmp_path)


def test_a_catalog_of_an_older_version_does_not_say_which_deletes_it_knows(
    tmp_path: Path, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_files(s3, tmp_path)
    monkeypatch.setattr(snapshot, "taken_in", lambda _answer: None)
    assert sync.look(s3, BUCKET, folder=tmp_path)
    record_of_a_delete(s3, "a.jpg")  # S3 received it after the catalog, or in the same second
    assert not sync.look(s3, BUCKET, folder=tmp_path)
    monkeypatch.setattr(deletions, "recorded", lambda *_: (1, "2020-01-01T00:00:00+00:00"))
    assert sync.look(s3, BUCKET, folder=tmp_path)


def test_a_look_that_gets_no_answer_does_not_say_all_is_known(
    tmp_path: Path, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_files(s3, tmp_path)
    record_of_a_delete(s3, "a.jpg")
    refused = ClientError({"Error": {"Code": "SlowDown"}}, "ListObjectsV2")

    def fails(*_: object, **__: object) -> None:
        raise refused

    with monkeypatch.context() as patch:
        patch.setattr(deletions, "recorded", fails)
        with pytest.raises(sync.SyncError, match="deletion records could not be listed"):
            sync.look(s3, BUCKET, folder=tmp_path)
    monkeypatch.setattr(s3, "head_object", fails)
    with pytest.raises(sync.SyncError, match="catalog could not be read"):
        sync.look(s3, BUCKET, folder=tmp_path)
