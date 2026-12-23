# SPDX-License-Identifier: Apache-2.0
"""Live Photos kept together (specs/archive-browsing, specs/restore-requests).

In-memory catalog only.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from icedepot.core import browse, catalog, live_photos, media, restore
from tests.browse_fixtures import BUCKET, COLLECTION, OTHER_BUCKET, add


@pytest.fixture
def cat() -> Iterator[catalog.Catalog]:
    with catalog.open_in_memory() as opened:
        yield opened


def ids(cat: catalog.Catalog) -> dict[str, int]:
    return {str(path): int(oid) for oid, path in cat.query("SELECT id, rel_path FROM objects")}


def live_pair(
    cat: catalog.Catalog, folder: str = "2019/2019-07-14", duration: float | None = 2.9
) -> None:
    add(
        cat,
        f"{folder}/IMG_0001.HEIC",
        kind=media.PHOTO,
        captured_at="2019-07-14T10:00:00",
        variants=(media.GRID, media.P512),
    )
    add(
        cat,
        f"{folder}/IMG_0001.mov",
        kind=media.VIDEO,
        captured_at="2019-07-14T10:00:00",
        duration_s=duration,
        variants=(media.GRID, media.POSTER, media.CLIP_5S),
    )


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("a/b/IMG_1.HEIC", "a/b/IMG_1"),
        ("IMG_1.mov", "IMG_1"),
        ("a/IMG_1.x.mov", "a/IMG_1.x"),
        ("a/README", None),
        ("a/.hidden", None),
        ("a/name.", None),
    ],
)
def test_stem(path: str, expected: str | None) -> None:
    assert live_photos.stem(path) == expected


def test_photo_and_short_video_are_partners(cat: catalog.Catalog) -> None:
    live_pair(cat)
    found = ids(cat)
    still, video = found["2019/2019-07-14/IMG_0001.HEIC"], found["2019/2019-07-14/IMG_0001.mov"]
    assert live_photos.partners(cat, [still, video]) == {still: video, video: still}
    assert live_photos.with_partners(cat, [video]) == [video, still]
    assert live_photos.with_partners(cat, [still, video, still]) == [still, video]
    assert live_photos.partners(cat, []) == {}


def test_more_files_than_one_query_takes(
    cat: catalog.Catalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    live_pair(cat)
    live_pair(cat, "2020")
    every = list(ids(cat).values())
    whole = live_photos.partners(cat, every)
    monkeypatch.setattr(live_photos, "QUERY_IDS", 3)
    assert len(whole) == 4 and live_photos.partners(cat, every) == whole


@pytest.mark.parametrize("duration", [40.0, None, 5.01])
def test_long_or_unknown_video_stays_alone(cat: catalog.Catalog, duration: float | None) -> None:
    live_pair(cat, duration=duration)
    assert live_photos.partners(cat, list(ids(cat).values())) == {}


def test_exactly_five_seconds_is_a_live_photo(cat: catalog.Catalog) -> None:
    live_pair(cat, duration=5.0)
    assert len(live_photos.partners(cat, list(ids(cat).values()))) == 2


def test_only_same_folder_collection_bucket_and_verified(cat: catalog.Catalog) -> None:
    add(cat, "a/IMG_1.JPG", kind=media.PHOTO)
    add(cat, "b/IMG_1.MOV", kind=media.VIDEO, duration_s=3.0)
    add(cat, "a/IMG_1.MOV", kind=media.VIDEO, duration_s=3.0, collection="other")
    add(cat, "a/IMG_1.MOV", kind=media.VIDEO, duration_s=3.0, bucket=OTHER_BUCKET)
    add(cat, "c/IMG_2.JPG", kind=media.PHOTO)
    add(cat, "c/IMG_2.MOV", kind=media.VIDEO, duration_s=3.0, status=catalog.STATUS_UPLOADING)
    add(cat, "d/IMG_3.JPG", kind=media.PHOTO)
    add(cat, "d/IMG_3x.MOV", kind=media.VIDEO, duration_s=3.0)
    assert live_photos.partners(cat, list(ids(cat).values())) == {}


def test_glob_characters_in_names_are_literal(cat: catalog.Catalog) -> None:
    add(cat, "a/[x]*?.JPG", kind=media.PHOTO)
    add(cat, "a/[x]*?.MOV", kind=media.VIDEO, duration_s=3.0)
    add(cat, "a/x1.MOV", kind=media.VIDEO, duration_s=3.0)
    found = ids(cat)
    assert live_photos.partners(cat, [found["a/[x]*?.JPG"]]) == {
        found["a/[x]*?.JPG"]: found["a/[x]*?.MOV"]
    }


def test_two_videos_take_the_lowest_id(cat: catalog.Catalog) -> None:
    add(cat, "a/IMG_1.JPG", kind=media.PHOTO)
    add(cat, "a/IMG_1.MOV", kind=media.VIDEO, duration_s=3.0)
    add(cat, "a/IMG_1.mp4", kind=media.VIDEO, duration_s=3.0)
    found = ids(cat)
    assert live_photos.partners(cat, [found["a/IMG_1.JPG"]]) == {
        found["a/IMG_1.JPG"]: found["a/IMG_1.MOV"]
    }


def test_photo_without_media_record_still_pairs(cat: catalog.Catalog) -> None:
    add(cat, "a/IMG_1.JPG")
    add(cat, "a/IMG_1.MOV", kind=media.VIDEO, duration_s=3.0)
    found = ids(cat)
    assert live_photos.partners(cat, [found["a/IMG_1.MOV"]]) == {
        found["a/IMG_1.MOV"]: found["a/IMG_1.JPG"]
    }


def test_folder_view_shows_one_live_item(cat: catalog.Catalog) -> None:
    live_pair(cat)
    add(cat, "2019/2019-07-14/IMG_0002.JPG", kind=media.PHOTO)
    add(cat, "2019/2019-07-14/IMG_0002.MOV", kind=media.VIDEO, duration_s=40.0)
    view = browse.folder(cat, BUCKET, COLLECTION, "2019/2019-07-14")
    assert [item.name for item in view.files.items] == [
        "IMG_0001.HEIC",
        "IMG_0002.JPG",
        "IMG_0002.MOV",
    ]
    live = view.files.items[0]
    assert live.motion is not None
    assert live.motion.name == "IMG_0001.mov"
    assert live.motion.clip == media.CLIP_5S
    assert view.files.items[1].motion is None


def test_month_shows_the_still_with_its_motion(cat: catalog.Catalog) -> None:
    live_pair(cat)
    page = browse.month(cat, BUCKET, 2019, 7)
    assert [(item.name, item.motion is not None) for item in page.items] == [
        ("IMG_0001.HEIC", True)
    ]


def test_restore_basket_adds_both_parts(cat: catalog.Catalog) -> None:
    live_pair(cat)
    found = ids(cat)
    with restore.open_in_memory() as store:
        added = store.add(cat, BUCKET, [found["2019/2019-07-14/IMG_0001.HEIC"]])
        assert added.added == 2
        keys = {item.key for item in store.open_basket(BUCKET).items}
    assert keys == {
        f"data/{COLLECTION}/2019/2019-07-14/IMG_0001.HEIC",
        f"data/{COLLECTION}/2019/2019-07-14/IMG_0001.mov",
    }


def test_names_that_only_start_alike_and_files_without_extension(cat: catalog.Catalog) -> None:
    add(cat, "a/IMG_1.JPG", kind=media.PHOTO)
    add(cat, "a/IMG_1.x.MOV", kind=media.VIDEO, duration_s=3.0)
    add(cat, "a/README", kind=media.OTHER)
    assert live_photos.partners(cat, list(ids(cat).values())) == {}


def test_videos_of_a_photo_only_and_never_a_shared_one(cat: catalog.Catalog) -> None:
    live_pair(cat)
    found = ids(cat)
    still, video = found["2019/2019-07-14/IMG_0001.HEIC"], found["2019/2019-07-14/IMG_0001.mov"]
    assert live_photos.videos_of(cat, [still]) == {still: video}
    assert live_photos.videos_of(cat, [video]) == {}
    add(cat, "2019/2019-07-14/IMG_0001.DNG", kind=media.PHOTO)
    raw = ids(cat)["2019/2019-07-14/IMG_0001.DNG"]
    assert live_photos.videos_of(cat, [still]) == {}  # the video is also the RAW file's
    assert set(live_photos.videos_of(cat, [still, raw]).values()) == {video}


def store_as(cat: catalog.Catalog, rel_path: str, key: str) -> None:
    cat._db.execute("UPDATE objects SET key = ? WHERE rel_path = ?", (key, rel_path))


@pytest.mark.parametrize(
    ("key", "shown", "deleted"),
    [
        ("data/photos-2019/a/IMG_1.MOV", True, True),
        # The archive numbers a file when its name is taken: shown, but never deleted unasked.
        ("data/photos-2019/a/IMG_1 (2).MOV", True, False),
        ("data/photos-2019/a/IMG_1 (x).MOV", False, False),
        ("data/photos-2019/a/IMG_2.MOV", False, False),
        ("data/photos-2019/b/IMG_1.MOV", False, False),
        ("data/family/wedding.mov", False, False),
        ("data/photos-2019/a/IMG_1", False, False),
    ],
)
def test_the_two_parts_are_stored_together(
    cat: catalog.Catalog, key: str, shown: bool, deleted: bool
) -> None:
    add(cat, "a/IMG_1.HEIC", kind=media.PHOTO)
    add(cat, "a/IMG_1.MOV", kind=media.VIDEO, duration_s=3.0)
    store_as(cat, "a/IMG_1.MOV", key)
    found = ids(cat)
    still, video = found["a/IMG_1.HEIC"], found["a/IMG_1.MOV"]
    assert live_photos.partners(cat, [still, video]) == (
        {still: video, video: still} if shown else {}
    )
    assert live_photos.videos_of(cat, [still]) == ({still: video} if deleted else {})
    names = {item.name for item in browse.folder(cat, BUCKET, COLLECTION, "a").files.items}
    assert names == ({"IMG_1.HEIC"} if shown else {"IMG_1.HEIC", "IMG_1.MOV"})
