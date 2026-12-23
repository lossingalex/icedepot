# SPDX-License-Identifier: Apache-2.0
"""The local catalog: specs/catalog. Temporary folders only."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from icedepot.core import catalog
from icedepot.core.catalog import STATUS_VERIFIED, CatalogError
from tests.browse_fixtures import many_rows
from tests.s3_checksums import BUCKET

SHA_A = "a" * 64
SHA_B = "b" * 64


def add(
    cat: catalog.Catalog, key: str, sha: str = SHA_A, **extra: object
) -> catalog.ArchivedObject:
    collection, _, rel_path = key.removeprefix("data/").partition("/")
    values: dict[str, object] = {
        "key": key,
        "collection": collection,
        "rel_path": rel_path,
        "size": 10,
        "sha256": sha,
        "mtime_ns": 1,
        "status": STATUS_VERIFIED,
    }
    values.update(extra)
    return cat.add_object(bucket=BUCKET, **values)  # type: ignore[arg-type]


def raw(path: Path, *statements: str) -> None:
    """Run SQL on a catalog file directly, as an older or newer IceDepot would."""
    with closing(sqlite3.connect(path)) as db:
        for statement in statements:
            db.execute(statement)
        db.commit()


def user_version(path: Path) -> int:
    with closing(sqlite3.connect(path)) as db:
        return int(db.execute("PRAGMA user_version").fetchone()[0])


def test_first_use_creates_the_file(tmp_path: Path) -> None:
    folder = tmp_path / "data"
    with catalog.open_catalog(folder) as cat:
        assert cat.object_count() == 0
    path = folder / "catalog.sqlite"
    assert path.is_file()
    assert user_version(path) == catalog.SCHEMA_VERSION


def test_default_folder_is_the_app_data_folder(tmp_path: Path) -> None:
    # conftest points ICEDEPOT_DATA_DIR at tmp_path / "icedepot-data".
    catalog.open_catalog().close()
    assert (tmp_path / "icedepot-data" / "catalog.sqlite").is_file()


def test_reopen_keeps_records(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        add(cat, "data/photos/a.jpg")
    before = (tmp_path / "catalog.sqlite").read_bytes()
    with catalog.open_catalog(tmp_path) as cat:
        assert cat.object_by_key("data/photos/a.jpg", bucket=BUCKET) is not None
    assert (tmp_path / "catalog.sqlite").read_bytes() == before


def test_newer_catalog_is_refused_and_unchanged(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    raw(path, f"PRAGMA user_version = {catalog.SCHEMA_VERSION + 1}")
    before = path.read_bytes()
    for opener in (catalog.open_catalog, catalog.open_read_only):
        with pytest.raises(CatalogError, match="newer IceDepot"):
            opener(tmp_path)
    assert path.read_bytes() == before


def test_not_a_catalog_is_refused_and_unchanged(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    path.write_bytes(b"this is not a database" * 100)
    for opener in (catalog.open_catalog, catalog.open_read_only):
        with pytest.raises(CatalogError, match=r"catalog\.sqlite"):
            opener(tmp_path)
    assert path.read_bytes() == b"this is not a database" * 100


def test_older_catalog_is_upgraded_for_writing(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    raw(path, "CREATE TABLE keep_me (x INTEGER)", "INSERT INTO keep_me VALUES (7)")
    with catalog.open_catalog(tmp_path) as cat:
        add(cat, "data/photos/a.jpg")
    assert user_version(path) == catalog.SCHEMA_VERSION
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT x FROM keep_me").fetchone()[0] == 7


def test_read_only_without_a_catalog_creates_nothing(tmp_path: Path) -> None:
    folder = tmp_path / "nothing-here"
    with catalog.open_read_only(folder) as cat:
        assert cat.object_count() == 0
        assert cat.verified_by_sha256(SHA_A, bucket=BUCKET) is None
    assert not folder.exists()


def test_read_only_refuses_writes(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        add(cat, "data/photos/a.jpg")
    before = (tmp_path / "catalog.sqlite").read_bytes()
    with catalog.open_read_only(tmp_path) as cat:
        assert cat.read_only
        with pytest.raises(CatalogError, match="read-only"):
            add(cat, "data/photos/b.jpg")
        # SQLite itself refuses too, even if the flag were bypassed.
        with pytest.raises(sqlite3.OperationalError):
            cat._db.execute("DELETE FROM objects")
    assert (tmp_path / "catalog.sqlite").read_bytes() == before


def test_read_only_upgrades_an_older_catalog_in_memory_only(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    raw(path, "CREATE TABLE keep_me (x INTEGER)")
    before = path.read_bytes()
    with catalog.open_read_only(tmp_path) as cat:
        assert cat.object_count() == 0
    assert path.read_bytes() == before


def test_look_up_by_content_verified_only(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        add(cat, "data/photos/up.jpg", status=catalog.STATUS_UPLOADING)
        assert cat.verified_by_sha256(SHA_A, bucket=BUCKET) is None
        first = add(cat, "data/photos/a.jpg")
        add(cat, "data/photos/a2.jpg")
        found = cat.verified_by_sha256(SHA_A, bucket=BUCKET)
        assert found is not None
        assert found.key == "data/photos/a.jpg"
        assert found.id == first.id


def test_same_key_twice_is_refused(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        add(cat, "data/photos/a.jpg", SHA_A)
        with pytest.raises(CatalogError, match="refused"):
            add(cat, "data/photos/a.jpg", SHA_B)
        found = cat.object_by_key("data/photos/a.jpg", bucket=BUCKET)
        assert found is not None
        assert found.sha256 == SHA_A


def test_unknown_status_is_refused(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        with pytest.raises(CatalogError, match="status"):
            add(cat, "data/photos/a.jpg", status="gone")
        obj = add(cat, "data/photos/a.jpg")
        with pytest.raises(CatalogError, match="status"):
            cat.set_status(obj.id, "gone")
        cat.set_status(obj.id, catalog.STATUS_MISSING)
        found = cat.object_by_key("data/photos/a.jpg", bucket=BUCKET)
        assert found is not None
        assert found.status == catalog.STATUS_MISSING


def test_path_found_through_an_alias(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        obj = add(cat, "data/photos/a.jpg")
        cat.add_alias(obj.id, "photos", "b.jpg")
        assert [o.key for o in cat.objects_at_path("photos", "b.jpg", bucket=BUCKET)] == [
            "data/photos/a.jpg"
        ]
        assert [o.key for o in cat.objects_at_path("photos", "a.jpg", bucket=BUCKET)] == [
            "data/photos/a.jpg"
        ]
        assert cat.objects_at_path("other", "b.jpg", bucket=BUCKET) == []
        with pytest.raises(CatalogError):
            cat.add_alias(obj.id, "photos", "b.jpg")


def test_path_can_hold_several_contents(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        add(cat, "data/photos/a.jpg", SHA_A)
        add(cat, "data/photos/a (2).jpg", SHA_B, rel_path="a.jpg")
        assert {o.sha256 for o in cat.objects_at_path("photos", "a.jpg", bucket=BUCKET)} == {
            SHA_A,
            SHA_B,
        }


def test_alias_needs_an_existing_object(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat, pytest.raises(CatalogError):
        cat.add_alias(999, "photos", "b.jpg")


def test_batch_recorded(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        batch = cat.start_batch("20261217-1", "/Users/me/Pictures/x", "photos")
        assert batch.source == "/Users/me/Pictures/x"
        assert batch.collection == "photos"
        assert batch.started_at.startswith("20")
        assert cat.batch("20261217-1") == batch
        assert cat.batch("nope") is None
        add(cat, "data/photos/a.jpg", batch_id="20261217-1")
        with pytest.raises(CatalogError):
            add(cat, "data/photos/b.jpg", batch_id="unknown")


def test_keys_with_prefix_is_exact(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        for key in ("data/p/IMG (2).jpg", "data/p/img (3).jpg", "data/p/IMG_%x.jpg"):
            add(cat, key)
        assert cat.keys_with_prefix("data/p/IMG (", bucket=BUCKET) == {"data/p/IMG (2).jpg"}
        assert cat.keys_with_prefix("data/p/IMG_%", bucket=BUCKET) == {"data/p/IMG_%x.jpg"}
        assert cat.keys_with_prefix("data/p/IMG_", bucket=BUCKET) == {"data/p/IMG_%x.jpg"}


# Errors that must never advise moving the catalog


def make_hot_journal(folder: Path) -> Path:
    """A catalog and its leftover journal, as after an IceDepot that stopped while writing."""
    source = folder / "source"
    with catalog.open_catalog(source) as cat:
        many_rows(cat)
        for number in range(300):
            add(cat, f"data/photos/{number}.jpg", f"{number:064x}")
    writer = sqlite3.connect(source / "catalog.sqlite", isolation_level=None)
    writer.execute("PRAGMA cache_size = 2")  # spill changed pages to the file mid-transaction
    writer.execute("BEGIN")
    writer.execute("UPDATE objects SET source_path = hex(randomblob(500))")
    crashed = folder / "crashed"
    crashed.mkdir()
    for name in ("catalog.sqlite", "catalog.sqlite-journal"):
        (crashed / name).write_bytes((source / name).read_bytes())
    writer.execute("ROLLBACK")
    writer.close()
    return crashed


def test_leftover_journal_read_only(tmp_path: Path) -> None:
    crashed = make_hot_journal(tmp_path)
    files = ("catalog.sqlite", "catalog.sqlite-journal")
    before = {name: (crashed / name).read_bytes() for name in files}
    with pytest.raises(CatalogError) as raised:
        catalog.open_read_only(crashed)
    message = str(raised.value)
    assert "unfinished changes" in message
    assert "Move it away" not in message
    assert {name: (crashed / name).read_bytes() for name in files} == before


def test_leftover_journal_recovered_by_a_write_open(tmp_path: Path) -> None:
    crashed = make_hot_journal(tmp_path)
    with catalog.open_catalog(crashed) as cat:
        assert cat.object_count() == 300
        found = cat.object_by_key("data/photos/7.jpg", bucket=BUCKET)
        assert found is not None
    with closing(sqlite3.connect(crashed / "catalog.sqlite")) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert (
            db.execute("SELECT COUNT(*) FROM objects WHERE source_path IS NULL").fetchone()[0]
            == 300
        )


def test_locked_catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(catalog, "BUSY_TIMEOUT_S", 0.05)
    catalog.open_catalog(tmp_path).close()
    holder = sqlite3.connect(tmp_path / "catalog.sqlite", isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    try:
        for opener in (catalog.open_catalog, catalog.open_read_only):
            with pytest.raises(CatalogError) as raised:
                opener(tmp_path)
            assert "in use" in str(raised.value)
            assert "Move it away" not in str(raised.value)
    finally:
        holder.execute("ROLLBACK")
        holder.close()


def test_other_programs_database_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    raw(path, "PRAGMA application_id = 1234", "CREATE TABLE things (x INTEGER)")
    before = path.read_bytes()
    for opener in (catalog.open_catalog, catalog.open_read_only):
        with pytest.raises(CatalogError, match="another program"):
            opener(tmp_path)
    assert path.read_bytes() == before


def test_new_catalog_is_marked_as_icedepot(tmp_path: Path) -> None:
    catalog.open_catalog(tmp_path).close()
    with closing(sqlite3.connect(tmp_path / "catalog.sqlite")) as db:
        assert db.execute("PRAGMA application_id").fetchone()[0] == catalog.APPLICATION_ID


def test_failed_upgrade_keeps_the_first_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(catalog, "MIGRATIONS", ("CREATE TABLE ok (x)", "THIS IS NOT SQL"))
    monkeypatch.setattr(catalog, "SCHEMA_VERSION", 2)
    with pytest.raises(CatalogError, match="syntax error"):
        catalog.open_catalog(tmp_path)
    assert user_version(tmp_path / "catalog.sqlite") == 0
    with closing(sqlite3.connect(tmp_path / "catalog.sqlite")) as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE name = 'ok'").fetchone() is None


def test_keys_with_prefix_treats_glob_characters_literally(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        for key in ("data/p/[1]*? (2).jpg", "data/p/1x? (2).jpg", "data/p/[1]*?x (2).jpg"):
            add(cat, key)
        assert cat.keys_with_prefix("data/p/[1]*? (", bucket=BUCKET) == {"data/p/[1]*? (2).jpg"}


def test_upload_records(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        cat.start_batch("b1", "/src", "photos")
        obj = add(cat, "data/photos/a.jpg", status=catalog.STATUS_UPLOADING)
        assert cat.object_by_id(obj.id) == obj
        assert cat.object_by_id(obj.id + 99) is None
        cat.reuse_for_upload(
            obj.id,
            key="data/photos/a (2).jpg",
            mtime_ns=5,
            batch_id="b1",
            source_path="/src/a.jpg",
            version_id="v1",
        )
        moved = cat.object_by_id(obj.id)
        assert moved is not None
        assert (moved.key, moved.mtime_ns, moved.batch_id, moved.status) == (
            "data/photos/a (2).jpg",
            5,
            "b1",
            catalog.STATUS_UPLOADING,
        )
        cat.mark_verified(obj.id, storage_class="DEEP_ARCHIVE", s3_checksum="c=", version_id="v1")
        verified = cat.object_by_id(obj.id)
        assert verified is not None
        assert verified.status == STATUS_VERIFIED
        # A verified object is never pointed elsewhere.
        with pytest.raises(CatalogError, match="nothing was changed"):
            cat.reuse_for_upload(
                obj.id, key="data/x", mtime_ns=1, batch_id="b1", source_path=None, version_id=None
            )
        assert cat.object_by_key("data/photos/a (2).jpg", bucket=BUCKET) == verified
        with pytest.raises(CatalogError):
            cat.mark_verified(999, storage_class="S", s3_checksum="c", version_id=None)


def test_has_alias_and_finish_batch(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        cat.start_batch("b1", "/src", "photos")
        obj = add(cat, "data/photos/a.jpg")
        assert not cat.has_alias(obj.id, "photos", "b.jpg")
        cat.add_alias(obj.id, "photos", "b.jpg", "b1")
        assert cat.has_alias(obj.id, "photos", "b.jpg")
        cat.finish_batch("b1", files=3, size=30, report="{}")
        batch = cat.batch("b1")
        assert batch is not None
        assert (batch.files, batch.bytes, batch.report) == (3, 30, "{}")
        assert batch.finished_at is not None
        with pytest.raises(CatalogError):
            cat.finish_batch("nope", files=0, size=0, report="")


def test_read_only_refuses_upload_records(tmp_path: Path) -> None:
    with catalog.open_read_only(tmp_path) as cat:
        for call in (
            lambda: cat.mark_verified(1, storage_class="S", s3_checksum="c", version_id=None),
            lambda: cat.finish_batch("b", files=0, size=0, report=""),
            lambda: cat.reuse_for_upload(
                1, key="k", mtime_ns=1, batch_id="b", source_path=None, version_id=None
            ),
        ):
            with pytest.raises(CatalogError, match="read-only"):
                call()


V1_SCHEMA = catalog.MIGRATIONS[0]


def make_version_1(path: Path) -> None:
    """A catalog as IceDepot with schema version 1 wrote it: one batch, object and alias."""
    statements = [part for part in V1_SCHEMA.split(";") if part.strip()]
    raw(
        path,
        *statements,
        "INSERT INTO batches (id, source, collection, started_at) "
        "VALUES ('b1', '/src', 'photos', '2026-12-17T00:00:00+00:00')",
        "INSERT INTO objects (key, collection, rel_path, size, sha256, mtime_ns, status, "
        "batch_id) VALUES ('data/photos/a.jpg', 'photos', 'a.jpg', 10, 'aaaa', 5, "
        "'verified', 'b1')",
        "INSERT INTO aliases (object_id, collection, rel_path, batch_id) "
        "VALUES (1, 'photos', 'b.jpg', 'b1')",
        f"PRAGMA application_id = {catalog.APPLICATION_ID}",
        "PRAGMA user_version = 1",
    )


def test_upgrade_from_version_1_keeps_rows_with_empty_values(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    make_version_1(path)
    with catalog.open_catalog(tmp_path) as cat:
        batch = cat.batch("b1")
        assert batch is not None
        assert batch.bucket is None
        assert batch.source == "/src"
        obj = cat.object_by_id(1)
        assert obj is not None
        assert (obj.key, obj.mtime_ns, obj.bucket) == ("data/photos/a.jpg", 5, None)
        # Version 1 recorded no bucket: the file counts as archived in no bucket.
        assert cat.records_at_path("photos", "b.jpg", bucket=BUCKET) == []
        assert cat.records_at_path("photos", "a.jpg", bucket=BUCKET) == []
        assert cat.other_buckets_at_path("photos", "b.jpg", BUCKET) == [None]
        assert cat.last_bucket() is None
    assert user_version(path) == catalog.SCHEMA_VERSION


def test_read_only_open_of_version_1(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    make_version_1(path)
    before = path.read_bytes()
    with catalog.open_read_only(tmp_path) as cat:
        assert cat.records_at_path("photos", "b.jpg", bucket=BUCKET) == []
        assert cat.other_buckets_at_path("photos", "a.jpg", BUCKET) == [None]
    assert path.read_bytes() == before
    assert user_version(path) == 1


def test_batch_records_its_bucket(tmp_path: Path) -> None:
    bucket = "icedepot-123456789012-us-east-1"
    with catalog.open_catalog(tmp_path) as cat:
        batch = cat.start_batch("b1", "/Users/me/Pictures/x", "photos", bucket)
        assert batch.bucket == bucket
        assert cat.batch("b1") == batch


def test_records_at_path_use_the_alias_time(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        cat.start_batch("b1", "/src", "photos", BUCKET)
        obj = add(cat, "data/photos/a.jpg", batch_id="b1", mtime_ns=100)
        cat.add_alias(obj.id, "photos", "copy/a.jpg", "b1", mtime_ns=200)
        own = cat.records_at_path("photos", "a.jpg", bucket=BUCKET)
        alias = cat.records_at_path("photos", "copy/a.jpg", bucket=BUCKET)
        assert [(r.key, r.mtime_ns, r.bucket, r.size) for r in own] == [
            ("data/photos/a.jpg", 100, BUCKET, 10)
        ]
        assert [(r.key, r.mtime_ns, r.bucket) for r in alias] == [
            ("data/photos/a.jpg", 200, BUCKET)
        ]
        assert cat.records_at_path("photos", "nothing.jpg", bucket=BUCKET) == []


def test_records_at_path_are_verified_only(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        obj = add(cat, "data/photos/a.jpg", status=catalog.STATUS_UPLOADING)
        cat.add_alias(obj.id, "photos", "b.jpg", mtime_ns=1)
        add(cat, "data/photos/c.jpg", status=catalog.STATUS_MISSING)
        assert cat.records_at_path("photos", "a.jpg", bucket=BUCKET) == []
        assert cat.records_at_path("photos", "b.jpg", bucket=BUCKET) == []
        assert cat.records_at_path("photos", "c.jpg", bucket=BUCKET) == []


def test_record_seen(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        obj = add(cat, "data/photos/a.jpg", mtime_ns=100)
        cat.add_alias(obj.id, "photos", "copy/a.jpg", mtime_ns=None)
        own = cat.records_at_path("photos", "a.jpg", bucket=BUCKET)[0]
        alias = cat.records_at_path("photos", "copy/a.jpg", bucket=BUCKET)[0]
        assert own.alias_id is None
        assert alias.alias_id is not None
        cat.record_seen(own, 300)
        cat.record_seen(alias, 400)
        own = cat.records_at_path("photos", "a.jpg", bucket=BUCKET)[0]
        assert (own.mtime_ns, own.seen_mtime_ns, own.recorded_times()) == (100, 300, {100, 300})
        assert cat.records_at_path("photos", "copy/a.jpg", bucket=BUCKET)[0].mtime_ns == 400
        kept = cat.object_by_id(obj.id)
        assert kept is not None
        assert kept.mtime_ns == 100
    with catalog.open_read_only(tmp_path) as cat, pytest.raises(CatalogError, match="read-only"):
        cat.record_seen(own, 500)


# --- Version 3: media and thumbnails -------------------------------------------


def test_upgrade_from_version_2_adds_media_and_thumbs(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    make_version_1(path)
    raw(
        path,
        *[part for part in catalog.MIGRATIONS[1].split(";") if part.strip()],
        "PRAGMA user_version = 2",
    )
    with catalog.open_catalog(tmp_path) as cat:
        obj = cat.object_by_id(1)
        assert obj is not None
        assert obj.status == STATUS_VERIFIED
        assert cat.media_for(obj.id) is None
        assert cat.thumbs_for(obj.id) == []
    assert user_version(path) == catalog.SCHEMA_VERSION


def test_media_and_thumbs_are_replaced_not_doubled(tmp_path: Path) -> None:
    from icedepot.core.media import Media

    with catalog.open_catalog(tmp_path) as cat:
        cat.start_batch("b1", "/src", "photos")
        obj = add(cat, "data/photos/a.jpg")
        cat.set_media(obj.id, Media(kind="photo", captured_at="2020-01-01T00:00:00Z"))
        cat.set_media(
            obj.id,
            Media(
                kind="photo",
                captured_at="2019-07-14T16:12:33+07:00",
                captured_from="exif",
                width=4032,
                height=3024,
                camera="Apple iPhone 12",
                lat=7.89,
                lon=98.398,
            ),
        )
        cat.add_thumb(obj.id, "s256", "_thumbs/aa/aaaa/s256.webp", 10)
        cat.add_thumb(obj.id, "s256", "_thumbs/aa/aaaa/s256.webp", 12)
        cat.add_thumb(obj.id, "poster", "_thumbs/aa/aaaa/poster.webp", 30)
        record = cat.media_for(obj.id)
        assert record is not None
        assert record.captured_at == "2019-07-14T16:12:33+07:00"
        assert (record.captured_from, record.width, record.height) == ("exif", 4032, 3024)
        assert (record.camera, record.lat, record.lon, record.place) == (
            "Apple iPhone 12",
            7.89,
            98.398,
            None,
        )
        assert [(t.variant, t.bytes) for t in cat.thumbs_for(obj.id)] == [
            ("poster", 30),
            ("s256", 12),
        ]


# Catalog copies and replacing the content (m1-catalog-snapshots)


def test_copy_to_bytes_and_open_again(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path / "app") as cat:
        add(cat, "data/photos/a.jpg")
        image = cat.image()
    with catalog.from_image(image, "copy") as opened:
        found = opened.object_by_key("data/photos/a.jpg", bucket=BUCKET)
        assert found is not None and found.sha256 == SHA_A
        add(opened, "data/photos/b.jpg", SHA_B)  # writable, in memory
        assert opened.path is None


def test_read_only_catalog_gives_its_image(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path / "app") as cat:
        add(cat, "data/photos/a.jpg")
    with catalog.open_read_only(tmp_path / "app") as cat:
        image = cat.image()
    with catalog.from_image(image) as opened:
        assert opened.object_count() == 1


def test_bytes_from_another_program_are_refused(tmp_path: Path) -> None:
    other = tmp_path / "other.sqlite"
    raw(other, "PRAGMA application_id = 1234", "CREATE TABLE t (x)")
    with pytest.raises(CatalogError, match="not an IceDepot catalog"):
        catalog.from_image(other.read_bytes(), "other.sqlite")


def test_bytes_that_are_not_sqlite_are_refused() -> None:
    with pytest.raises(CatalogError, match="not a usable IceDepot catalog"):
        catalog.from_image(b"hello" * 200, "junk")


def test_bytes_from_a_newer_icedepot_are_refused(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path / "app") as cat:
        image = cat.image()
    path = tmp_path / "newer.sqlite"
    path.write_bytes(image)
    raw(path, f"PRAGMA user_version = {catalog.SCHEMA_VERSION + 1}")
    with pytest.raises(CatalogError, match="newer IceDepot"):
        catalog.from_image(path.read_bytes(), "newer")


def test_damaged_bytes_are_refused(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path / "app") as cat:
        many_rows(cat)
        for number in range(300):
            add(cat, f"data/photos/{number:04}-{'x' * 200}.jpg")
        image = bytearray(cat.image())
    # Scramble a page in the middle: the header still says IceDepot, the content is broken.
    middle = len(image) // 2
    image[middle : middle + 2048] = bytes(range(256)) * 8
    with pytest.raises(CatalogError):
        catalog.from_image(bytes(image), "damaged")


# Version 5 triggers on aliases: the upgrade from version 3 to 4 rebuilds objects (dropping its
# triggers) but not aliases, so a fake older catalog must drop these itself.
ALIAS_TRIGGERS = ("aliases_search_insert", "aliases_search_update", "aliases_search_delete")


def test_older_bytes_are_upgraded_in_memory(tmp_path: Path) -> None:
    path = tmp_path / "app" / "catalog.sqlite"
    with catalog.open_catalog(tmp_path / "app") as cat:
        add(cat, "data/photos/a.jpg")
    raw(
        path,
        "DROP TABLE thumbs",
        "DROP TABLE media",
        "DROP TABLE search",
        "DROP TABLE moves",
        "DROP TABLE folders",
        *(f"DROP TRIGGER {name}" for name in ALIAS_TRIGGERS),
        "PRAGMA user_version = 2",
    )
    with catalog.from_image(path.read_bytes(), "old") as opened:
        assert opened.object_count() == 1
        assert opened.thumbs_for(1) == []
    assert user_version(path) == 2


def test_copy_to_a_new_file_never_replaces(tmp_path: Path) -> None:
    target = tmp_path / "copy.sqlite"
    with catalog.open_catalog(tmp_path / "app") as cat:
        add(cat, "data/photos/a.jpg")
        cat.copy_to(target)
        with pytest.raises(CatalogError, match="already exists"):
            cat.copy_to(target)
    with catalog.open_read_only(tmp_path / "copy-folder") as empty:
        assert empty.object_count() == 0
    with closing(sqlite3.connect(target)) as db:
        assert db.execute("SELECT key FROM objects").fetchall() == [("data/photos/a.jpg",)]


def test_copy_to_an_unwritable_place(tmp_path: Path) -> None:
    with (
        catalog.open_catalog(tmp_path / "app") as cat,
        pytest.raises(CatalogError, match="cannot be written"),
    ):
        cat.copy_to(tmp_path / "no-such-folder" / "copy.sqlite")


def test_load_from_replaces_the_content(tmp_path: Path) -> None:
    folder = tmp_path / "app"
    with catalog.open_catalog(folder) as cat:
        add(cat, "data/photos/a.jpg")
    other = catalog.open_in_memory()
    add(other, "data/photos/b.jpg", SHA_B)
    add(other, "data/photos/c.jpg", SHA_B)
    with catalog.open_catalog(folder) as cat:
        cat.load_from(other)
    other.close()
    with catalog.open_read_only(folder) as cat:
        assert cat.object_by_key("data/photos/a.jpg", bucket=BUCKET) is None
        assert cat.object_count() == 2
    assert sorted(p.name for p in folder.iterdir()) == ["catalog.sqlite"]


def test_load_from_refused_when_read_only(tmp_path: Path) -> None:
    catalog.open_catalog(tmp_path / "app").close()
    with (
        catalog.open_read_only(tmp_path / "app") as cat,
        catalog.open_in_memory() as other,
        pytest.raises(CatalogError, match="read-only"),
    ):
        cat.load_from(other)


def test_rebuild_queries(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path / "app") as cat:
        cat.record_batch(
            "B1",
            source="(rebuilt)",
            collection="photos",
            started_at="2026-12-17T06:42:09+00:00",
            bucket="bucket",
            files=2,
            size=20,
        )
        first = add(cat, "data/photos/a.jpg", batch_id="B1")
        second = add(cat, "data/photos/b.jpg", SHA_B, batch_id="B1")
        cat.add_thumb(first.id, "s256", "_thumbs/aa/x/s256.webp", 5)
        assert cat.batch_ids() == {"B1"}
        assert cat.batch_count() == 1
        assert [obj.key for obj in cat.all_objects()] == [first.key, second.key]
        assert [obj.key for obj in cat.objects_without_thumbs(bucket=BUCKET)] == [second.key]
        batch = cat.batch("B1")
        assert batch is not None and batch.finished_at is None and batch.files == 2


@pytest.mark.parametrize(
    "statement",
    [
        'ALTER TABLE objects ADD COLUMN "x) SELECT 1; --" TEXT',
        "ALTER TABLE thumbs RENAME COLUMN bytes TO size",
    ],
)
def test_bytes_with_other_columns_are_refused(tmp_path: Path, statement: str) -> None:
    with catalog.open_catalog(tmp_path / "app") as cat:
        image = cat.image()
    path = tmp_path / "planted.sqlite"
    path.write_bytes(image)
    raw(path, statement)
    with pytest.raises(CatalogError, match="does not have the columns of an IceDepot catalog"):
        catalog.from_image(path.read_bytes(), "planted")


def test_recent_batches_are_the_finished_ones_of_the_bucket() -> None:
    with catalog.open_catalog() as cat:
        for number, bucket in enumerate(["one", "two", "one", "one"]):
            cat.start_batch(f"run-{number}", f"/photos/{number}", "c", bucket)
        for number in (0, 1, 2):
            cat.finish_batch(f"run-{number}", files=1, size=1, report="{}")
        assert [batch.id for batch in cat.recent_batches("one")] == ["run-2", "run-0"]
        assert [batch.id for batch in cat.recent_batches("one", 1)] == ["run-2"]
        assert cat.recent_batches(None) == []
