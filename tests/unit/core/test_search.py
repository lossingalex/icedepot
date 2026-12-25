# SPDX-License-Identifier: Apache-2.0
"""Search and filters over the catalog: specs/catalog-search. Temporary folders only."""

import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from icedepot.core import catalog, search
from icedepot.core.catalog import STATUS_UPLOADING, STATUS_VERIFIED
from icedepot.core.media import Media
from icedepot.core.search import SearchError, make_query

BUCKET = "icedepot-123456789012-us-east-1"
OTHER_BUCKET = "icedepot-123456789012-eu-west-1"
SHA = "a" * 64


def ns(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp()) * 1_000_000_000


@pytest.fixture
def cat() -> Iterator[catalog.Catalog]:
    with closing(catalog.open_in_memory()) as opened:
        yield opened


def add(
    cat: catalog.Catalog,
    key: str,
    *,
    size: int = 10,
    status: str = STATUS_VERIFIED,
    bucket: str = BUCKET,
    mtime: str = "2020-03-04T12:00:00",
    taken: str | None = None,
    kind: str | None = None,
    camera: str | None = None,
) -> catalog.ArchivedObject:
    collection, _, rel_path = key.partition("/")
    found = cat.add_object(
        bucket=bucket,
        key=f"data/{key}",
        collection=collection,
        rel_path=rel_path,
        size=size,
        sha256=SHA,
        mtime_ns=ns(mtime),
        status=status,
    )
    if kind:
        cat.set_media(found.id, Media(kind=kind, captured_at=taken, camera=camera))
    return found


def paths(cat: catalog.Catalog, bucket: str | None = BUCKET, **values: object) -> list[str]:
    results = search.search(cat, bucket, make_query(**values))  # type: ignore[arg-type]
    return [f"{hit.collection}/{hit.path}" for hit in results.items]


def test_words_in_any_order(cat: catalog.Catalog) -> None:
    add(cat, "photos/Samui 2019/IMG_0042.mp4", kind="video")
    add(cat, "photos/Phuket/IMG_0043.mp4", kind="video")
    assert paths(cat, words="mp4 samui") == ["photos/Samui 2019/IMG_0042.mp4"]


def test_start_of_a_word_and_accents(cat: catalog.Catalog) -> None:
    add(cat, "photos/Été/plage.jpg")
    add(cat, "photos/winter/snow.jpg")
    assert paths(cat, words="ete pla") == ["photos/Été/plage.jpg"]
    assert paths(cat, words="ÉTÉ") == ["photos/Été/plage.jpg"]
    assert paths(cat, words="lage") == []


def test_separators_split_words(cat: catalog.Catalog) -> None:
    add(cat, "photos/trip-2019/beach_day.final.jpg")
    for words in ("beach", "day", "final", "trip 2019", "jpg"):
        assert paths(cat, words=words) == ["photos/trip-2019/beach_day.final.jpg"], words


@pytest.mark.parametrize(
    "words", ['"beach" OR NEAR(', "beach*", "-beach", "beach AND", "(beach)", "beach:x", "^bea"]
)
def test_search_syntax_is_just_words(cat: catalog.Catalog, words: str) -> None:
    add(cat, "photos/beach.jpg")
    add(cat, "photos/near/or.jpg")
    found = paths(cat, words=words)
    assert "photos/near/or.jpg" not in found or "near" in words.lower()


def test_quotes_and_symbols_only(cat: catalog.Catalog) -> None:
    add(cat, "photos/a.jpg")
    assert search.match_expression('" * ( ) -') is None
    assert paths(cat, words='" * ( ) -') == ["photos/a.jpg"]


def test_no_words_finds_every_file(cat: catalog.Catalog) -> None:
    add(cat, "photos/a.jpg")
    add(cat, "docs/b.pdf")
    assert len(paths(cat)) == 2


