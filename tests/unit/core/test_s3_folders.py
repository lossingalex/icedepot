# SPDX-License-Identifier: Apache-2.0
"""Where the files of a folder are in S3 (specs/archive-browsing). Temporary catalogs only."""

from __future__ import annotations

import unicodedata
from collections.abc import Iterator

import pytest

from icedepot.core import catalog, moves, place_delete, restore, s3_folders
from tests import browse_fixtures as bf

BUCKET = "icedepot-123456789012-eu-west-3"


@pytest.fixture
def cat() -> Iterator[catalog.Catalog]:
    with catalog.open_catalog() as opened:
        for path in ("Samui/a.jpg", "Samui/beach/b.jpg", "Samui/beach/c.jpg", "notes.txt"):
            bf.add(opened, path, collection="trips", bucket=BUCKET)
        for path in ("1.jpg", "2.jpg", "3.jpg"):
            bf.add(opened, path, collection="phone", bucket=BUCKET)
        yield opened


def move(cat: catalog.Catalog, target: str, *keys: str, folders: tuple[str, ...] = ()) -> None:
    """Show files elsewhere, as a move does, without its record in the bucket."""
    plan = moves.plan(
        cat,
        BUCKET,
        moves.parse(target),
        keys=[f"data/{key}" for key in keys],
        folders=[moves.parse(folder) for folder in folders],
    )
    cat.set_places(
        BUCKET, [(one.key, *one.target) for one in plan.files], {}, None, None, plan.made, plan.gone
    )


def of(cat: catalog.Catalog, folder: str, limit: int | None = None) -> list[tuple[str, int, int]]:
    found = s3_folders.find(cat, BUCKET, moves.parse(folder), limit)
    return [(one.prefix, one.files, one.holds) for one in found.folders]


def same(cat: catalog.Catalog, folder: str) -> str:
    found = s3_folders.find(cat, BUCKET, moves.parse(folder)).same
    return found.prefix if found else ""


def test_a_folder_that_was_never_moved(cat: catalog.Catalog) -> None:
    assert same(cat, "trips") == "data/trips/"
    assert same(cat, "trips/Samui/beach") == "data/trips/Samui/beach/"


def test_a_folder_with_a_name_that_starts_the_same(cat: catalog.Catalog) -> None:
    bf.add(cat, "Samui 2/z.jpg", collection="trips", bucket=BUCKET)
    bf.add(cat, "Samui0/z.jpg", collection="trips", bucket=BUCKET)
    assert of(cat, "trips/Samui") == [("data/trips/Samui/", 3, 3)]


def test_a_moved_folder_is_one_s3_folder(cat: catalog.Catalog) -> None:
    move(cat, "Family", folders=("trips/Samui",))
    assert of(cat, "Family/Samui") == [("data/trips/Samui/", 3, 3)]
    assert of(cat, "Family") == [("data/trips/Samui/", 3, 3)]  # and not data/trips/
    assert of(cat, "Family/Samui/beach") == [("data/trips/Samui/beach/", 2, 2)]
    assert same(cat, "Family/Samui") == same(cat, "Family") == ""


def test_what_was_moved_out_is_counted(cat: catalog.Catalog) -> None:
    move(cat, "Family", "phone/1.jpg", "phone/2.jpg")
    assert of(cat, "phone") == [("data/phone/", 1, 3)]
    assert same(cat, "phone") == ""


def test_files_from_several_folders(cat: catalog.Catalog) -> None:
    move(cat, "trips/Samui", "phone/1.jpg", "phone/2.jpg", "trips/notes.txt")
    assert of(cat, "trips/Samui") == [
        ("data/trips/Samui/", 3, 3),  # the one of the same name first
        ("data/trips/", 4, 4),  # with those of the first one, which is in it
        ("data/phone/", 2, 3),
    ]


def test_a_file_with_a_number(cat: catalog.Catalog) -> None:
    bf.add(cat, "1.jpg", collection="Family", bucket=BUCKET)
    move(cat, "Family", "phone/1.jpg")
    assert of(cat, "Family") == [("data/Family/", 1, 1), ("data/phone/", 1, 3)]


def test_a_moved_folder_that_holds_only_folders(cat: catalog.Catalog) -> None:
    for number in range(4):
        bf.add(cat, f"All/{number}/x.jpg", collection="years", bucket=BUCKET)
    bf.add(cat, "All/4/deep/x.jpg", collection="years", bucket=BUCKET)
    move(cat, "Family", folders=("years/All",))
    assert of(cat, "Family/All") == [("data/years/All/", 5, 5)]
    move(cat, "Other", folders=("Family/All/4",))
    assert of(cat, "Family/All") == [("data/years/All/", 4, 5)]
    assert of(cat, "Other") == [("data/years/All/4/deep/", 1, 1)]


