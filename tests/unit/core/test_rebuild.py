# SPDX-License-Identifier: Apache-2.0
"""Rebuilding the catalog from the bucket: specs/catalog-snapshots. moto and temporary folders."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from icedepot.core import (
    archive,
    archive_delete,
    audit,
    catalog,
    deletions,
    media,
    plan,
    rebuild,
    report,
    scanner,
    snapshot,
    storage,
)
from icedepot.core.catalog import STATUS_MISSING, STATUS_UPLOADING, STATUS_VERIFIED
from tests.media_fixtures import photo
from tests.s3_checksums import BUCKET, REGION, emulate_checksums, make_bucket

KEY = "data/photos/a.txt"
MOMENT = datetime(2026, 12, 17, 6, 42, 9, tzinfo=UTC)


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        emulate_checksums(client)
        yield client


def write(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def archive_folder(
    folder: Path, s3: Any, cat: catalog.Catalog, collection: str = "photos"
) -> archive.ArchiveResult:
    hashes = scanner.hash_files(scanner.scan(folder))
    archive_plan = plan.build_plan(hashes, collection, cat, bucket=BUCKET)
    result = archive.carry_out(
        archive_plan, s3, BUCKET, cat, source=folder, part_size=storage.MIN_PART_SIZE
    )
    assert result.ok
    return result


def versions(s3: Any) -> list[tuple[str, str]]:
    answer = s3.list_object_versions(Bucket=BUCKET)
    found = [(v["Key"], v["VersionId"]) for v in answer.get("Versions", [])]
    found += [(m["Key"], m["VersionId"]) for m in answer.get("DeleteMarkers", [])]
    return sorted(found)


def rows(cat: catalog.Catalog) -> list[tuple[object, ...]]:
    return [
        (obj.key, obj.collection, obj.rel_path, obj.size, obj.sha256, obj.mtime_ns, obj.status)
        for obj in cat.all_objects()
    ]


def safe_files(folder: Path, cat: catalog.Catalog) -> list[str]:
    result = report.build(scanner.scan(folder), "photos", cat, bucket=BUCKET)
    return sorted(item.rel_path for item in result.safe)


@pytest.fixture
def archived(tmp_path: Path, s3: Any) -> tuple[Path, catalog.Catalog]:
    folder = tmp_path / "photos"
    write(folder / "a.txt", b"0123456789")
    write(folder / "copy" / "a.txt", b"0123456789")
    write(folder / "b.txt", b"abc")
    photo(folder / "c.jpg", taken="2019:07:14 16:12:33", offset="+07:00")
    cat = catalog.open_catalog(tmp_path / "app")
    archive_folder(folder, s3, cat)
    return folder, cat


def test_lost_catalog_rebuilt_from_manifests(
    archived: tuple[Path, catalog.Catalog], s3: Any
) -> None:
    folder, cat = archived
    before = versions(s3)
    result = rebuild.rebuild(s3, BUCKET)
    rebuilt = result.catalog
    assert result.base is None
    assert result.manifests_read == 1
    assert result.objects_from_manifests == 3
    assert result.aliases == 1
    assert result.recovered == 0
    assert result.clean
    assert rows(rebuilt) == rows(cat)
    assert rebuilt.batch_ids() == cat.batch_ids()
    batch_id = next(iter(cat.batch_ids()))
    batch = rebuilt.batch(batch_id)
    assert batch is not None
    assert batch.bucket == BUCKET
    assert batch.files == 3
    assert batch.source == rebuild.REBUILT_SOURCE
    assert batch.started_at == f"{batch_id[0:4]}-{batch_id[4:6]}-{batch_id[6:8]}T" + (
        f"{batch_id[9:11]}:{batch_id[11:13]}:{batch_id[13:15]}+00:00"
    )
    assert json.loads(batch.report or "{}") == {"rebuilt_from": f"_manifests/{batch_id}.jsonl.gz"}
    original = cat.object_by_key("data/photos/c.jpg", bucket=BUCKET)
    copy = rebuilt.object_by_key("data/photos/c.jpg", bucket=BUCKET)
    assert original is not None and copy is not None
    original_media = cat.media_for(original.id)
    assert original_media is not None
    assert rebuilt.media_for(copy.id) == dataclasses.replace(original_media, object_id=copy.id)
    assert [(t.variant, t.key, t.bytes) for t in rebuilt.thumbs_for(copy.id)] == [
        (t.variant, t.key, t.bytes) for t in cat.thumbs_for(original.id)
    ]
    assert (
        safe_files(folder, rebuilt)
        == safe_files(folder, cat)
        == [
            "a.txt",
            "b.txt",
            "c.jpg",
            "copy/a.txt",
        ]
    )
    assert versions(s3) == before
    cat.close()


def test_snapshot_is_the_base_and_later_batches_are_added(
    tmp_path: Path, archived: tuple[Path, catalog.Catalog], s3: Any
) -> None:
    folder, cat = archived
    saved = snapshot.save(s3, BUCKET, cat, now=MOMENT)
    write(folder / "later.txt", b"later")
    archive_folder(folder, s3, cat)  # this run stopped before its snapshot
    result = rebuild.rebuild(s3, BUCKET)
    assert result.base == saved.key
    assert result.manifests_read == 1  # only the later batch
    assert result.objects_from_manifests == 1
    assert rows(result.catalog) == rows(cat)
    assert result.catalog.batch_ids() == cat.batch_ids()
    assert result.clean
    cat.close()


def test_from_manifests_ignores_snapshots(archived: tuple[Path, catalog.Catalog], s3: Any) -> None:
    _, cat = archived
    snapshot.save(s3, BUCKET, cat, now=MOMENT)
    result = rebuild.rebuild(s3, BUCKET, use_snapshots=False)
    assert result.base is None
    assert result.manifests_read == 1
    assert rows(result.catalog) == rows(cat)
    cat.close()


def test_damaged_newest_snapshot_is_skipped(
    archived: tuple[Path, catalog.Catalog], s3: Any
) -> None:
    _, cat = archived
    good = snapshot.save(s3, BUCKET, cat, now=MOMENT)
    bad = snapshot.snapshot_key(MOMENT + timedelta(hours=1))
    s3.put_object(Bucket=BUCKET, Key=bad, Body=b"not gzip")
    result = rebuild.rebuild(s3, BUCKET)
    assert result.base == good.key
    assert len(result.unusable_snapshots) == 1
    assert result.unusable_snapshots[0].startswith(bad)
    assert not result.clean
    assert rows(result.catalog) == rows(cat)
    cat.close()


def test_named_snapshot(archived: tuple[Path, catalog.Catalog], s3: Any) -> None:
    _, cat = archived
    first = snapshot.save(s3, BUCKET, cat, now=MOMENT)
    cat.add_alias(1, "photos", "elsewhere/a.txt")
    snapshot.save(s3, BUCKET, cat, now=MOMENT + timedelta(minutes=1))
    result = rebuild.rebuild(s3, BUCKET, snapshot_key=first.key)
    assert result.base == first.key
    assert not result.catalog.has_alias(1, "photos", "elsewhere/a.txt")
    with pytest.raises(rebuild.RebuildError, match="cannot be used"):
        rebuild.rebuild(s3, BUCKET, snapshot_key=snapshot.snapshot_key(MOMENT))
    cat.close()


def test_recovered_from_object_metadata(tmp_path: Path, s3: Any) -> None:
    """A run that stopped after S3 stored the files and before the manifest."""
    jpg = photo(tmp_path / "in" / "trip" / "a.jpg", taken="2019:07:14 16:12:33", offset="+07:00")
    txt = write(tmp_path / "in" / "b.txt", b"hello")
    for path, key, captured in (
        (jpg, "data/photos/trip/a.jpg", "2019-07-14T16:12:33+07:00"),
        (txt, "data/photos/b.txt", None),
    ):
        data = path.read_bytes()
        stat = path.stat()
        storage.upload(
            s3,
            BUCKET,
            key,
            path,
            sha256=hashlib.sha256(data).hexdigest(),
            size=len(data),
            mtime_ns=stat.st_mtime_ns,
            batch_id="20261217T064209Z-abcdef",
            captured=captured,
        )
    jpg_sha = hashlib.sha256(jpg.read_bytes()).hexdigest()
    storage.put_thumbnail(s3, BUCKET, jpg_sha, "s256", b"thumb")
    s3.put_object(Bucket=BUCKET, Key="data/photos/plain.txt", Body=b"no metadata")
    result = rebuild.rebuild(s3, BUCKET)
    rebuilt = result.catalog
    assert result.recovered == 2
    assert result.unrecoverable == ["data/photos/plain.txt"]
    assert result.thumbnails_matched == 1
    found = rebuilt.object_by_key("data/photos/trip/a.jpg", bucket=BUCKET)
    assert found is not None
    assert (found.collection, found.rel_path, found.sha256, found.status) == (
        "photos",
        "trip/a.jpg",
        jpg_sha,
        STATUS_VERIFIED,
    )
    assert found.mtime_ns == jpg.stat().st_mtime_ns
    assert found.batch_id == "20261217T064209Z-abcdef"
    media = rebuilt.media_for(found.id)
    assert media is not None
    assert (media.kind, media.captured_at, media.captured_from) == (
        "photo",
        "2019-07-14T16:12:33+07:00",
        "exif",
    )
    assert [(t.variant, t.bytes) for t in rebuilt.thumbs_for(found.id)] == [("s256", 5)]
    other = rebuilt.object_by_key("data/photos/b.txt", bucket=BUCKET)
    assert other is not None and rebuilt.media_for(other.id) is None
    batch = rebuilt.batch("20261217T064209Z-abcdef")
    assert batch is not None
    assert json.loads(batch.report or "{}") == {"rebuilt_from": "object metadata"}
    assert batch.started_at == "2026-12-17T06:42:09+00:00"


def test_missing_objects_are_marked(archived: tuple[Path, catalog.Catalog], s3: Any) -> None:
    folder, cat = archived
    snapshot.save(s3, BUCKET, cat, now=MOMENT)
    s3.delete_object(Bucket=BUCKET, Key="data/photos/b.txt")
    result = rebuild.rebuild(s3, BUCKET)
    assert result.missing == ["data/photos/b.txt"]
    found = result.catalog.object_by_key("data/photos/b.txt", bucket=BUCKET)
    assert found is not None and found.status == STATUS_MISSING
    assert "b.txt" not in safe_files(folder, result.catalog)
    cat.close()


def put_manifest(s3: Any, batch_id: str, lines: list[object]) -> None:
    body = storage.gzip_bytes("".join(json.dumps(line) + "\n" for line in lines).encode("utf-8"))
    s3.put_object(Bucket=BUCKET, Key=f"_manifests/{batch_id}.jsonl.gz", Body=body)


def test_bad_manifests_and_lines_are_listed(s3: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key="data/photos/a.txt", Body=b"x")
    good = {
        "type": "object",
        "key": "data/photos/a.txt",
        "collection": "photos",
        "rel_path": "a.txt",
        "size": 1,
        "sha256": "a" * 64,
        "mtime_ns": 5,
        "crc64nvme": "AAAAAAAAAAA=",
        "version_id": None,
        "storage_class": "DEEP_ARCHIVE",
        "media": {"kind": "spaceship"},
        "thumbs": [{"variant": "s256", "key": "k", "bytes": "big"}],
    }
    put_manifest(
        s3,
        "20261217T064209Z-aaaaaa",
        [
            good,
            dict(good, sha256="not hex"),
            {"type": "unknown"},
            ["not", "an", "object"],
            {
                "type": "alias",
                "key": "data/photos/gone.txt",
                "collection": "photos",
                "rel_path": "b.txt",
                "mtime_ns": 1,
            },
            {
                "type": "alias",
                "key": "data/photos/a.txt",
                "collection": "photos",
                "rel_path": "c.txt",
                "mtime_ns": "soon",
            },
        ],
    )
    put_manifest(s3, "20261217T064210Z-bbbbbb", [good])  # same key again: kept once
    s3.put_object(Bucket=BUCKET, Key="_manifests/20261217T070000Z-cccccc.jsonl.gz", Body=b"junk")
    s3.put_object(Bucket=BUCKET, Key="_manifests/readme.txt", Body=b"not a manifest")
    result = rebuild.rebuild(s3, BUCKET)
    rebuilt = result.catalog
    assert result.manifests_read == 2
    assert result.objects_from_manifests == 1
    assert rebuilt.object_count() == 1
    found = rebuilt.object_by_key("data/photos/a.txt", bucket=BUCKET)
    assert found is not None
    assert rebuilt.media_for(found.id) is None
    assert rebuilt.thumbs_for(found.id) == []
    problems = "\n".join(result.problems)
    assert "aaaaaa.jsonl.gz line 2: missing or wrong field" in problems
    assert "line 3" in problems and "line 4" in problems and "line 6" in problems
    assert "cccccc.jsonl.gz: not a valid manifest" in problems
    assert "its object data/photos/gone.txt is not in" in problems
    assert not result.clean


def test_manifest_with_media_values(s3: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key="data/v/a.mov", Body=b"x")
    put_manifest(
        s3,
        "batch-without-time",
        [
            {
                "type": "object",
                "key": "data/v/a.mov",
                "collection": "v",
                "rel_path": "a.mov",
                "size": 1,
                "sha256": "b" * 64,
                "mtime_ns": 5,
                "media": {
                    "kind": "video",
                    "captured_at": "2020-01-02T03:04:05Z",
                    "captured_from": "video",
                    "width": 1920,
                    "height": True,
                    "duration_s": 3,
                    "lat": "north",
                    "lon": 2.5,
                },
                "thumbs": [
                    {
                        "variant": "poster",
                        "key": storage.thumbnail_key("b" * 64, "poster"),
                        "bytes": 9,
                    }
                ],
            }
        ],
    )
    result = rebuild.rebuild(s3, BUCKET)
    rebuilt = result.catalog
    found = rebuilt.object_by_key("data/v/a.mov", bucket=BUCKET)
    assert found is not None
    media = rebuilt.media_for(found.id)
    assert media is not None
    assert (media.kind, media.width, media.height, media.duration_s, media.lat, media.lon) == (
        "video",
        1920,
        None,
        3.0,
        None,
        2.5,
    )
    assert [t.variant for t in rebuilt.thumbs_for(found.id)] == ["poster"]
    batch = rebuilt.batch("batch-without-time")
    assert batch is not None and batch.started_at.startswith("20")
    assert result.clean


def test_listing_refused(s3: Any) -> None:
    def fail(**_: Any) -> None:
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "ListObjectsV2")

    s3.meta.events.register("before-call.s3.ListObjectsV2", fail)
    with pytest.raises(rebuild.RebuildError):
        rebuild.rebuild(s3, BUCKET)
    with pytest.raises(rebuild.RebuildError):
        rebuild.rebuild(s3, BUCKET, use_snapshots=False)


def test_manifest_that_cannot_be_read(s3: Any) -> None:
    put_manifest(s3, "20261217T064209Z-aaaaaa", [])

    def fail(**_: Any) -> None:
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "GetObject")

    s3.meta.events.register("before-call.s3.GetObject", fail)
    result = rebuild.rebuild(s3, BUCKET)
    assert result.problems and "cannot be read" in result.problems[0]
    assert result.manifests_read == 0


def test_object_that_cannot_be_checked(s3: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key="data/photos/a.txt", Body=b"x")

    def fail(**_: Any) -> None:
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "HeadObject")

    s3.meta.events.register("before-call.s3.HeadObject", fail)
    result = rebuild.rebuild(s3, BUCKET)
    assert result.problems and "cannot be checked" in result.problems[0]
    assert result.catalog.object_count() == 0


def test_bad_key_shapes_are_unrecoverable(s3: Any) -> None:
    meta = {
        storage.META_SHA256: "c" * 64,
        storage.META_MTIME: "1",
        storage.META_BATCH: "B",
        storage.META_SCHEMA: "1",
    }
    s3.put_object(Bucket=BUCKET, Key="data/no-collection.txt", Body=b"x", Metadata=meta)
    s3.put_object(
        Bucket=BUCKET,
        Key="data/photos/bad-time.txt",
        Body=b"x",
        Metadata=dict(meta, **{storage.META_MTIME: "yesterday"}),
    )
    s3.put_object(Bucket=BUCKET, Key="data/photos/ok.mov", Body=b"x", Metadata=meta)
    result = rebuild.rebuild(s3, BUCKET)
    assert result.unrecoverable == ["data/no-collection.txt", "data/photos/bad-time.txt"]
    found = result.catalog.object_by_key("data/photos/ok.mov", bucket=BUCKET)
    assert found is not None
    media = result.catalog.media_for(found.id)
    assert media is not None
    assert (media.kind, media.captured_at, media.captured_from) == (
        "video",
        # The file date, in this computer's time zone (as when archiving).
        datetime.fromtimestamp(0, UTC).astimezone().isoformat(),
        "file",
    )


def test_manifest_thumbnail_with_another_key_is_not_kept(s3: Any) -> None:
    """A manifest is data a stolen everyday sign-in can write (M5/M6 audit, H1)."""
    sha = "c" * 64
    s3.put_object(Bucket=BUCKET, Key="data/p/a.jpg", Body=b"x")
    put_manifest(
        s3,
        "0-x",  # read first: its line wins for the key
        [
            {
                "type": "object",
                "key": "data/p/a.jpg",
                "collection": "p",
                "rel_path": "a.jpg",
                "size": 1,
                "sha256": sha,
                "mtime_ns": 5,
                "thumbs": [
                    {"variant": "s256", "key": "data/p/b.jpg", "bytes": 1},
                    {"variant": "poster", "key": storage.thumbnail_key(sha, "poster"), "bytes": 2},
                ],
            }
        ],
    )
    result = rebuild.rebuild(s3, BUCKET, use_snapshots=False)
    rebuilt = result.catalog
    found = rebuilt.object_by_key("data/p/a.jpg", bucket=BUCKET)
    assert found is not None
    assert [(t.variant, t.key) for t in rebuilt.thumbs_for(found.id)] == [
        ("poster", storage.thumbnail_key(sha, "poster"))
    ]
    assert result.problems == [
        "data/p/a.jpg: thumbnail record with an unexpected key, not kept: s256 data/p/b.jpg"
    ]
    assert not result.clean


def test_thumbnails_are_matched_only_at_their_standard_key(s3: Any) -> None:
    sha = "d" * 64
    s3.put_object(
        Bucket=BUCKET,
        Key="data/p/a.jpg",
        Body=b"x",
        Metadata={"icedepot-sha256": sha, "icedepot-mtime": "5"},
    )
    s3.put_object(Bucket=BUCKET, Key=f"_thumbs/00/{sha}/s256.webp", Body=b"wrong prefix")
    s3.put_object(Bucket=BUCKET, Key=f"_thumbs/dd/{sha}/poster.mp4", Body=b"wrong extension")
    s3.put_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha, "p1600"), Body=b"right")
    s3.put_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha, "p512"), Body=b"right too")
    s3.put_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha, "clip480-5s"), Body=b"clip")
    s3.put_object(Bucket=BUCKET, Key=f"_thumbs/dd/{sha}/clip480-5s.webp", Body=b"wrong")
    result = rebuild.rebuild(s3, BUCKET)
    rebuilt = result.catalog
    found = rebuilt.object_by_key("data/p/a.jpg", bucket=BUCKET)
    assert found is not None
    assert sorted((t.variant, t.key) for t in rebuilt.thumbs_for(found.id)) == [
        ("clip480-5s", storage.thumbnail_key(sha, "clip480-5s")),
        ("p1600", storage.thumbnail_key(sha, "p1600")),
        ("p512", storage.thumbnail_key(sha, "p512")),
    ]


def test_rebuild_adds_previews_a_snapshot_left_out(
    archived: tuple[Path, catalog.Catalog], s3: Any
) -> None:
    """An older IceDepot that does not know ``p512`` dropped its record when it synced: the
    snapshot has the photo's ``s256`` only, and the rebuild records the preview again."""
    _, cat = archived
    photo_obj = cat.object_by_key("data/photos/c.jpg", bucket=BUCKET)
    assert photo_obj is not None
    assert {t.variant for t in cat.thumbs_for(photo_obj.id)} == {"s256", "p512"}
    with closing(sqlite3.connect(cat.path)) as db, db:
        db.execute("DELETE FROM thumbs WHERE object_id = ? AND variant = 'p512'", (photo_obj.id,))
    saved = snapshot.save(s3, BUCKET, cat, now=MOMENT)
    result = rebuild.rebuild(s3, BUCKET)
    assert result.base == saved.key
    assert result.thumbnails_matched == 1
    found = result.catalog.object_by_key("data/photos/c.jpg", bucket=BUCKET)
    assert found is not None
    assert [(t.variant, t.key) for t in result.catalog.thumbs_for(found.id)] == [
        ("p512", storage.thumbnail_key(photo_obj.sha256, "p512")),
        ("s256", storage.thumbnail_key(photo_obj.sha256, "s256")),
    ]
    cat.close()