def test_alias_paths_are_found(cat: catalog.Catalog) -> None:
    found = add(cat, "photos/IMG_1.jpg")
    cat.add_alias(found.id, "copies", "holiday/beach.jpg")
    assert paths(cat, words="beach") == ["photos/IMG_1.jpg"]
    assert paths(cat, words="copies holiday") == ["photos/IMG_1.jpg"]


def test_camera_place_date_and_kind_are_found(cat: catalog.Catalog) -> None:
    found = add(cat, "photos/IMG_1.jpg", kind="photo", taken="2019-07-14T10:00:00", camera="Canon")
    cat.set_media(
        found.id,
        Media(kind="photo", captured_at="2019-07-14T10:00:00", camera="Canon EOS R6", lens="RF"),
    )
    add(cat, "photos/IMG_2.jpg")
    assert paths(cat, words="canon eos") == ["photos/IMG_1.jpg"]
    assert paths(cat, words="2019") == ["photos/IMG_1.jpg"]
    assert paths(cat, words="photo img_1") == ["photos/IMG_1.jpg"]


def test_other_bucket_is_not_searched(cat: catalog.Catalog) -> None:
    add(cat, "photos/beach.jpg", bucket=OTHER_BUCKET)
    assert paths(cat, words="beach") == []
    assert paths(cat, bucket=OTHER_BUCKET, words="beach") == ["photos/beach.jpg"]
    assert search.search(cat, None, make_query()).total == 0


def test_index_follows_path_changes_and_deletes(cat: catalog.Catalog) -> None:
    found = add(cat, "photos/old.jpg")
    cat.add_alias(found.id, "copies", "dup.jpg")
    cat._execute("UPDATE objects SET rel_path = 'new.jpg' WHERE id = ?", (found.id,))
    assert paths(cat, words="old") == []
    assert paths(cat, words="new") == ["photos/new.jpg"]
    cat._execute("DELETE FROM aliases WHERE object_id = ?", (found.id,))
    assert paths(cat, words="dup") == []
    cat._execute("DELETE FROM objects WHERE id = ?", (found.id,))
    assert cat.query("SELECT count(*) FROM search") == [(0,)]


def test_media_recorded_twice_is_indexed_once(cat: catalog.Catalog) -> None:
    found = add(cat, "photos/a.jpg", kind="photo", camera="Nikon")
    cat.set_media(found.id, Media(kind="photo", camera="Fujifilm"))
    assert paths(cat, words="nikon") == []
    assert paths(cat, words="fuji") == ["photos/a.jpg"]
    assert cat.query("SELECT count(*) FROM search") == [(1,)]


def test_filter_by_type_and_year(cat: catalog.Catalog) -> None:
    add(cat, "photos/a.jpg", kind="photo", taken="2019-03-01T10:00:00")
    add(cat, "photos/b.jpg", kind="photo", taken="2020-01-01T10:00:00+07:00")
    add(cat, "photos/c.mp4", kind="video", taken="2019-05-01T10:00:00")
    add(cat, "photos/d.jpg", kind="photo", taken="2019-12-31T23:59:00+07:00")
    found = paths(cat, kinds=["photo"], date_from="2019-01-01", date_to="2019-12-31")
    assert found == ["photos/d.jpg", "photos/a.jpg"]


def test_filter_large_videos(cat: catalog.Catalog) -> None:
    add(cat, "photos/small.mp4", size=10_000_000, kind="video")
    add(cat, "photos/large.mp4", size=150_000_000, kind="video")
    add(cat, "photos/large.jpg", size=150_000_000, kind="photo")
    assert paths(cat, kinds=["video"], min_size="100MB") == ["photos/large.mp4"]
    assert paths(cat, max_size="10MB") == ["photos/small.mp4"]