def test_folders_moved_one_by_one_are_listed_one_by_one(cat: catalog.Catalog) -> None:
    """The S3 folder above them holds mostly other files: a link to it would not help."""
    for number in range(6):
        bf.add(cat, f"{number}/x.jpg", collection="years", bucket=BUCKET)
    move(cat, "Family", folders=("years/1", "years/3"))
    assert of(cat, "Family") == [("data/years/1/", 1, 1), ("data/years/3/", 1, 1)]


def test_folders_from_the_top_do_not_lead_to_the_whole_archive(cat: catalog.Catalog) -> None:
    for number in range(9):
        bf.add(cat, f"{number}.txt", collection="other", bucket=BUCKET)
    move(cat, "Family", folders=("phone", "trips/Samui"))
    assert of(cat, "Family") == [("data/phone/", 3, 3), ("data/trips/Samui/", 3, 3)]


def test_a_name_in_another_unicode_form(cat: catalog.Catalog) -> None:
    """A Mac can write é as two characters. The key has it as one."""
    name = unicodedata.normalize("NFD", "Été")
    key = unicodedata.normalize("NFC", f"data/trips/{name}/x.jpg")
    bf.add(cat, f"{name}/x.jpg", collection="trips", bucket=BUCKET, key=key)
    assert same(cat, f"trips/{name}") == unicodedata.normalize("NFC", f"data/trips/{name}/")
    move(cat, "Family", folders=(f"trips/{name}",))
    assert [one[0] for one in of(cat, "Family")] == [
        f"data/trips/{unicodedata.normalize('NFC', name)}/"
    ]


def test_an_empty_folder_and_an_unknown_one(cat: catalog.Catalog) -> None:
    cat.set_places(BUCKET, [], {}, None, None, (("Empty", ""),), ())
    assert of(cat, "Empty") == of(cat, "nowhere") == []
    assert same(cat, "Empty") == ""


def test_only_the_first_ones(cat: catalog.Catalog) -> None:
    move(cat, "Best", "phone/1.jpg", "phone/2.jpg", "trips/notes.txt", "trips/Samui/beach/b.jpg")
    found = s3_folders.find(cat, BUCKET, ("Best", ""), 1)
    assert [one.prefix for one in found.folders] == ["data/phone/"]
    assert found.more == 1 and found.same is None  # beach is in data/trips/


def test_the_address() -> None:
    assert s3_folders.console_url(BUCKET, "data/trips/Koh Samui/") == (
        "https://s3.console.aws.amazon.com/s3/buckets/icedepot-123456789012-eu-west-3"
        "?region=eu-west-3&prefix=data/trips/Koh%20Samui/"
    )
    odd = s3_folders.console_url(BUCKET, "data/100% a+b #1?x=2&y=3/é/")
    assert odd.endswith("&prefix=data/100%25%20a%2Bb%20%231%3Fx%3D2%26y%3D3/%C3%A9/")
    other = s3_folders.console_url("my-bucket", "data/a/")
    assert other == "https://s3.console.aws.amazon.com/s3/buckets/my-bucket?prefix=data/a/"


def test_paths_that_sort_next_to_the_folder(cat: catalog.Catalog) -> None:
    """What is below a folder is found by its bounds: names around them must stay outside."""
    for name in ("a", "a!", "a-", "a.b", "a/\U0010ffff", "a0", "aa", "A", "\U0010ffff"):
        bf.add(cat, f"{name}/x.txt", collection="odd", bucket=BUCKET)
    assert of(cat, "odd/a") == [("data/odd/a/", 2, 2)]
    assert of(cat, "odd") == [("data/odd/", 9, 9)]
    assert len(moves.plan(cat, BUCKET, ("new", ""), folders=[("odd", "a")]).files) == 2
    assert len(moves.plan(cat, BUCKET, ("new", ""), folders=[("odd", "")]).files) == 9
    assert len(restore.folder_ids(cat, BUCKET, "odd", "a")) == 2
    assert len(place_delete.plan(cat, BUCKET, folders=[("odd", "a")]).leaving.items) == 2
    assert (
        len(place_delete.plan(cat, BUCKET, folders=[("odd", ""), ("odd", "a")]).leaving.items) == 9
    )
