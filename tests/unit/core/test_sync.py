# SPDX-License-Identifier: Apache-2.0
"""Catalog sync between computers: specs/catalog-sync. moto and temporary folders only."""

from __future__ import annotations

import gzip
import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws

from icedepot.core import bucket_files, catalog, marker, snapshot, storage, sync
from tests.s3_checksums import BUCKET, REGION, make_bucket

SHA = "ab" * 32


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
    assert "saved by desktop" in result.summary()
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