def test_type_and_date_without_media(cat: catalog.Catalog) -> None:
    add(cat, "docs/notes.pdf", mtime="2020-03-04T12:00:00")
    add(cat, "photos/IMG.JPG", mtime="2020-03-04T12:00:00")
    add(cat, "photos/clip.MOV", mtime="2021-01-01T12:00:00")
    assert paths(cat, kinds=["other"], date_from="2020-03-01", date_to="2020-03-31") == [
        "docs/notes.pdf"
    ]
    assert paths(cat, kinds=["photo"]) == ["photos/IMG.JPG"]
    assert paths(cat, kinds=["video", "photo"], sort="path") == [
        "photos/clip.MOV",
        "photos/IMG.JPG",
    ]


def test_filter_by_camera_and_folder(cat: catalog.Catalog) -> None:
    add(cat, "photos/a.jpg", kind="photo", camera="Apple iPhone 12")
    add(cat, "photos/b.jpg", kind="photo", camera="Canon 100%_x")
    add(cat, "family/c.jpg", kind="photo", camera="Apple iPhone 15")
    assert paths(cat, camera="iphone", sort="path") == ["family/c.jpg", "photos/a.jpg"]
    assert paths(cat, camera="iphone", folder="photos") == ["photos/a.jpg"]
    assert paths(cat, camera="100%_") == ["photos/b.jpg"]
    assert paths(cat, camera="0%x") == []


def test_filter_by_a_folder_further_down(cat: catalog.Catalog) -> None:
    add(cat, "photo/mobile/a.jpg")
    add(cat, "photo/mobile/2016/b.jpg")
    add(cat, "photo/mobile2/c.jpg")
    add(cat, "photo/d.jpg")
    below = ["photo/mobile/2016/b.jpg", "photo/mobile/a.jpg"]
    assert paths(cat, folder="photo/mobile", sort="path") == below
    assert paths(cat, folder="/photo/mobile/", sort="path") == below
    assert len(paths(cat, folder="photo")) == 4
    assert paths(cat, folder="photo/mob") == []


def test_status_filter(cat: catalog.Catalog) -> None:
    add(cat, "photos/up.jpg", status=STATUS_UPLOADING)
    add(cat, "photos/ok.jpg")
    assert paths(cat) == ["photos/ok.jpg"]
    assert paths(cat, statuses=["uploading"]) == ["photos/up.jpg"]
    assert len(paths(cat, statuses=["uploading", "verified"])) == 2


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"kinds": ["song"]}, "song"),
        ({"statuses": ["gone"]}, "gone"),
        ({"sort": "random"}, "random"),
        ({"date_from": "2020-02-01", "date_to": "2020-01-01"}, "before"),
        ({"date_from": "yesterday"}, "yesterday"),
        ({"min_size": "big"}, "big"),
        ({"min_size": "10MB", "max_size": "1MB"}, "smaller"),
        ({"limit": 0}, "between"),
        ({"limit": 1001}, "between"),
        ({"offset": -1}, "negative"),
    ],
)
def test_wrong_values(values: dict[str, object], message: str) -> None:
    with pytest.raises(SearchError, match=message):
        make_query(**values)  # type: ignore[arg-type]


def test_negative_size_is_refused() -> None:
    with pytest.raises(SearchError, match="negative"):
        search.Query(min_size=-1).check()


@pytest.mark.parametrize(
    ("text", "size"),
    [
        ("2000", 2000),
        ("500KB", 500_000),
        ("500 kb", 500_000),
        ("10MB", 10_000_000),
        ("1.5GB", 1_500_000_000),
        ("2 TB", 2_000_000_000_000),
        ("7 bytes", 7),
        ("3k", 3000),
    ],
)
def test_sizes(text: str, size: int) -> None:
    assert search.parse_size(text) == size


