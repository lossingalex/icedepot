# SPDX-License-Identifier: Apache-2.0
"""Apple Photos import core (specs/apple-photos-import). Fake library, temporary folders."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from icedepot.core import archive_delete, catalog, photos_import
from icedepot.core.photos_import import (
    ARCHIVED_ALBUM,
    GB,
    Album,
    PhotosError,
    Selection,
)
from tests.photos_fakes import FakeLibrary, item

ALBUMS = [Album("Trips", 2), Album("Family", 1), Album(ARCHIVED_ALBUM, 1)]
TODAY = date(2026, 12, 18)


def sample() -> list[photos_import.PhotoItem]:
    return [
        item("new", taken="2025-03-01T08:00:00", albums=("Family",)),
        item("old", taken="2015-05-01T08:00:00", albums=("Trips",)),
        item("mid", taken="2019-07-14T10:00:00", albums=("Trips",), live=True),
        item("done", taken="2014-01-01T08:00:00", albums=(ARCHIVED_ALBUM,)),
    ]


def uuids(items: list[photos_import.PhotoItem]) -> list[str]:
    return [one.uuid for one in items]


def test_select_everything_oldest_first_without_archived_items() -> None:
    assert uuids(photos_import.select(sample(), Selection(), ALBUMS, TODAY)) == [
        "old",
        "mid",
        "new",
    ]


def test_select_filters_combine() -> None:
    by_album = Selection(albums=("Trips",))
    assert uuids(photos_import.select(sample(), by_album, ALBUMS, TODAY)) == ["old", "mid"]
    dates = Selection(start=date(2019, 7, 14), end=date(2025, 3, 1))
    assert uuids(photos_import.select(sample(), dates, ALBUMS, TODAY)) == ["mid", "new"]
    until = Selection(end=date(2019, 12, 31))
    assert uuids(photos_import.select(sample(), until, ALBUMS, TODAY)) == ["old", "mid"]
    older = Selection(older_than=7)
    assert uuids(photos_import.select(sample(), older, ALBUMS, TODAY)) == ["old", "mid"]
    both = Selection(albums=("Trips",), older_than=10)
    assert uuids(photos_import.select(sample(), both, ALBUMS, TODAY)) == ["old"]


def test_select_mixes_naive_and_aware_times() -> None:
    items = [
        item("aware", taken="2019-01-01T08:00:00+07:00"),
        item("naive", taken="2018-01-01T08:00:00"),
    ]
    assert uuids(photos_import.select(items, Selection(), [], TODAY)) == ["naive", "aware"]


@pytest.mark.parametrize(
    ("selection", "message"),
    [
        (Selection(albums=("Nowhere",)), "no album named 'Nowhere'"),
        (Selection(older_than=-1), "0 or more"),
        (Selection(start=date(2020, 1, 1), end=date(2019, 1, 1)), "--from is after --to"),
    ],
)
def test_select_refuses(selection: Selection, message: str) -> None:
    with pytest.raises(PhotosError, match=message):
        photos_import.select(sample(), selection, ALBUMS, TODAY)


def test_years_before_29_february() -> None:
    assert photos_import.years_before(date(2024, 2, 29), 1) == date(2023, 2, 28)
    assert photos_import.years_before(date(2026, 12, 18), 5) == date(2021, 12, 18)


def test_take_chunk() -> None:
    items = [item(str(n), size=3 * GB) for n in range(3)]
    assert uuids(photos_import.take_chunk(items, 7 * GB)) == ["0", "1"]
    assert uuids(photos_import.take_chunk(items, 1)) == ["0"]
    assert photos_import.take_chunk([], GB) == []


def test_summarize() -> None:
    items = [item("a", live=True, size=5), item("b", cloud_only=True, size=7)]
    assert photos_import.summarize(items) == photos_import.Summary(
        items=2, size=12, live=1, cloud_only=1
    )


def test_staged_names_by_day_with_numbers_for_clashes() -> None:
    items = [
        item("a", "IMG_0001.JPG"),
        item("b", "img_0001.heic"),
        item("c", "IMG_0001.JPG"),
        item("d", "IMG_0001.JPG", taken="2019-07-15T10:00:00"),
        item("e", "a/b\\..JPG"),
        item("f", ".JPG"),
    ]
    names = photos_import.staged_names(items)
    assert names["a"] == photos_import.Staged("2019/2019-07-14", "IMG_0001")
    assert names["b"].stem == "img_0001 (2)"
    assert names["c"].stem == "IMG_0001 (3)"
    assert names["d"] == photos_import.Staged("2019/2019-07-15", "IMG_0001")
    assert "/" not in names["e"].stem and "\\" not in names["e"].stem
    assert names["f"].stem == ".JPG"


def test_check_staging(tmp_path: Path) -> None:
    photos_import.check_staging(tmp_path / "staging")
    with pytest.raises(PhotosError, match="inside a Photos library"):
        photos_import.check_staging(tmp_path / "Photos Library.photoslibrary" / "x")


def test_check_space() -> None:
    photos_import.check_space(6 * GB, 5 * GB)
    with pytest.raises(PhotosError, match=r"has 5\.5 GB free and this chunk needs 6\.0 GB"):
        photos_import.check_space(int(5.5 * GB), 5 * GB)


def test_new_chunk_folder_is_never_an_existing_one(tmp_path: Path) -> None:
    now = datetime(2026, 12, 18, 6, 0, 0, tzinfo=UTC)
    first = photos_import.new_chunk_folder(tmp_path / "staging", now)
    second = photos_import.new_chunk_folder(tmp_path / "staging", now)
    assert first.name == "chunk-20261218-060000"
    assert second.name == "chunk-20261218-060000-2"
    assert first.is_dir() and second.is_dir()


def test_new_chunk_folder_gives_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real_mkdir = Path.mkdir

    def taken(self: Path, *args: object, **kwargs: object) -> None:
        if kwargs.get("exist_ok"):
            real_mkdir(self, parents=True, exist_ok=True)
            return
        raise FileExistsError(str(self))

    staging = tmp_path / "staging"
    staging.mkdir()
    monkeypatch.setattr(Path, "mkdir", taken)
    with pytest.raises(PhotosError, match="Could not make a new chunk folder"):
        photos_import.new_chunk_folder(staging, datetime(2026, 1, 1, tzinfo=UTC))


def test_export_chunk_keeps_live_photos_together(tmp_path: Path) -> None:
    items = [
        item("live", "IMG_0001.HEIC", live=True),
        item("plain", "IMG_0002.JPG", edited=True),
        item("broken", "IMG_0003.JPG"),
        item("half", "IMG_0004.HEIC", live=True),
    ]
    library = FakeLibrary(items, broken={"broken"}, no_video={"half"})
    seen: list[int] = []
    exported = photos_import.export_chunk(
        library, items, tmp_path, edited=True, progress=lambda n, _: seen.append(n)
    )
    assert seen == [1, 2, 3, 4]
    by_uuid = {one.item.uuid: one for one in exported}
    assert by_uuid["live"].files == [
        "2019/2019-07-14/IMG_0001.HEIC",
        "2019/2019-07-14/IMG_0001.HEIC.xmp",
        "2019/2019-07-14/IMG_0001.mov",
    ]
    assert by_uuid["live"].problem is None
    assert "2019/2019-07-14/IMG_0002_edited.jpeg" in by_uuid["plain"].files
    assert by_uuid["broken"].problem == "the original could not be downloaded from iCloud"
    assert by_uuid["half"].problem == "the video of this Live Photo was not exported"
    assert (tmp_path / "2019/2019-07-14/IMG_0001.mov").is_file()


class OddLibrary(FakeLibrary):
    def __init__(self, written: list[str], error: Exception | None = None) -> None:
        super().__init__([])
        self.written = written
        self.error = error

    def export(
        self, item: photos_import.PhotoItem, folder: Path, stem: str, *, edited: bool
    ) -> list[Path]:
        if self.error is not None:
            raise self.error
        return [folder / name for name in self.written]


@pytest.mark.parametrize(
    ("written", "error", "problem"),
    [
        ([], None, "nothing was exported"),
        (["IMG_0001.mov"], None, "the still of this Live Photo was not exported"),
        (["../x.HEIC"], None, "a file was written outside its folder"),
        ([], PermissionError("Permission denied"), "Permission denied"),
        ([], OSError(), "OSError"),
    ],
)
def test_export_problems(
    tmp_path: Path, written: list[str], error: Exception | None, problem: str
) -> None:
    one = item("x", "IMG_0001.HEIC", live=True)
    [result] = photos_import.export_chunk(OddLibrary(written, error), [one], tmp_path, edited=False)
    assert result.problem is not None and problem in result.problem


def test_album_decision() -> None:
    ok = photos_import.Exported(item("ok"), files=["a/IMG_1.HEIC", "a/IMG_1.mov"])
    half = photos_import.Exported(item("half"), files=["a/IMG_2.HEIC", "a/IMG_2.mov"])
    failed = photos_import.Exported(item("failed"), problem="nothing was exported")
    decision = photos_import.album_decision(
        [ok, half, failed], {"a/IMG_1.HEIC", "a/IMG_1.mov", "a/IMG_2.HEIC"}
    )
    assert [one.item.uuid for one in decision.add] == ["ok"]
    assert [(one.item.uuid, reason) for one, reason in decision.left_out] == [
        ("half", "not verified in the archive: IMG_2.mov"),
        ("failed", "nothing was exported"),
    ]


# RAW+JPEG pairs and bursts (M5/M6 audit, H2)


def test_raw_pair_needs_its_raw_file(tmp_path: Path) -> None:
    pair = item("pair", "IMG_0002.JPG", has_raw=True)
    half = item("half", "IMG_0003.JPG", has_raw=True)
    live_pair = item("livepair", "IMG_0004.HEIC", live=True, has_raw=True)
    library = FakeLibrary([pair, half, live_pair], no_raw={"half", "livepair"})
    by_uuid = {
        one.item.uuid: one
        for one in photos_import.export_chunk(
            library, [pair, half, live_pair], tmp_path, edited=False
        )
    }
    assert by_uuid["pair"].problem is None
    assert "2019/2019-07-14/IMG_0002.CR2" in by_uuid["pair"].files
    assert by_uuid["half"].problem == "the RAW file of this RAW+JPEG pair was not exported"
    # The video of a Live Photo does not count as its RAW file.
    assert by_uuid["livepair"].problem == "the RAW file of this RAW+JPEG pair was not exported"
    decision = photos_import.album_decision(
        by_uuid.values(), set().union(*(set(one.files) for one in by_uuid.values()))
    )
    assert [one.item.uuid for one in decision.add] == ["pair"]


def test_bursts_are_split_out_and_counted() -> None:
    plain = item("plain")
    burst = item("burst", burst=True)
    pair = item("pair", has_raw=True)
    kept, bursts = photos_import.split_bursts([plain, burst, pair])
    assert kept == [plain, pair] and bursts == [burst]
    assert photos_import.summarize(kept).raw == 1


def test_a_burst_never_goes_to_the_album() -> None:
    burst = photos_import.Exported(item("burst", burst=True), files=["a/IMG_5.HEIC"])
    decision = photos_import.album_decision([burst], {"a/IMG_5.HEIC"})
    assert decision.add == []
    assert [(one.item.uuid, reason) for one, reason in decision.left_out] == [
        ("burst", photos_import.BURST_LEFT_OUT)
    ]


# Edits and failed items (M5/M6 audit, L1 and L6)


def test_an_edited_item_needs_its_edited_version_when_asked(tmp_path: Path) -> None:
    one = item("e", "IMG_0001.JPG", edited=True)
    library = FakeLibrary([one], no_edited={"e"})
    [plain] = photos_import.export_chunk(library, [one], tmp_path / "a", edited=False)
    assert plain.problem is None
    assert "2019/2019-07-14/IMG_0001.AAE" in plain.files
    [asked] = photos_import.export_chunk(library, [one], tmp_path / "b", edited=True)
    assert asked.problem == "the edited version was not exported"


def test_the_edits_file_does_not_stand_for_the_raw_file(tmp_path: Path) -> None:
    one = item("r", "IMG_0001.JPG", edited=True, has_raw=True)
    library = FakeLibrary([one], no_raw={"r"})
    [result] = photos_import.export_chunk(library, [one], tmp_path, edited=False)
    assert result.problem == "the RAW file of this RAW+JPEG pair was not exported"


def test_failed_items_go_last_by_how_often() -> None:
    items = [item(uuid) for uuid in ("a", "b", "c", "d")]
    ordered = photos_import.failed_last(items, {"a": 2, "b": 1, "gone": 9})
    assert [one.uuid for one in ordered] == ["c", "d", "b", "a"]


def test_failures_are_counted_and_forgotten(tmp_path: Path) -> None:
    assert photos_import.read_failures(tmp_path) == {}
    photos_import.save_failures(tmp_path, [], ["a"])
    assert list(tmp_path.iterdir()) == []  # nothing to remember, nothing written
    photos_import.save_failures(tmp_path, ["a", "b"], [])
    photos_import.save_failures(tmp_path, ["a"], ["b"])
    assert photos_import.read_failures(tmp_path) == {"a": 2}


@pytest.mark.parametrize("text", ["not json", "[1]", '{"a": "x", "b": 0}'])
def test_a_damaged_failures_file_is_ignored(tmp_path: Path, text: str) -> None:
    (tmp_path / photos_import.FAILED_FILE).write_text(text, encoding="utf-8")
    assert photos_import.read_failures(tmp_path) == {}


def test_a_declined_chunk_blames_only_failed_exports() -> None:
    kept = photos_import.Exported(item("kept"), files=["a/IMG_1.JPG"])
    failed = photos_import.Exported(item("failed"), problem="nothing was exported")
    both = photos_import.album_decision([kept, failed], set())
    assert photos_import.failed_items([kept, failed], both) == ["failed"]
    alone = photos_import.album_decision([kept], set())
    assert photos_import.failed_items([kept], alone) == ["kept"]


def test_the_photos_import_is_known_by_its_folder_or_its_collection() -> None:
    bucket = "icedepot-123456789012-eu-west-3"
    staging = "/Users/me/Library/Application Support/icedepot/photos-staging"
    sources = {
        "p1": f"{staging}/chunk-20261225-101500",
        "p2": "D:\\staging\\chunk-20261225-101500-2",
        "f1": "/photos/chunk-20261225",
        "f2": f"{staging}/chunk-20261225-101500/inside",
    }
    with catalog.open_catalog() as cat:
        for batch, source in sources.items():
            cat.start_batch(batch, source, "Trips", bucket)

        def add(name: str, batch: str | None = None, collection: str = "Trips") -> int:
            return cat.add_object(
                bucket=bucket,
                key=f"data/{collection}/{name}",
                collection=collection,
                rel_path=name,
                size=1,
                sha256=name.ljust(64, "0"),
                mtime_ns=0,
                status=catalog.STATUS_VERIFIED,
                batch_id=batch,
            ).id

        yes = {add("a1", "p1"), add("a2", "p2"), add("a3", None, "apple-photos")}
        add("b1", "f1"), add("b2", "f2"), add("b3")
        # Archived from a folder first, then found again by the import.
        for name, batch, collection in (("a4", "p1", "Trips"), ("a5", None, "apple-photos")):
            yes.add(again := add(name, "f1"))
            cat.add_alias(again, collection, "IMG.JPG", batch)
        cat.add_alias(add("b4", "f1"), "Trips", "again.jpg", "f2")
        assert photos_import.imported(cat, bucket, cat.all_objects()) == yes
        assert photos_import.imported(cat, bucket, cat.all_objects()[:1]) == {min(yes)}
        deletion = archive_delete.plan(cat, bucket, ["data/Trips/a1", "data/Trips/b1"])
        assert deletion.photos_text() == (
            "1 file came from Apple Photos. If this photo is still in Photos, take it out of the "
            'album "IceDepot: archived" there. A photo in that album looks archived and safe to '
            "delete, and the import leaves it out."
        )
        assert deletion.photos_text({"data/Trips/b1"}) == ""
        both = archive_delete.plan(cat, bucket, ["data/Trips/a1", "data/apple-photos/a3"])
        assert both.photos_text().startswith("2 files came from Apple Photos. If these photos are")
