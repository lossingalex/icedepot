# SPDX-License-Identifier: Apache-2.0
"""The local catalog: specs/catalog. Temporary folders only."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from icedepot.core import catalog
from icedepot.core.catalog import STATUS_VERIFIED, CatalogError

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
    return cat.add_object(**values)  # type: ignore[arg-type]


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
        assert cat.object_by_key("data/photos/a.jpg") is not None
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
        assert cat.verified_by_sha256(SHA_A) is None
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
        assert cat.verified_by_sha256(SHA_A) is None
        first = add(cat, "data/photos/a.jpg")
        add(cat, "data/photos/a2.jpg")
        found = cat.verified_by_sha256(SHA_A)
        assert found is not None
        assert found.key == "data/photos/a.jpg"
        assert found.id == first.id


def test_same_key_twice_is_refused(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        add(cat, "data/photos/a.jpg", SHA_A)
        with pytest.raises(CatalogError, match="refused"):
            add(cat, "data/photos/a.jpg", SHA_B)
        found = cat.object_by_key("data/photos/a.jpg")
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
        found = cat.object_by_key("data/photos/a.jpg")
        assert found is not None
        assert found.status == catalog.STATUS_MISSING


def test_path_found_through_an_alias(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        obj = add(cat, "data/photos/a.jpg")
        cat.add_alias(obj.id, "photos", "b.jpg")
        assert [o.key for o in cat.objects_at_path("photos", "b.jpg")] == ["data/photos/a.jpg"]
        assert [o.key for o in cat.objects_at_path("photos", "a.jpg")] == ["data/photos/a.jpg"]
        assert cat.objects_at_path("other", "b.jpg") == []
        with pytest.raises(CatalogError):
            cat.add_alias(obj.id, "photos", "b.jpg")


def test_path_can_hold_several_contents(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as cat:
        add(cat, "data/photos/a.jpg", SHA_A)
        add(cat, "data/photos/a (2).jpg", SHA_B, rel_path="a.jpg")
        assert {o.sha256 for o in cat.objects_at_path("photos", "a.jpg")} == {SHA_A, SHA_B}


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
        assert cat.keys_with_prefix("data/p/IMG (") == {"data/p/IMG (2).jpg"}
        assert cat.keys_with_prefix("data/p/IMG_%") == {"data/p/IMG_%x.jpg"}
        assert cat.keys_with_prefix("data/p/IMG_") == {"data/p/IMG_%x.jpg"}