def test_sort_orders(cat: catalog.Catalog) -> None:
    add(cat, "photos/b.jpg", size=30, kind="photo", taken="2019-01-01T00:00:00")
    add(cat, "photos/A.jpg", size=10, kind="photo", taken="2021-01-01T00:00:00")
    add(cat, "photos/c.jpg", size=20, kind="photo", taken="2020-01-01T00:00:00")
    assert paths(cat) == ["photos/A.jpg", "photos/c.jpg", "photos/b.jpg"]
    assert paths(cat, sort="oldest") == ["photos/b.jpg", "photos/c.jpg", "photos/A.jpg"]
    assert paths(cat, sort="path") == ["photos/A.jpg", "photos/b.jpg", "photos/c.jpg"]
    assert paths(cat, sort="largest") == ["photos/b.jpg", "photos/c.jpg", "photos/A.jpg"]
    assert paths(cat, sort="smallest") == ["photos/A.jpg", "photos/c.jpg", "photos/b.jpg"]
    # Best match needs words; without them it falls back to newest.
    assert paths(cat, sort="best") == ["photos/A.jpg", "photos/c.jpg", "photos/b.jpg"]


def test_best_match_first(cat: catalog.Catalog) -> None:
    add(cat, "photos/beach/beach/beach.jpg", taken="2019-01-01T00:00:00", kind="photo")
    add(cat, "photos/x/beach-and-many-other-words-here-too.jpg", kind="photo")
    found = paths(cat, words="beach", sort="best")
    assert found[0] == "photos/beach/beach/beach.jpg"


def test_paging_and_total(cat: catalog.Catalog) -> None:
    for number in range(250):
        add(cat, f"photos/{number:03}.jpg")
    results = search.search(cat, BUCKET, make_query(limit=100, offset=200, sort="path"))
    assert results.total == 250
    assert len(results.items) == 50
    assert results.items[0].path == "200.jpg"


def test_outline_and_keys(cat: catalog.Catalog) -> None:
    add(cat, "photos/a.jpg", kind="photo", taken="2019-07-02T10:00:00", size=5)
    add(cat, "photos/b.jpg", kind="photo", taken="2019-07-09T10:00:00")
    add(cat, "photos/c.mov", kind="video", taken="2021-01-01T10:00:00")
    add(cat, "photos/d.txt")
    add(cat, "photos/late.jpg", status=STATUS_UPLOADING)
    everything = search.search(cat, BUCKET, search.make_query())
    outline = search.outline(cat, BUCKET, search.make_query())
    assert sum(outline.kinds.values()) == everything.total
    assert sum(count for _, count in outline.months) == everything.total
    assert outline.size == sum(hit.size for hit in everything.items)
    assert [key for key, _ in outline.months] == sorted(
        {(hit.date or "")[:7] for hit in everything.items}, reverse=True
    )
    # The type filter narrows the months, not the counts of the types.
    videos = search.outline(cat, BUCKET, search.make_query(kinds=["video"]))
    assert videos.kinds == outline.kinds
    assert sum(count for _, count in videos.months) == outline.kinds["video"]

    one = everything.items[0].key
    only = replace(search.make_query(), keys=frozenset({one, "data/none"}))
    assert [hit.key for hit in search.search(cat, BUCKET, only).items] == [one]
    assert sum(search.outline(cat, BUCKET, only).kinds.values()) == 1
    nothing = search.outline(cat, None, search.make_query())
    assert (nothing.months, nothing.size) == ([], 0)


def test_hit_details_and_json(cat: catalog.Catalog) -> None:
    found = add(cat, "photos/trip/IMG_1.jpg", size=1234, kind="photo", camera="Canon")
    cat.set_media(found.id, Media(kind="photo", captured_at="2019-07-14T10:00:00", camera="Canon"))
    # No code records places yet (offline place names come later); the index follows the table.
    cat._execute("UPDATE media SET place = 'Samui' WHERE object_id = ?", (found.id,))
    cat.add_thumb(found.id, "s256", f"_thumbs/{SHA}/s256.webp", 99)
    cat.add_thumb(found.id, "p1600", f"_thumbs/{SHA}/p1600.webp", 999)
    results = search.search(cat, BUCKET, make_query(words="samui"))
    hit = results.items[0]
    assert hit.name == "IMG_1.jpg"
    assert hit.key == "data/photos/trip/IMG_1.jpg"
    assert (hit.size, hit.kind, hit.date, hit.camera, hit.place) == (
        1234,
        "photo",
        "2019-07-14",
        "Canon",
        "Samui",
    )
    assert hit.thumb == f"_thumbs/{SHA}/s256.webp"
    data = results.as_dict()
    assert data["bucket"] == BUCKET
    assert data["total"] == 1
    assert data["items"][0]["path"] == "trip/IMG_1.jpg"


