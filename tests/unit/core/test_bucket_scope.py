# SPDX-License-Identifier: Apache-2.0
"""A file counts as archived only in the bucket that holds it: specs/catalog, archive-plan,
archive-upload, safe-to-delete and catalog-snapshots. moto and temporary folders only."""

from __future__ import annotations

import gzip
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws

from icedepot.core import archive, catalog, plan, rebuild, report, scanner, snapshot, storage
from icedepot.core.archive import Outcome
from icedepot.core.catalog import STATUS_MISSING, STATUS_VERIFIED, CatalogError
from icedepot.core.plan import Action
from icedepot.core.report import Reason
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, emulate_checksums, make_bucket

OTHER = f"icedepot-{ACCOUNT}-eu-west-1"


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client, BUCKET)
        make_bucket(client, OTHER)
        emulate_checksums(client)
        yield client


@pytest.fixture
def cat(tmp_path: Path) -> Iterator[catalog.Catalog]:
    with catalog.open_catalog(tmp_path / "app") as opened:
        yield opened


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "photos"
    write(path / "a.jpg", b"0123456789")
    write(path / "trip" / "b.jpg", b"abcdefghij")
    return path


def write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def archive_in(
    folder: Path, s3: Any, cat: catalog.Catalog, bucket: str
) -> tuple[plan.ArchivePlan, archive.ArchiveResult]:
    hashes = scanner.hash_files(scanner.scan(folder))
    archive_plan = plan.build_plan(hashes, "photos", cat, bucket)
    result = archive.carry_out(
        archive_plan, s3, bucket, cat, source=folder, part_size=storage.MIN_PART_SIZE
    )
    assert result.ok
    return archive_plan, result


def check(folder: Path, cat: catalog.Catalog, bucket: str | None) -> report.Report:
    return report.build(scanner.scan(folder), "photos", cat, bucket)


def keys(s3: Any, bucket: str) -> list[str]:
    listing = s3.list_objects_v2(Bucket=bucket, Prefix="data/")
    return sorted(item["Key"] for item in listing.get("Contents", []))


def add(cat: catalog.Catalog, key: str, bucket: str, sha: str = "a" * 64) -> catalog.ArchivedObject:
    collection, _, rel_path = key.removeprefix("data/").partition("/")
    return cat.add_object(
        key=key,
        collection=collection,
        rel_path=rel_path,
        size=10,
        sha256=sha,
        mtime_ns=1,
        status=STATUS_VERIFIED,
        bucket=bucket,
    )


# --- Catalog -------------------------------------------------------------------


def test_bucket_and_region_are_recorded(tmp_path: Path, cat: catalog.Catalog) -> None:
    obj = add(cat, "data/photos/a.jpg", BUCKET)
    assert obj.bucket == BUCKET
    with closing(sqlite3.connect(tmp_path / "app" / "catalog.sqlite")) as db:
        assert db.execute("SELECT bucket, region FROM objects").fetchall() == [(BUCKET, REGION)]


def test_bucket_is_required(cat: catalog.Catalog) -> None:
    with pytest.raises(CatalogError):
        add(cat, "data/photos/a.jpg", "")


def test_bucket_region() -> None:
    assert catalog.bucket_region(BUCKET) == REGION
    assert catalog.bucket_region("icedepot-123456789012-ap-southeast-2") == "ap-southeast-2"
    assert catalog.bucket_region("my-own-bucket") is None
    assert catalog.bucket_account(OTHER) == ACCOUNT
    assert catalog.bucket_account("my-own-bucket") is None
    assert catalog.bucket_account(None) is None


def test_same_key_in_two_buckets(cat: catalog.Catalog) -> None:
    here = add(cat, "data/photos/a.jpg", BUCKET)
    there = add(cat, "data/photos/a.jpg", OTHER, sha="b" * 64)
    assert here.id != there.id
    with pytest.raises(CatalogError):
        add(cat, "data/photos/a.jpg", BUCKET)
    assert cat.object_by_key("data/photos/a.jpg", BUCKET) == here
    assert cat.object_by_key("data/photos/a.jpg", OTHER) == there
    assert cat.object_by_key("data/photos/a.jpg", None) is None