def test_pdf_recovered_from_object_metadata_keeps_its_record(tmp_path: Path, s3: Any) -> None:
    from icedepot.core import previews

    pdf = write(tmp_path / "in" / "letter.pdf", b"%PDF-1.7 page")
    data = pdf.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    storage.upload(
        s3,
        BUCKET,
        "data/papers/letter.pdf",
        pdf,
        sha256=sha,
        size=len(data),
        mtime_ns=pdf.stat().st_mtime_ns,
        batch_id="20261219T064209Z-abcdef",
    )
    storage.put_thumbnail(s3, BUCKET, sha, "s256", b"thumb")
    storage.put_thumbnail(s3, BUCKET, sha, "p512", b"preview")
    rebuilt = rebuild.rebuild(s3, BUCKET).catalog
    found = rebuilt.object_by_key("data/papers/letter.pdf", bucket=BUCKET)
    assert found is not None
    record = rebuilt.media_for(found.id)
    assert record is not None
    assert (record.kind, record.captured_from) == (media.OTHER, media.FROM_FILE)
    assert previews.best_variant(rebuilt, found.id) == "p512"


@pytest.mark.parametrize("content", [b"old", b"new"])
@pytest.mark.parametrize("start", ["bucket", "copy", "missing"])
def test_archived_again_after_a_delete(
    tmp_path: Path, s3: Any, content: bytes, start: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The records are those of the file that the bucket holds now, not of the deleted one."""
    clock = MOMENT

    def later(seconds: int) -> None:
        nonlocal clock
        clock += timedelta(seconds=seconds)

    monkeypatch.setattr("moto.s3.models.utcnow", lambda: clock.replace(tzinfo=None))
    with catalog.open_catalog(tmp_path / "one") as cat:
        archive_folder(write(tmp_path / "1" / "a.txt", b"old").parent, s3, cat)
        later(5)
        archive_folder(write(tmp_path / "2" / "copy.txt", b"old").parent, s3, cat, "phone")
        before = cat.bucket_copy(BUCKET)
        later(5)
        deletion = archive_delete.plan(cat, BUCKET, ["data/photos/a.txt"])
        archive_delete.delete(deletion, s3=s3, admin_s3=s3, cat=cat, confirmed=True)
        later(5)
        archive_folder(write(tmp_path / "3" / "a.txt", content).parent, s3, cat)
        later(5)
        archive_folder(write(tmp_path / "4" / "b.txt", content).parent, s3, cat, "phone")
        wanted, batches = rows(cat), [obj.batch_id for obj in cat.all_objects()]
    if start == "missing":  # the answer to the delete was lost, so its paths are still recorded
        [gone] = before.all_objects()
        before.set_status(gone.id, STATUS_MISSING)
    base = before if start != "bucket" else None
    with rebuild.rebuild(s3, BUCKET, use_snapshots=False, base=base).catalog as again:
        assert rows(again) == wanted
        assert [obj.batch_id for obj in again.all_objects()] == batches
        (found,) = again.all_objects()
        assert again.alias_paths(found.id) == ["phone/b.txt"]


def test_other_content_at_a_key_without_a_deletion_record(tmp_path: Path, s3: Any) -> None:
    with catalog.open_catalog(tmp_path / "one") as cat:
        archive_folder(write(tmp_path / "1" / "a.txt", b"old").parent, s3, cat)
    s3.delete_object(Bucket=BUCKET, Key="data/photos/a.txt")
    with catalog.open_catalog(tmp_path / "two") as cat:
        archive_folder(write(tmp_path / "2" / "a.txt", b"new").parent, s3, cat)
        wanted = rows(cat)
    with rebuild.rebuild(s3, BUCKET, use_snapshots=False).catalog as again:
        assert rows(again) == wanted
    s3.put_object(  # neither content: what the object itself says counts
        Bucket=BUCKET,
        Key="data/photos/a.txt",
        Body=b"third",
        Metadata={
            storage.META_SHA256: hashlib.sha256(b"third").hexdigest(),
            storage.META_MTIME: "5",
        },
    )
    with rebuild.rebuild(s3, BUCKET, use_snapshots=False).catalog as again:
        assert [obj.sha256 for obj in again.all_objects()] == [hashlib.sha256(b"third").hexdigest()]


@pytest.fixture
def later(monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    """S3 with a clock of its own. Calling it lets 5 seconds pass."""
    clock = [MOMENT]
    monkeypatch.setattr("moto.s3.models.utcnow", lambda: clock[0].replace(tzinfo=None))
    return lambda: clock.append(clock.pop() + timedelta(seconds=5))


class NoManifest:
    """The computer goes down before it writes the manifest of its run."""

    def __init__(self, s3: Any) -> None:
        self.s3 = s3

    def __getattr__(self, name: str) -> Any:
        return getattr(self.s3, name)

    def put_object(self, **kwargs: Any) -> Any:
        if kwargs["Key"].startswith(storage.MANIFEST_PREFIX):
            raise KeyboardInterrupt
        return self.s3.put_object(**kwargs)


@pytest.mark.parametrize("known", [True, False])
def test_archived_again_by_a_run_without_a_manifest(
    tmp_path: Path, s3: Any, later: Callable[[], None], known: bool
) -> None:
    """Only the object itself says that it is another file. ``known`` is whether the bucket has
    the manifest of the first run."""
    with catalog.open_catalog(tmp_path / "one") as cat:
        archive_folder(write(tmp_path / "1" / "a.txt", b"old").parent, s3, cat)
        later()
        archive_folder(write(tmp_path / "2" / "copy.txt", b"old").parent, s3, cat, "phone")
        before = cat.bucket_copy(BUCKET)
        if not known:
            for item in s3.list_objects_v2(Bucket=BUCKET, Prefix="_manifests/")["Contents"]:
                s3.delete_object(Bucket=BUCKET, Key=item["Key"])
        later()
        deletion = archive_delete.plan(cat, BUCKET, ["data/photos/a.txt"])
        archive_delete.delete(deletion, s3=s3, admin_s3=s3, cat=cat, confirmed=True)
        later()
        with pytest.raises(KeyboardInterrupt):
            archive_folder(write(tmp_path / "3" / "a.txt", b"new").parent, NoManifest(s3), cat)

    class NoDetails:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def head_object(self, **_: Any) -> Any:
            raise ClientError({"Error": {"Code": "SlowDown"}}, "HeadObject")

    copy = before.bucket_copy(BUCKET)
    with pytest.raises(rebuild.RebuildError, match="could not be checked"):
        rebuild.rebuild(NoDetails(), BUCKET, base=copy)
    with rebuild.rebuild(s3, BUCKET, base=before).catalog as merged:
        (found,) = merged.all_objects()
        assert found.sha256 == hashlib.sha256(b"new").hexdigest()
        assert merged.alias_paths(found.id) == []


@pytest.mark.parametrize("manifest_comes_later", [True, False])
def test_the_manifest_of_a_run_cut_off(tmp_path: Path, s3: Any, manifest_comes_later: bool) -> None:
    """Its line replaces what the object said of itself: the real name, the camera, the other
    paths and where the file was moved meanwhile stay or come back."""
    first = write(tmp_path / "1" / "a.jpg", b"first")
    second = photo(tmp_path / "2" / "a.jpg", taken="2019:07:14 16:12:33", camera=("Canon", "R5"))
    with catalog.open_catalog(tmp_path / "one") as cat:
        archive_folder(first.parent, s3, cat)
        archive_folder(second.parent, s3, cat)
        [listed] = [one for one in cat.all_objects() if one.key.endswith("a (2).jpg")]
        assert listed.batch_id is not None and cat.media_for(listed.id) is not None
        key = f"_manifests/{listed.batch_id}.jsonl.gz"
        body = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
        archive_folder(write(tmp_path / "3" / "b.jpg", second.read_bytes()).parent, s3, cat, "x")
        if manifest_comes_later:
            s3.delete_object(Bucket=BUCKET, Key=key)
        base = catalog.open_in_memory()
        if manifest_comes_later:
            base = rebuild.rebuild(s3, BUCKET).catalog
            [seen] = [one for one in base.all_objects() if one.key == listed.key]
            assert seen.rel_path == "a (2).jpg"  # all that its key says
            assert base.alias_paths(seen.id) == ["x/b.jpg"]  # a path of a recovered object
            assert rebuild.unknown_runs(s3, BUCKET, base) == []
            base.set_places(BUCKET, [(listed.key, "Best", "c.jpg")])
            s3.put_object(Bucket=BUCKET, Key=key, Body=body)
            assert rebuild.unknown_runs(s3, BUCKET, base) == [key]
        merged = rebuild.rebuild(s3, BUCKET, base=base).catalog
        [found] = [one for one in merged.all_objects() if one.key == listed.key]
        assert found.rel_path == "a.jpg"
        details, expected = merged.media_for(found.id), cat.media_for(listed.id)
        assert details is not None and expected is not None and details.camera
        assert dataclasses.replace(details, object_id=0) == dataclasses.replace(
            expected, object_id=0
        )
        assert merged.alias_paths(found.id) == ["x/b.jpg"]
        assert found.place == (("Best", "c.jpg") if manifest_comes_later else ("photos", "a.jpg"))
        assert merged.batches_without_manifest(BUCKET) == set()
        assert rebuild.unknown_runs(s3, BUCKET, merged) == []


def test_a_path_recorded_for_other_content_is_left_out(s3: Any, tmp_path: Path) -> None:
    """A computer that did not know of a delete recorded a path of the deleted file, and the key
    was used again for another file."""
    with catalog.open_catalog(tmp_path / "one") as cat:
        archive_folder(write(tmp_path / "1" / "a.txt", b"new").parent, s3, cat)
    old = hashlib.sha256(b"old").hexdigest()
    new = hashlib.sha256(b"new").hexdigest()
    for number, sha256 in enumerate((old, new, None)):
        line = {"type": "alias", "key": "data/photos/a.txt", "collection": "x"}
        line |= {"rel_path": f"{number}.txt", "mtime_ns": 1}
        put_manifest(s3, f"20270101T00000{number}Z-abcdef", [line | {"sha256": sha256}])
    with rebuild.rebuild(s3, BUCKET).catalog as rebuilt:
        [found] = rebuilt.all_objects()
        assert rebuilt.alias_paths(found.id) == ["x/1.txt", "x/2.txt"]
        kinds = {one.kind.name for one in audit.audit(s3, BUCKET, rebuilt).findings}
        assert "alias" not in kinds


def test_an_object_that_a_path_needs_must_be_checked(tmp_path: Path, s3: Any) -> None:
    """The lines of a manifest are read once: without the object, its other path would be lost."""

    class NoDetails:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def head_object(self, **_: Any) -> Any:
            raise ClientError({"Error": {"Code": "SlowDown"}}, "HeadObject")

    with catalog.open_catalog(tmp_path / "one") as cat:
        with pytest.raises(KeyboardInterrupt):
            archive_folder(write(tmp_path / "1" / "n.txt", b"n").parent, NoManifest(s3), cat)
        assert rebuild.rebuild(NoDetails(), BUCKET).problems  # asked again the next time
        archive_folder(write(tmp_path / "2" / "copy.txt", b"n").parent, s3, cat, "x")
    for item in s3.list_objects_v2(Bucket=BUCKET, Prefix="_manifests/")["Contents"]:
        body = s3.get_object(Bucket=BUCKET, Key=item["Key"])["Body"].read()
        if any(line["type"] == "object" for line in storage.read_manifest(body)):
            s3.delete_object(Bucket=BUCKET, Key=item["Key"])
    with pytest.raises(rebuild.RebuildError, match="could not be checked"):
        rebuild.rebuild(NoDetails(), BUCKET)
    with rebuild.rebuild(s3, BUCKET).catalog as rebuilt:
        [found] = rebuilt.all_objects()
        assert rebuilt.alias_paths(found.id) == ["x/copy.txt"]


@pytest.mark.parametrize("deleted", [True, False])
def test_the_manifest_of_a_deleted_file_comes_late(
    tmp_path: Path, s3: Any, later: Callable[[], None], deleted: bool
) -> None:
    """S3 got the manifest of a run cut off after the deletion record. The record that counts is
    the one of the file that is there now, or of the first one when the delete stopped before it."""
    with catalog.open_catalog(tmp_path / "one") as cat:
        with pytest.raises(KeyboardInterrupt):
            archive_folder(write(tmp_path / "1" / "a.txt", b"old").parent, NoManifest(s3), cat)
        later()
        archive_folder(write(tmp_path / "2" / "copy.txt", b"old").parent, s3, cat, "phone")
        # The records of the first run, as the computer writes them when it starts again.
        [batch] = [one for one in cat.batch_ids() if cat.verified_in_batch(one)]
        lines = archive.manifest_lines(cat, batch)
        s3.delete_object(Bucket=BUCKET, Key=f"_manifests/{batch}.jsonl.gz")
        later()
        if deleted:
            deletion = archive_delete.plan(cat, BUCKET, [KEY])
            archive_delete.delete(deletion, s3=s3, admin_s3=s3, cat=cat, confirmed=True)
        else:
            deletions.write(s3, BUCKET, MOMENT, "one", objects=[{"key": KEY}])
        later()
        storage.put_manifest(s3, BUCKET, batch, lines)
        if deleted:
            later()
            with pytest.raises(KeyboardInterrupt):
                archive_folder(write(tmp_path / "3" / "a.txt", b"new").parent, NoManifest(s3), cat)
    with rebuild.rebuild(s3, BUCKET, use_snapshots=False).catalog as rebuilt:
        [found] = rebuilt.all_objects()
        expected = b"new" if deleted else b"old"
        assert found.sha256 == hashlib.sha256(expected).hexdigest()
        assert rebuilt.alias_paths(found.id) == ([] if deleted else ["phone/copy.txt"])
        problems = audit.audit(s3, BUCKET, rebuilt).problems
        assert [one.kind.name for one in problems] == []


@pytest.mark.parametrize("prefix", ["_manifests/", "_deletions/"])
@pytest.mark.parametrize("call", ["list_objects_v2", "get_object"])
def test_a_merge_stops_when_s3_does_not_hand_over_its_records(
    tmp_path: Path, s3: Any, prefix: str, call: str
) -> None:
    """The merged catalog is saved for every computer, and nobody would look again."""
    with catalog.open_catalog(tmp_path / "one") as cat:
        archive_folder(write(tmp_path / "1" / "a.txt", b"a").parent, s3, cat)
    deletions.write(s3, BUCKET, MOMENT, "one", paths=[(KEY, "phone", "b.txt")])

    def refuse(params: dict[str, Any], **_: Any) -> None:
        if str(params.get("Prefix", params.get("Key"))).startswith(prefix):
            raise ClientError({"Error": {"Code": "SlowDown"}}, call)

    event = {"list_objects_v2": "ListObjectsV2", "get_object": "GetObject"}[call]
    s3.meta.events.register(f"before-parameter-build.s3.{event}", refuse)
    with pytest.raises(rebuild.RebuildError, match="SlowDown"):
        rebuild.rebuild(s3, BUCKET, base=catalog.open_in_memory())
    s3.meta.events.unregister(f"before-parameter-build.s3.{event}", refuse)
    assert rebuild.rebuild(s3, BUCKET, base=catalog.open_in_memory()).problems == []


def test_a_later_manifest_completes_a_file_not_checked_here(tmp_path: Path, s3: Any) -> None:
    """Another computer took over a catalog in which the upload of the file was not checked yet.
    A file recorded missing is left to ``_start_again`` and to the next sync: its old paths may
    be deleted ones."""
    with catalog.open_catalog(tmp_path / "one") as cat:
        archive_folder(write(tmp_path / "1" / "a.txt", b"a").parent, s3, cat)
        [listed] = cat.all_objects()
    base = catalog.open_in_memory()
    base.start_batch("20260101T000000Z-abcdef", "x", "photos", BUCKET)
    sha256 = listed.sha256
    row: dict[str, Any] = {"bucket": BUCKET, "key": KEY, "collection": "photos"}
    row |= {
        "rel_path": "a.txt",
        "size": 1,
        "sha256": sha256,
        "mtime_ns": 1,
        "status": STATUS_UPLOADING,
    }
    base.add_object(**row, batch_id="20260101T000000Z-abcdef")
    with rebuild.rebuild(s3, BUCKET, base=base).catalog as merged:
        [found] = merged.all_objects()
        assert (found.status, found.batch_id) == (STATUS_VERIFIED, listed.batch_id)