def test_read_only_catalog_is_searched(tmp_path: Path) -> None:
    with catalog.open_catalog(tmp_path) as writable:
        add(writable, "photos/beach.jpg")
    with catalog.open_read_only(tmp_path) as read_only:
        assert paths(read_only, words="beach") == ["photos/beach.jpg"]


# Speed: find any file in under a second (SPEC 14, M2 exit criterion).

LARGE = 100_000
PLACES = ("Samui", "Phuket", "Chiang Mai", "Bangkok", "Paris", "Lyon", "Tahiti", "Singapore")
CAMERAS = ("Apple iPhone 12", "Canon EOS R6", "Sony A7 III", "Fujifilm X-T4", None)


def build_large_catalog(folder: Path) -> None:
    """A catalog file with LARGE objects, media records, aliases and thumbnails."""
    with catalog.open_catalog(folder):
        pass
    with closing(sqlite3.connect(catalog.catalog_path(folder))) as db:
        db.execute("BEGIN")
        objects = []
        media_rows = []
        thumbs = []
        aliases = []
        for number in range(LARGE):
            place = PLACES[number % len(PLACES)]
            year = 2005 + number % 20
            video = number % 7 == 0
            name = f"{'VID' if video else 'IMG'}_{number:06}.{'mp4' if video else 'jpg'}"
            rel_path = f"{year}/{place}/{name}"
            objects.append(
                (
                    number + 1,
                    BUCKET,
                    "us-east-1",
                    f"data/photos/{rel_path}",
                    "photos",
                    rel_path,
                    (number % 5000) * 100_000,
                    f"{number:064x}",
                    ns(f"{year}-01-01T00:00:00"),
                    STATUS_VERIFIED,
                )
            )
            media_rows.append(
                (
                    number + 1,
                    "video" if video else "photo",
                    f"{year}-{1 + number % 12:02}-{1 + number % 28:02}T10:00:00",
                    CAMERAS[number % len(CAMERAS)],
                    place,
                )
            )
            thumbs.append((number + 1, "s256", f"_thumbs/{number:064x}/s256.webp", 9000))
            if number % 10 == 0:
                aliases.append((number + 1, "copies", f"backup/{name}"))
        db.executemany(
            "INSERT INTO objects (id, bucket, region, key, collection, rel_path, size, sha256, "
            "mtime_ns, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            objects,
        )
        db.executemany(
            "INSERT INTO media (object_id, kind, captured_at, camera, place) "
            "VALUES (?, ?, ?, ?, ?)",
            media_rows,
        )
        db.executemany(
            "INSERT INTO thumbs (object_id, variant, key, bytes) VALUES (?, ?, ?, ?)", thumbs
        )
        db.executemany(
            "INSERT INTO aliases (object_id, collection, rel_path) VALUES (?, ?, ?)", aliases
        )
        db.execute("COMMIT")