def test_lookups_are_scoped_to_the_bucket(cat: catalog.Catalog) -> None:
    obj = add(cat, "data/photos/a.jpg", OTHER)
    cat.add_alias(obj.id, "photos", "copy/a.jpg", mtime_ns=1)
    assert cat.verified_by_sha256("a" * 64, OTHER) == obj
    assert cat.verified_by_sha256("a" * 64, BUCKET) is None
    assert cat.objects_at_path("photos", "a.jpg", BUCKET) == []
    assert cat.keys_with_prefix("data/photos/a", BUCKET) == set()
    assert cat.keys_with_prefix("data/photos/a", OTHER) == {"data/photos/a.jpg"}
    assert cat.records_at_path("photos", "copy/a.jpg", BUCKET) == []
    assert [r.bucket for r in cat.records_at_path("photos", "copy/a.jpg", OTHER)] == [OTHER]
    assert cat.objects_without_thumbs(BUCKET) == []
    assert cat.objects_without_thumbs(OTHER) == [obj]
    assert cat.other_buckets_at_path("photos", "copy/a.jpg", BUCKET) == [OTHER]
    assert cat.other_buckets_at_path("photos", "copy/a.jpg", OTHER) == []
    assert cat.has_objects(OTHER)
    assert not cat.has_objects(BUCKET)


def test_last_bucket(cat: catalog.Catalog) -> None:
    assert cat.last_bucket() is None
    add(cat, "data/photos/z.jpg", OTHER)
    assert cat.last_bucket() == OTHER  # no batch: the newest object's bucket
    cat.start_batch("b1", "/src", "photos", BUCKET)
    assert cat.last_bucket() == BUCKET
    cat.start_batch("b2", "/src", "photos", None)
    assert cat.last_bucket() == BUCKET


def make_version_3(path: Path) -> None:
    statements: list[str] = []
    for migration in catalog.MIGRATIONS[:3]:
        statements += [part for part in migration.split(";") if part.strip()]
    with closing(sqlite3.connect(path)) as db:
        for statement in statements:
            db.execute(statement)
        db.execute(
            "INSERT INTO batches (id, source, collection, started_at, bucket) VALUES "
            "('b1', '/src', 'photos', '2026-12-17T00:00:00+00:00', ?)",
            (OTHER,),
        )
        db.execute(
            "INSERT INTO batches (id, source, collection, started_at) VALUES "
            "('b0', '/src', 'photos', '2026-12-16T00:00:00+00:00')"
        )
        db.execute(
            "INSERT INTO objects (key, collection, rel_path, size, sha256, mtime_ns, status, "
            "batch_id) VALUES ('data/photos/a.jpg', 'photos', 'a.jpg', 10, 'aaaa', 5, "
            "'verified', 'b1')"
        )
        db.execute(
            "INSERT INTO objects (key, collection, rel_path, size, sha256, mtime_ns, status, "
            "batch_id) VALUES ('data/photos/old.jpg', 'photos', 'old.jpg', 3, 'bbbb', 5, "
            "'verified', 'b0')"
        )
        db.execute(
            "INSERT INTO aliases (object_id, collection, rel_path, batch_id) "
            "VALUES (1, 'photos', 'copy/a.jpg', 'b1')"
        )
        db.execute(
            "INSERT INTO thumbs (object_id, variant, key, bytes) "
            "VALUES (1, 'small', 'thumbs/x.webp', 7)"
        )
        db.execute(f"PRAGMA application_id = {catalog.APPLICATION_ID}")
        db.execute("PRAGMA user_version = 3")
        db.commit()


