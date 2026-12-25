# SPDX-License-Identifier: Apache-2.0
"""Catalog snapshots in the bucket: specs/catalog-snapshots. moto and temporary folders only."""

from __future__ import annotations

import gzip
import hashlib
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from moto import mock_aws

from icedepot.core import catalog, snapshot, storage
from icedepot.core.catalog import STATUS_VERIFIED
from tests.s3_checksums import BUCKET, REGION, make_bucket

MOMENT = datetime(2026, 12, 17, 6, 42, 9, tzinfo=UTC)


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        yield client


@pytest.fixture
def cat(tmp_path: Path) -> Iterator[catalog.Catalog]:
    with catalog.open_catalog(tmp_path / "app") as opened:
        yield opened


def add(cat: catalog.Catalog, name: str, sha: str = "a" * 64) -> None:
    cat.add_object(
        key=f"data/photos/{name}",
        collection="photos",
        rel_path=name,
        size=10,
        sha256=sha,
        mtime_ns=1,
        status=STATUS_VERIFIED,
        bucket=BUCKET,
    )


def keys(s3: Any, prefix: str = "") -> list[str]:
    answer = s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix)
    return sorted(item["Key"] for item in answer.get("Contents", []))


def refuse(s3: Any, operation: str, code: str = "AccessDenied") -> None:
    def fail(**_: Any) -> None:
        raise ClientError({"Error": {"Code": code, "Message": "no"}}, operation)

    s3.meta.events.register(f"before-call.s3.{operation}", fail)


def test_snapshot_key() -> None:
    key = snapshot.snapshot_key(MOMENT)
    assert key.startswith("_catalog/catalog-20261217T064209Z-")
    assert key.endswith(".sqlite.gz")
    assert snapshot.is_snapshot_key(key)
    assert snapshot.Snapshot(key, 1).saved_at == "2026-12-17T06:42:09+00:00"
    assert not snapshot.is_snapshot_key("_catalog/notes.txt")
    assert not snapshot.is_snapshot_key("data/_catalog/catalog-20261217T064209Z-abcdef.sqlite.gz")


def test_snapshot_saved(s3: Any, cat: catalog.Catalog) -> None:
    add(cat, "a.jpg")
    add(cat, "b.jpg", "b" * 64)
    saved = snapshot.save(s3, BUCKET, cat, now=MOMENT)
    assert not saved.unchanged
    assert saved.removed == []
    assert keys(s3) == [saved.key]
    head = s3.head_object(Bucket=BUCKET, Key=saved.key)
    assert head.get("StorageClass", "STANDARD") == "STANDARD"
    assert head["ContentType"] == "application/gzip"
    image = gzip.decompress(s3.get_object(Bucket=BUCKET, Key=saved.key)["Body"].read())
    assert head["Metadata"] == {
        "icedepot-sha256": hashlib.sha256(image).hexdigest(),
        "icedepot-catalog-version": str(catalog.SCHEMA_VERSION),
        "icedepot-objects": "2",
        "icedepot-generation": "1",
        "icedepot-deletions": "0",
        "icedepot-schema": storage.LAYOUT_VERSION,
    }
    assert saved.generation == 1
    with catalog.from_image(image) as copy:
        assert copy.object_count() == 2


def test_unchanged_catalog_is_not_saved_again(s3: Any, cat: catalog.Catalog) -> None:
    add(cat, "a.jpg")
    first = snapshot.save(s3, BUCKET, cat, now=MOMENT)
    again = snapshot.save(s3, BUCKET, cat, now=MOMENT + timedelta(seconds=5))
    assert again.unchanged
    assert again.key == first.key
    assert keys(s3) == [first.key]
    add(cat, "b.jpg", "b" * 64)
    changed = snapshot.save(s3, BUCKET, cat, now=MOMENT + timedelta(seconds=9))
    assert not changed.unchanged
    assert len(keys(s3)) == 2


def test_the_newest_10_are_kept(s3: Any, cat: catalog.Catalog) -> None:
    s3.put_object(Bucket=BUCKET, Key="_catalog/notes.txt", Body=b"mine")
    s3.put_object(Bucket=BUCKET, Key="data/photos/a.jpg", Body=b"x")
    for number in range(10):
        add(cat, f"{number}.jpg", f"{number:064x}")
        snapshot.save(s3, BUCKET, cat, now=MOMENT + timedelta(minutes=number))
    first = snapshot.list_snapshots(s3, BUCKET)[0].key
    assert len(snapshot.list_snapshots(s3, BUCKET)) == 10
    add(cat, "last.jpg", "f" * 64)
    saved = snapshot.save(s3, BUCKET, cat, now=MOMENT + timedelta(hours=2))
    assert saved.removed == [first]
    left = snapshot.list_snapshots(s3, BUCKET)
    assert len(left) == 10
    assert first not in {snap.key for snap in left}
    assert left[-1].key == saved.key
    assert "_catalog/notes.txt" in keys(s3)
    assert "data/photos/a.jpg" in keys(s3)


def test_keep_fewer(s3: Any, cat: catalog.Catalog) -> None:
    for number in range(3):
        add(cat, f"{number}.jpg", f"{number:064x}")
        snapshot.save(s3, BUCKET, cat, keep=2, now=MOMENT + timedelta(minutes=number))
    assert len(snapshot.list_snapshots(s3, BUCKET)) == 2


