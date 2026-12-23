# SPDX-License-Identifier: Apache-2.0
"""Folder view and timeline over the catalog (specs/archive-browsing). In-memory catalog only."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from icedepot.core import browse, catalog, media
from tests.browse_fixtures import BUCKET, COLLECTION, OTHER_BUCKET, add, sample


@pytest.fixture
def cat() -> Iterator[catalog.Catalog]:
    with catalog.open_in_memory() as opened:
        yield opened


def test_collections_count_files_and_size(cat: catalog.Catalog) -> None:
    sample(cat)
    add(cat, "a.jpg", collection="Alpha", size=7)
    found = browse.collections(cat, BUCKET)
    assert [(c.name, c.files, c.size) for c in found] == [
        ("Alpha", 1, 7),
        (COLLECTION, 4, 8010),
    ]


def test_collection_names(cat: catalog.Catalog) -> None:
    assert browse.collection_names(cat, None) == []
    sample(cat)
    digest = add(cat, "a.jpg", collection="alpha")
    add(cat, "b.jpg", collection="Beta")
    add(cat, "c.jpg", collection="Under way", status=catalog.STATUS_UPLOADING)
    add(cat, "d.jpg", collection="Elsewhere", bucket=OTHER_BUCKET)
    # Folders whose files are all copies of archived ones: only other paths are recorded.
    found = cat.verified_by_sha256(digest, BUCKET)
    assert found is not None
    cat.add_alias(found.id, "Copies", "a.jpg")
    cat.add_alias(found.id, "Beta", "a.jpg")
    assert browse.collection_names(cat, BUCKET) == ["alpha", "Beta", "Copies", COLLECTION]
    assert browse.collection_names(cat, OTHER_BUCKET) == ["Elsewhere"]


def test_nested_folders(cat: catalog.Catalog) -> None:
    sample(cat)
    top = browse.folder(cat, BUCKET, COLLECTION)
    assert [(f.name, f.path, f.files, f.size) for f in top.folders] == [
        ("Koh Samui", "Koh Samui", 2, 3000)
    ]
    assert [item.name for item in top.files.items] == ["clip.mp4", "notes.txt"]
    assert top.parents == [(COLLECTION, "")]

    inside = browse.folder(cat, BUCKET, COLLECTION, "Koh Samui/")
    assert inside.path == "Koh Samui"
    assert [(f.name, f.path, f.files) for f in inside.folders] == [("beach", "Koh Samui/beach", 1)]
    assert [item.path for item in inside.files.items] == ["Koh Samui/IMG_1.jpg"]
    assert inside.parents == [(COLLECTION, ""), ("Koh Samui", "Koh Samui")]


def test_size_of_a_folder_counts_every_page(cat: catalog.Catalog) -> None:
    sample(cat)
    assert browse.folder(cat, BUCKET, COLLECTION).size == 8010
    assert browse.folder(cat, BUCKET, COLLECTION, limit=1).size == 8010
    assert browse.folder(cat, BUCKET, COLLECTION, "Koh Samui").size == 3000


def test_tree_opens_the_way_to_a_folder(cat: catalog.Catalog) -> None:
    sample(cat)
    add(cat, "Alps/a.jpg")
    add(cat, "x/y.jpg", collection="other")
    add(cat, "flat.jpg", collection="Flat")
    flat, other, photos = browse.tree(cat, BUCKET, COLLECTION, "Koh Samui")
    assert (flat.name, flat.files, flat.has_folders, flat.folders) == ("Flat", 1, False, ())
    assert (other.name, other.files, other.has_folders, other.folders) == ("other", 1, True, ())
    assert (photos.path, photos.files, photos.current) == ("", 5, False)
    alps, samui = photos.folders
    assert (alps.name, alps.has_folders, alps.current) == ("Alps", False, False)
    assert (samui.path, samui.files, samui.current) == ("Koh Samui", 2, True)
    assert [(one.name, one.path, one.current) for one in samui.folders] == [
        ("beach", "Koh Samui/beach", False)
    ]


def test_tree_is_closed_without_a_folder(cat: catalog.Catalog) -> None:
    sample(cat)
    (photos,) = browse.tree(cat, BUCKET)
    assert (photos.has_folders, photos.folders, photos.current) == (True, (), False)
    (photos,) = browse.tree(cat, BUCKET, COLLECTION)
    assert photos.current
    assert [one.current for one in photos.folders] == [False]
    assert browse.tree(cat, None) == ()


def test_tree_does_not_open_a_folder_with_a_longer_name(cat: catalog.Catalog) -> None:
    add(cat, "2019/jan/a.jpg")
    add(cat, "2019 old/feb/b.jpg")
    (photos,) = browse.tree(cat, BUCKET, COLLECTION, "2019 old/feb")
    assert [(one.name, bool(one.folders)) for one in photos.folders] == [
        ("2019", False),
        ("2019 old", True),
    ]


def test_branches(cat: catalog.Catalog) -> None:
    sample(cat)
    add(cat, "a_b/deep/x.jpg")
    add(cat, "axb/z.jpg")
    add(cat, "gone/w.jpg", status=catalog.STATUS_MISSING)
    found = browse.branches(cat, BUCKET, COLLECTION)
    assert [(one.name, one.files, one.has_folders) for one in found] == [
        ("a_b", 1, True),
        ("axb", 1, False),
        ("Koh Samui", 2, True),
    ]
    assert [one.path for one in browse.branches(cat, BUCKET, COLLECTION, "a_b/")] == ["a_b/deep"]
    assert browse.branches(cat, BUCKET, COLLECTION, "axb") == []
    assert browse.branches(cat, BUCKET, "nothing") == []


def test_unknown_folder(cat: catalog.Catalog) -> None:
    sample(cat)
    with pytest.raises(browse.NotFound, match="photos-2019/nowhere"):
        browse.folder(cat, BUCKET, COLLECTION, "nowhere")
    with pytest.raises(browse.NotFound):
        browse.folder(cat, BUCKET, "no such collection")


def test_prefix_is_not_a_pattern(cat: catalog.Catalog) -> None:
    sample(cat)
    add(cat, "a_b/x.jpg")
    add(cat, "a%b/y.jpg")
    add(cat, "axb/z.jpg")
    view = browse.folder(cat, BUCKET, COLLECTION, "a_b")
    assert [item.path for item in view.files.items] == ["a_b/x.jpg"]


def test_only_verified_objects_of_the_bucket(cat: catalog.Catalog) -> None:
    sample(cat)
    add(cat, "uploading.jpg", status=catalog.STATUS_UPLOADING)
    add(cat, "missing.jpg", status=catalog.STATUS_MISSING)
    add(cat, "elsewhere.jpg", bucket=OTHER_BUCKET)
    names = [item.name for item in browse.folder(cat, BUCKET, COLLECTION).files.items]
    assert names == ["clip.mp4", "notes.txt"]
    assert browse.collections(cat, None) == []
    assert browse.timeline(cat, None) == []


def test_items_carry_their_variants(cat: catalog.Catalog) -> None:
    shas = sample(cat)
    items = {item.name: item for item in browse.folder(cat, BUCKET, COLLECTION).files.items}
    video = items["clip.mp4"]
    assert video.sha256 == shas["clip.mp4"]
    assert video.kind == media.VIDEO
    assert video.thumb == media.GRID
    assert video.still == media.POSTER
    assert video.clip == media.CLIP_10S
    text = items["notes.txt"]
    assert text.kind == media.OTHER
    assert (text.thumb, text.still, text.clip) == (None, None, None)
    assert text.day == "2019-07-25"
    photo = browse.folder(cat, BUCKET, COLLECTION, "Koh Samui").files.items[0]
    assert photo.still == media.P1600
    beach = browse.folder(cat, BUCKET, COLLECTION, "Koh Samui/beach").files.items[0]
    assert beach.still == media.GRID


@pytest.mark.parametrize(
    ("variants", "still", "clip"),
    [
        ((media.GRID, media.P512), media.P512, None),
        ((media.GRID, media.P1024), media.P1024, None),
        ((media.GRID, media.P512, media.P1600), media.P1600, None),
        ((media.GRID, media.P512, media.P1024), media.P1024, None),
        ((media.GRID, media.POSTER, media.CLIP_5S), media.POSTER, media.CLIP_5S),
        ((media.GRID, media.POSTER, media.CLIP_5S, media.CLIP_10S), media.POSTER, media.CLIP_10S),
    ],
)
def test_largest_still_and_longest_clip_of_any_mix(
    cat: catalog.Catalog, variants: tuple[str, ...], still: str, clip: str | None
) -> None:
    cat.start_batch("b1", "Pictures/x", "mix", bucket=BUCKET)
    name = "a.mp4" if media.POSTER in variants else "a.jpg"
    add(cat, name, collection="mix", variants=variants)
    item = browse.folder(cat, BUCKET, "mix").files.items[0]
    assert (item.still, item.clip) == (still, clip)


def test_pages_of_files(cat: catalog.Catalog) -> None:
    cat.start_batch("b1", "Pictures/x", "many", bucket=BUCKET)
    for number in range(250):
        add(cat, f"IMG_{number:04d}.jpg", collection="many")
    first = browse.folder(cat, BUCKET, "many")
    assert (len(first.files.items), first.files.total) == (200, 250)
    assert first.files.has_next and not first.files.has_previous
    second = browse.folder(cat, BUCKET, "many", offset=200)
    assert len(second.files.items) == 50
    assert second.files.items[0].name == "IMG_0200.jpg"
    assert second.files.has_previous and not second.files.has_next


def test_page_values_checked(cat: catalog.Catalog) -> None:
    with pytest.raises(browse.BrowseError, match="negative"):
        browse.folder(cat, BUCKET, COLLECTION, offset=-1)
    with pytest.raises(browse.BrowseError, match="between"):
        browse.month(cat, BUCKET, 2019, 7, limit=0)


def test_timeline_months_newest_first(cat: catalog.Catalog) -> None:
    sample(cat)
    months = browse.timeline(cat, BUCKET)
    assert [(m.key, m.files) for m in months] == [("2021-03", 1), ("2019-07", 3)]


def test_month_files_oldest_first(cat: catalog.Catalog) -> None:
    sample(cat)
    page = browse.month(cat, BUCKET, 2019, 7)
    assert [item.name for item in page.items] == ["IMG_1.jpg", "IMG_2.jpg", "notes.txt"]
    assert page.total == 3
    assert browse.month(cat, BUCKET, 2018, 1).items == []


@pytest.mark.parametrize("text", ["2019-13", "2019-7", "July 2019", "", "2019-00"])
def test_wrong_month(text: str) -> None:
    with pytest.raises(browse.BrowseError, match="YYYY-MM"):
        browse.parse_month(text)


def test_month_parsed() -> None:
    assert browse.parse_month(" 2019-07 ") == (2019, 7)


def test_clean_path() -> None:
    assert browse.clean_path("/a//b/./c/") == "a/b/c"
    assert browse.clean_path("AC\\DC/live") == "AC\\DC/live"  # a name on a Mac or Linux
    assert browse.clean_path("") == ""


def test_pdf_shows_its_first_page_and_others_their_icon(cat: catalog.Catalog) -> None:
    cat.start_batch("b1", "Papers", "papers", bucket=BUCKET)
    add(cat, "letter.pdf", collection="papers", kind=media.OTHER, variants=(media.GRID, media.P512))
    add(cat, "budget.xlsx", collection="papers")
    add(cat, "thing.xyz", collection="papers")
    items = {item.name: item for item in browse.folder(cat, BUCKET, "papers").files.items}
    letter = items["letter.pdf"]
    assert (letter.thumb, letter.still, letter.clip) == (media.GRID, media.P512, None)
    assert items["budget.xlsx"].still is None
    assert items["budget.xlsx"].icon == "spreadsheet"
    assert items["thing.xyz"].icon == "unknown"


def test_covers_are_the_newest_picture(cat: catalog.Catalog) -> None:
    shas = sample(cat)
    add(cat, "plain/readme.txt")
    assert [c.cover for c in browse.collections(cat, BUCKET)] == [shas["clip.mp4"]]
    top = browse.folder(cat, BUCKET, COLLECTION)
    assert {f.name: f.cover for f in top.folders} == {
        "Koh Samui": shas["Koh Samui/beach/IMG_2.jpg"],
        "plain": None,
    }
    assert top.total == 5