def test_upgrade_takes_the_bucket_of_the_batch(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    make_version_3(path)
    with catalog.open_catalog(tmp_path) as cat:
        found = cat.object_by_key("data/photos/a.jpg", OTHER)
        assert found is not None
        assert [r.bucket for r in cat.records_at_path("photos", "copy/a.jpg", OTHER)] == [OTHER]
        assert [t.key for t in cat.thumbs_for(found.id)] == ["thumbs/x.webp"]
        old = cat.object_by_id(2)
        assert old is not None
        assert old.bucket is None
        assert cat.other_buckets_at_path("photos", "old.jpg", BUCKET) == [None]
        # The same key can now be recorded in another bucket.
        add(cat, "data/photos/a.jpg", BUCKET)
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("SELECT key, bucket, region FROM objects ORDER BY id").fetchall()
        assert rows[:2] == [
            ("data/photos/a.jpg", OTHER, "eu-west-1"),
            ("data/photos/old.jpg", None, None),
        ]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("PRAGMA user_version").fetchone()[0] == catalog.SCHEMA_VERSION


def test_upgrade_records_no_region_for_other_bucket_names(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    make_version_3(path)
    with closing(sqlite3.connect(path)) as db:
        db.execute("UPDATE batches SET bucket = 'my-own-bucket' WHERE id = 'b1'")
        db.commit()
    with catalog.open_catalog(tmp_path) as cat:
        assert cat.object_by_key("data/photos/a.jpg", "my-own-bucket") is not None
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT region FROM objects WHERE id = 1").fetchone() == (None,)


def test_upgrade_failure_changes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    make_version_3(path)
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA foreign_keys = OFF")
        db.execute(
            "INSERT INTO aliases (object_id, collection, rel_path, batch_id) "
            "VALUES (99, 'photos', 'ghost.jpg', 'b1')"
        )
        db.commit()
    before = path.read_bytes()
    with pytest.raises(CatalogError):
        catalog.open_catalog(tmp_path)
    assert path.read_bytes() == before


# --- Plan and archive ----------------------------------------------------------


def test_archived_elsewhere_is_planned_for_upload(
    folder: Path, s3: Any, cat: catalog.Catalog
) -> None:
    archive_in(folder, s3, cat, OTHER)
    hashes = scanner.hash_files(scanner.scan(folder))
    here = plan.build_plan(hashes, "photos", cat, BUCKET)
    assert here.bucket == BUCKET
    assert {e.action for e in here.entries} == {Action.UPLOAD}
    assert {e.key for e in here.entries} == {"data/photos/a.jpg", "data/photos/trip/b.jpg"}
    assert not any(e.renamed for e in here.entries)
    there = plan.build_plan(hashes, "photos", cat, OTHER)
    assert {e.action for e in there.entries} == {Action.ALREADY_ARCHIVED}
    nowhere = plan.build_plan(hashes, "photos", cat, None)
    assert nowhere.bucket is None
    assert {e.action for e in nowhere.entries} == {Action.UPLOAD}


def test_new_bucket_gets_its_own_copy(folder: Path, s3: Any, cat: catalog.Catalog) -> None:
    archive_in(folder, s3, cat, OTHER)
    archive_plan, result = archive_in(folder, s3, cat, BUCKET)
    assert archive_plan.count(Action.UPLOAD) == 2
    assert {r.outcome for r in result.results} == {Outcome.UPLOADED}
    assert keys(s3, BUCKET) == keys(s3, OTHER) == ["data/photos/a.jpg", "data/photos/trip/b.jpg"]
    assert {o.bucket for o in cat.all_objects()} == {BUCKET, OTHER}
    assert len(cat.all_objects()) == 4


def test_plan_for_another_bucket_is_refused(folder: Path, s3: Any, cat: catalog.Catalog) -> None:
    archive_in(folder, s3, cat, OTHER)
    hashes = scanner.hash_files(scanner.scan(folder))
    stale = plan.build_plan(hashes, "photos", cat, OTHER)
    assert not archive.plan_fits(stale, BUCKET, cat)
    with pytest.raises(archive.WrongBucket, match=f"made for the bucket {OTHER}"):
        archive.carry_out(stale, s3, BUCKET, cat, source=folder)
    assert keys(s3, BUCKET) == []
    assert not cat.has_objects(BUCKET)


def test_plan_without_a_bucket(folder: Path, s3: Any, cat: catalog.Catalog) -> None:
    hashes = scanner.hash_files(scanner.scan(folder))
    unknown = plan.build_plan(hashes, "photos", cat, None)
    assert archive.plan_fits(unknown, BUCKET, cat)
    result = archive.carry_out(unknown, s3, BUCKET, cat, source=folder)
    assert result.ok
    assert cat.has_objects(BUCKET)
    again = plan.build_plan(hashes, "photos", cat, None)
    assert not archive.plan_fits(again, BUCKET, cat)
    with pytest.raises(archive.WrongBucket, match="made for no bucket"):
        archive.carry_out(again, s3, BUCKET, cat, source=folder)


def test_unrecorded_object_is_found_not_overwritten(
    folder: Path, s3: Any, cat: catalog.Catalog
) -> None:
    """An object the catalog lost the bucket of: S3 refuses the overwrite, the file is found."""
    archive_in(folder, s3, cat, BUCKET)
    before = s3.list_object_versions(Bucket=BUCKET)["Versions"]
    other = catalog.open_in_memory()
    archive_plan, result = archive_in(folder, s3, other, BUCKET)
    assert archive_plan.count(Action.UPLOAD) == 2
    assert {r.outcome for r in result.results} == {Outcome.FOUND}
    after = s3.list_object_versions(Bucket=BUCKET)["Versions"]
    assert {v["VersionId"] for v in after if v["Key"].startswith("data/")} == {
        v["VersionId"] for v in before if v["Key"].startswith("data/")
    }
    other.close()


# --- Safe-to-delete report -----------------------------------------------------


def test_archived_only_in_another_bucket_is_not_safe(
    folder: Path, s3: Any, cat: catalog.Catalog
) -> None:
    archive_in(folder, s3, cat, OTHER)
    result = check(folder, cat, BUCKET)
    assert result.bucket == BUCKET
    assert result.safe == []
    assert {item.reason for item in result.not_safe} == {Reason.OTHER_BUCKET}
    assert all(OTHER in item.detail for item in result.not_safe)
    assert result.safe_folders == []
    assert len(check(folder, cat, OTHER).safe) == 2


def test_no_bucket_known_means_nothing_is_safe(folder: Path, s3: Any, cat: catalog.Catalog) -> None:
    archive_in(folder, s3, cat, BUCKET)
    result = check(folder, cat, None)
    assert result.safe == []
    assert {item.reason for item in result.not_safe} == {Reason.OTHER_BUCKET}


def test_unrecorded_bucket_is_not_safe(tmp_path: Path, folder: Path) -> None:
    make_version_3(tmp_path / "catalog.sqlite")
    with catalog.open_catalog(tmp_path) as cat:
        cat.add_alias(2, "photos", "a.jpg", mtime_ns=(folder / "a.jpg").stat().st_mtime_ns)
        result = check(folder, cat, BUCKET)
    [item] = [i for i in result.not_safe if i.rel_path == "a.jpg"]
    assert item.reason is Reason.OTHER_BUCKET
    assert report.NOT_RECORDED in item.detail


def test_not_archived_anywhere_keeps_its_reason(folder: Path, cat: catalog.Catalog) -> None:
    result = check(folder, cat, BUCKET)
    assert {item.reason for item in result.not_safe} == {Reason.NOT_ARCHIVED}


# --- Rebuild and snapshots -----------------------------------------------------


def test_rebuild_keeps_other_buckets_out(folder: Path, s3: Any, cat: catalog.Catalog) -> None:
    archive_in(folder, s3, cat, OTHER)
    write(folder / "c.jpg", b"only here")
    archive_in(folder, s3, cat, BUCKET)
    rebuilt = rebuild.rebuild(s3, BUCKET, use_snapshots=False).catalog
    assert {o.bucket for o in rebuilt.all_objects()} == {BUCKET}
    assert len(rebuilt.all_objects()) == 3
    rebuilt.close()


def test_snapshot_holds_only_its_bucket(folder: Path, s3: Any, tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path / "app") as cat:
        archive_in(folder, s3, cat, OTHER)
        archive_in(folder, s3, cat, BUCKET)
        saved = snapshot.save(s3, BUCKET, cat)
    with snapshot.read(s3, BUCKET, saved.key) as held:
        assert {o.bucket for o in held.all_objects()} == {BUCKET}
        assert held.object_count() == 2
    meta = s3.head_object(Bucket=BUCKET, Key=saved.key)["Metadata"]
    assert meta[snapshot.META_OBJECTS] == "2"


def test_older_snapshot_base_keeps_other_buckets_untouched(
    folder: Path, s3: Any, tmp_path: Path
) -> None:
    # A snapshot saved by an older IceDepot holds every bucket's records.
    with catalog.open_catalog(tmp_path / "app") as cat:
        archive_in(folder, s3, cat, OTHER)
        archive_in(folder, s3, cat, BUCKET)
        whole = cat.image()
    s3.put_object(Bucket=BUCKET, Key=snapshot.snapshot_key(), Body=gzip.compress(whole))
    result = rebuild.rebuild(s3, BUCKET)
    others = [o for o in result.catalog.all_objects() if o.bucket == OTHER]
    assert len(others) == 2
    assert {o.status for o in others} == {STATUS_VERIFIED}  # not checked in this bucket
    assert result.missing == []
    result.catalog.close()


def test_missing_counts_only_this_bucket(folder: Path, s3: Any, tmp_path: Path) -> None:
    cat = catalog.open_catalog(tmp_path / "app")
    archive_in(folder, s3, cat, BUCKET)
    snapshot.save(s3, BUCKET, cat)
    s3.delete_object(Bucket=BUCKET, Key="data/photos/a.jpg")
    result = rebuild.rebuild(s3, BUCKET)
    assert result.missing == ["data/photos/a.jpg"]
    gone = result.catalog.object_by_key("data/photos/a.jpg", BUCKET)
    assert gone is not None and gone.status == STATUS_MISSING
    result.catalog.close()