def test_failed_removal_is_reported_not_fatal(s3: Any, cat: catalog.Catalog) -> None:
    add(cat, "a.jpg")
    snapshot.save(s3, BUCKET, cat, now=MOMENT)
    add(cat, "b.jpg", "b" * 64)
    refuse(s3, "DeleteObject")
    saved = snapshot.save(s3, BUCKET, cat, keep=1, now=MOMENT + timedelta(minutes=1))
    assert saved.removed == []
    assert saved.removal_error is not None and "AccessDenied" in saved.removal_error
    assert len(snapshot.list_snapshots(s3, BUCKET)) == 2


def test_delete_refuses_anything_but_a_snapshot(s3: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key="data/photos/a.jpg", Body=b"x")
    for key in ("data/photos/a.jpg", "_catalog/notes.txt", "_manifests/b.jsonl.gz"):
        with pytest.raises(snapshot.SnapshotError, match="not a catalog snapshot"):
            snapshot.delete_snapshot(s3, BUCKET, key)
    assert keys(s3) == ["data/photos/a.jpg"]


def test_save_refused(s3: Any, cat: catalog.Catalog) -> None:
    refuse(s3, "PutObject")
    with pytest.raises(snapshot.SnapshotError, match="AccessDenied"):
        snapshot.save(s3, BUCKET, cat, now=MOMENT)


def test_save_never_overwrites(
    s3: Any, cat: catalog.Catalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    taken = "_catalog/catalog-20261217T064209Z-abcdef.sqlite.gz"
    s3.put_object(Bucket=BUCKET, Key=taken, Body=b"older")
    monkeypatch.setattr(snapshot, "snapshot_key", lambda now=None: taken)
    with pytest.raises(snapshot.SnapshotError, match="PreconditionFailed"):
        snapshot.save(s3, BUCKET, cat, now=MOMENT)
    assert s3.get_object(Bucket=BUCKET, Key=taken)["Body"].read() == b"older"


def test_list_refused(s3: Any) -> None:
    refuse(s3, "ListObjectsV2")
    with pytest.raises(snapshot.SnapshotError, match="list the catalog snapshots"):
        snapshot.list_snapshots(s3, BUCKET)


def test_offline(s3: Any, cat: catalog.Catalog) -> None:
    def fail(**_: Any) -> None:
        raise EndpointConnectionError(endpoint_url="https://s3.amazonaws.com")

    s3.meta.events.register("before-call.s3.ListObjectsV2", fail)
    with pytest.raises(snapshot.SnapshotError, match="could not be reached"):
        snapshot.save(s3, BUCKET, cat)


def test_read_back(s3: Any, cat: catalog.Catalog) -> None:
    add(cat, "a.jpg")
    saved = snapshot.save(s3, BUCKET, cat, now=MOMENT)
    with snapshot.read(s3, BUCKET, saved.key) as copy:
        assert copy.object_by_key("data/photos/a.jpg", bucket=BUCKET) is not None


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (b"not gzip", "not a gzip file"),
        (gzip.compress(b"x" * 100)[:-10], "cut short"),
        (gzip.compress(b"not a database" * 100), "not a usable IceDepot catalog"),
    ],
    # gzip writes the time into its header, so names made from the bodies would change.
    ids=["not gzip", "cut short", "not a catalog"],
)
def test_read_refuses_bad_snapshots(s3: Any, body: bytes, message: str) -> None:
    key = snapshot.snapshot_key(MOMENT)
    s3.put_object(Bucket=BUCKET, Key=key, Body=body)
    with pytest.raises(snapshot.SnapshotError, match=message):
        snapshot.read(s3, BUCKET, key)


def test_read_refuses_too_large(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    key = snapshot.snapshot_key(MOMENT)
    s3.put_object(Bucket=BUCKET, Key=key, Body=gzip.compress(b"x" * 5000))
    monkeypatch.setattr(snapshot, "MAX_IMAGE_BYTES", 1000)
    with pytest.raises(snapshot.SnapshotError, match="larger than"):
        snapshot.read(s3, BUCKET, key)


def test_read_refuses_other_names_and_missing(s3: Any) -> None:
    with pytest.raises(snapshot.SnapshotError, match="not a catalog snapshot name"):
        snapshot.read(s3, BUCKET, "data/photos/a.jpg")
    with pytest.raises(snapshot.SnapshotError, match="NoSuchKey"):
        snapshot.read(s3, BUCKET, snapshot.snapshot_key(MOMENT))


def test_new_snapshots_get_the_next_generation(s3: Any, cat: catalog.Catalog) -> None:
    add(cat, "a.jpg")
    first = snapshot.save(s3, BUCKET, cat, now=MOMENT)
    add(cat, "b.jpg", "b" * 64)
    second = snapshot.save(s3, BUCKET, cat, now=MOMENT + timedelta(seconds=1))
    assert (first.generation, second.generation) == (1, 2)
    head = s3.head_object(Bucket=BUCKET, Key=second.key)
    assert head["Metadata"]["icedepot-generation"] == "2"


def test_generation_follows_the_marker_and_the_newest_snapshot(
    s3: Any, cat: catalog.Catalog
) -> None:
    add(cat, "a.jpg")
    first = snapshot.save(s3, BUCKET, cat, now=MOMENT, generation_after=4)
    assert first.generation == 5
    add(cat, "b.jpg", "b" * 64)
    # icedepot.json lost (generation 0): the newest snapshot still says 5.
    second = snapshot.save(s3, BUCKET, cat, now=MOMENT + timedelta(seconds=1))
    assert second.generation == 6


def test_unchanged_catalog_keeps_its_generation(s3: Any, cat: catalog.Catalog) -> None:
    add(cat, "a.jpg")
    first = snapshot.save(s3, BUCKET, cat, now=MOMENT, generation_after=2)
    again = snapshot.save(s3, BUCKET, cat, generation_after=3)
    assert again.unchanged
    assert (first.generation, again.generation) == (3, 3)