@pytest.fixture(scope="module")
def large_catalog(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("large-catalog")
    build_large_catalog(folder)
    return folder


SPEED_QUERIES = {
    "one file by name": {"words": "IMG_054321"},
    "words": {"words": "samui 2017 mp4"},
    "a common word": {"words": "img"},
    "an alias path": {"words": "backup VID_000070"},
    "filters only": {
        "kinds": ["video"],
        "date_from": "2010-01-01",
        "date_to": "2015-12-31",
        "min_size": "10MB",
        "camera": "canon",
    },
    "words and filters": {"words": "phuket", "kinds": ["photo"], "date_from": "2018-01-01"},
    "everything, largest first": {"sort": "largest"},
    "everything, oldest first": {"sort": "oldest", "offset": 50_000},
}


@pytest.mark.slow
@pytest.mark.xdist_group("large-catalog")  # one process, so it is built once
@pytest.mark.parametrize("name", SPEED_QUERIES)
def test_find_any_file_in_under_a_second(large_catalog: Path, name: str) -> None:
    started = time.perf_counter()
    with catalog.open_read_only(large_catalog) as cat:
        results = search.search(cat, BUCKET, make_query(**SPEED_QUERIES[name]))  # type: ignore[arg-type]
    took = time.perf_counter() - started
    assert results.total > 0, name
    assert took < 1.0, f"{name} took {took:.2f} s"


@pytest.mark.slow
@pytest.mark.xdist_group("large-catalog")  # one process, so it is built once
def test_large_catalog_finds_the_right_file(large_catalog: Path) -> None:
    with catalog.open_read_only(large_catalog) as cat:
        results = search.search(cat, BUCKET, make_query(words="IMG_054321"))
        assert [hit.path for hit in results.items] == ["2006/Phuket/IMG_054321.jpg"]
        assert cat.query("SELECT count(*) FROM search") == [(LARGE,)]


# Catalog version 5: the index is built when an older catalog is upgraded (specs/catalog).


def make_version_4(path: Path) -> None:
    with closing(sqlite3.connect(path)) as db:
        for migration in catalog.MIGRATIONS[:4]:
            for statement in catalog._statements(migration):
                db.execute(statement)
        db.execute(
            "INSERT INTO objects (bucket, region, key, collection, rel_path, size, sha256, "
            "mtime_ns, status) VALUES (?, 'us-east-1', 'data/photos/samui/IMG_1.jpg', "
            "'photos', 'samui/IMG_1.jpg', 10, 'aaaa', 5, 'verified')",
            (BUCKET,),
        )
        db.execute(
            "INSERT INTO aliases (object_id, collection, rel_path) VALUES (1, 'copies', 'b.jpg')"
        )
        db.execute(
            "INSERT INTO media (object_id, kind, captured_at, camera) "
            "VALUES (1, 'photo', '2019-07-14T10:00:00', 'Canon EOS R6')"
        )
        db.execute(f"PRAGMA application_id = {catalog.APPLICATION_ID}")
        db.execute("PRAGMA user_version = 4")
        db.commit()


def test_upgrade_from_version_4_builds_the_index(tmp_path: Path) -> None:
    make_version_4(catalog.catalog_path(tmp_path))
    with catalog.open_catalog(tmp_path) as cat:
        for words in ("samui", "copies b", "canon", "2019 photo"):
            assert paths(cat, words=words) == ["photos/samui/IMG_1.jpg"], words
        assert cat.media_for(1) is not None
    with closing(sqlite3.connect(catalog.catalog_path(tmp_path))) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == catalog.SCHEMA_VERSION


def test_read_only_upgrade_builds_the_index_in_memory(tmp_path: Path) -> None:
    path = catalog.catalog_path(tmp_path)
    make_version_4(path)
    before = path.read_bytes()
    with catalog.open_read_only(tmp_path) as cat:
        assert paths(cat, words="samui") == ["photos/samui/IMG_1.jpg"]
    assert path.read_bytes() == before


def test_migration_scripts_keep_trigger_bodies_whole() -> None:
    script = "CREATE TABLE t (x); CREATE TRIGGER g AFTER INSERT ON t BEGIN SELECT 1; SELECT 2; END;"
    assert [part.strip() for part in catalog._statements(script)] == [
        "CREATE TABLE t (x);",
        "CREATE TRIGGER g AFTER INSERT ON t BEGIN SELECT 1; SELECT 2; END;",
    ]


def test_sqlite_has_fts5() -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
