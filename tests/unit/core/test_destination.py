# SPDX-License-Identifier: Apache-2.0
"""The folder of the archive that files are saved in: specs/archive-folders. No AWS call."""

import re
import unicodedata
from collections.abc import Iterator
from pathlib import Path

import pytest

from icedepot.core import catalog, destination
from icedepot.core.destination import Choice, PlanError
from tests.browse_fixtures import BUCKET, OTHER_BUCKET, add


@pytest.fixture
def cat(tmp_path: Path) -> Iterator[catalog.Catalog]:
    with catalog.open_catalog(tmp_path / "catalog") as opened:
        yield opened


# Names and paths


@pytest.mark.parametrize(
    ("typed", "path"),
    [
        ("photo", "photo"),
        ("photo/mobile", "photo/mobile"),
        ("photo/mobile/", "photo/mobile"),
        ("/photo//mobile/", "photo/mobile"),
        (" photo / mobile ", "photo/mobile"),
        ("photo\\mobile", "photo/mobile"),
        ("Cafe\u0301/a", "Caf\u00e9/a"),
        ("My photos/2016 (best)", "My photos/2016 (best)"),
        ("", ""),
        (" / ", ""),
        ("a" * 255, "a" * 255),
    ],
)
def test_a_typed_path(typed: str, path: str) -> None:
    assert destination.clean(typed) == path
    assert destination.clean(path) == path


@pytest.mark.parametrize(
    ("typed", "message"),
    [
        (".", "'.' cannot be the name of a folder"),
        ("photo/../mobile", "'..' cannot be the name of a folder"),
        ("photo/a\tb", "control"),
        ("a\nb", "control"),
        ("a\u200bb", "invisible"),  # zero-width space (Cf)
        ("photo/a\u202eb", "invisible"),  # right-to-left override (Cf)
        ("a\u2028b", "invisible"),  # line separator (Zl)
        ("a\u2029b", "invisible"),  # paragraph separator (Zp)
        ("photo/" + "a" * 256, "at most 255 bytes"),
        ("é" * 128, "at most 255 bytes"),
        ("/".join(["a" * 250] * 5), "too long"),
        ("a\udcffb", "cannot be saved"),
    ],
)
def test_a_path_that_cannot_be_used(typed: str, message: str) -> None:
    with pytest.raises(PlanError, match=re.escape(message)):
        destination.clean(typed)
    assert message in destination.preview({}, Choice(typed), "2016").problem


def test_the_name_of_the_folder_is_added(tmp_path: Path) -> None:
    folder = tmp_path / unicodedata.normalize("NFD", "2016-é")
    assert destination.whole("photo/mobile/", folder) == "photo/mobile/2016-\u00e9"
    assert destination.whole("", folder) == "2016-\u00e9"
    assert destination.whole("photo", folder, keep_name=False) == "photo"
    with pytest.raises(PlanError, match="Type a folder, or keep the name"):
        destination.whole(" / ", folder, keep_name=False)
    assert destination.exact(folder) == "2016-\u00e9"
    assert destination.exact(folder, "Trips/2016") == "Trips/2016"
    with pytest.raises(PlanError, match="has no name"):
        destination.exact(folder, "/")


def test_the_name_of_a_linked_folder_is_its_own(tmp_path: Path) -> None:
    target = tmp_path / "real-name"
    target.mkdir()
    link = tmp_path / "Trips 2019"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are not allowed here (Windows without developer mode)")
    assert destination.own_name(link) == "Trips 2019"


@pytest.mark.parametrize("name", ["photos\u2003", "\u3000photos", "a\u200bb", "a\\b"])
def test_a_folder_whose_name_cannot_be_kept(name: str) -> None:
    folder = Path("/x") / name
    if folder.name != name:
        pytest.skip("this system reads the name as another path")
    with pytest.raises(PlanError):
        destination.own_name(folder)
    assert "Untick the box" in destination.preview({}, Choice("photo"), name).problem
    assert destination.whole("photo", folder, keep_name=False) == "photo"


def test_the_top_of_a_disk_has_no_name() -> None:
    root = Path(Path.cwd().anchor)
    with pytest.raises(PlanError, match="Type one for the archive"):
        destination.whole("photo", root)
    assert destination.whole("photo", root, keep_name=False) == "photo"


@pytest.mark.parametrize(
    ("into", "rel_path", "place"),
    [
        ("photo", "a.jpg", ("photo", "a.jpg")),
        ("photo/mobile", "a.jpg", ("photo", "mobile/a.jpg")),
        ("photo/mobile/2016", "beach/a.jpg", ("photo", "mobile/2016/beach/a.jpg")),
    ],
)
def test_the_place_of_a_file(into: str, rel_path: str, place: tuple[str, str]) -> None:
    assert destination.place(into, rel_path) == place


# Where a folder went last


@pytest.mark.parametrize(
    ("into", "choice"),
    [
        ("2016", Choice("", True)),
        ("photo/2016", Choice("photo", True)),
        ("a/b/2016", Choice("a/b", True)),
        ("Trip", Choice("Trip", False)),
        ("photo/old-2016", Choice("photo/old-2016", False)),
    ],
)
def test_the_form_for_a_folder_of_the_archive(into: str, choice: Choice) -> None:
    assert destination.choice_for(into, "2016") == choice
    folder = Path("/x/2016")
    assert destination.whole(choice.typed, folder, keep_name=choice.keep_name) == into


def ran(
    cat: catalog.Catalog, run: str, folder: Path, into: str, day: str, bucket: str = BUCKET
) -> None:
    started = f"{day}T00:00:00Z"
    cat.record_batch(run, source=str(folder), collection=into, started_at=started, bucket=bucket)


def test_where_a_folder_went_last(cat: catalog.Catalog, tmp_path: Path) -> None:
    folder = tmp_path / "2016"
    assert destination.last_place(cat, BUCKET, folder) is None
    for number, into in enumerate(["2016", "photo/2016"]):
        ran(cat, f"b{number}", folder, into, f"2026-01-0{number + 1}")
    ran(cat, "c", folder, "elsewhere", "2026-02-01", OTHER_BUCKET)
    assert destination.last_place(cat, BUCKET, folder) == "photo/2016"
    assert destination.last_place(cat, BUCKET, Path(f"{folder}/")) == "photo/2016"
    assert destination.last_place(cat, BUCKET, tmp_path) is None
    # A catalog can come from the bucket: what makes no folder is not used.
    ran(cat, "d", folder, "a/../b", "2026-03-01")
    assert destination.last_place(cat, BUCKET, folder) is None


# The folders that are there, and those suggested


def test_every_folder_of_the_archive_is_known(cat: catalog.Catalog) -> None:
    add(cat, "a.jpg", collection="photo")
    add(cat, "mobile/2016/b.jpg", collection="photo")
    add(cat, "mobile/2016/c.jpg", collection="photo")
    add(cat, "notes.txt", collection="papers")
    add(cat, "x/d.jpg", collection="elsewhere", bucket=OTHER_BUCKET)
    cat.set_places(
        BUCKET,
        [("data/papers/notes.txt", "work", "2026/notes.txt")],
        made=[("photo", "empty/one"), ("later", "")],
    )
    assert destination.known(cat, BUCKET) == {
        "photo": 3,
        "photo/mobile": 2,
        "photo/mobile/2016": 2,
        "photo/empty": 0,
        "photo/empty/one": 0,
        "later": 0,
        "work": 1,  # where the file is shown, not where it came from
        "work/2026": 1,
    }
    assert destination.known(cat, None) == {}


def test_suggestions_hold_the_text_anywhere() -> None:
    folders = ["2026/photo", "papers", "photo/phone", "photo", "my-photos", "Photos old"]
    assert destination.suggest(folders, "phot") == (
        ["photo", "Photos old", "2026/photo", "my-photos", "photo/phone"],
        0,
    )
    assert destination.suggest(folders, "PHOTO/")[0] == ["photo/phone"]
    assert destination.suggest(folders, "/photo\\ph")[0] == ["photo/phone"]
    assert destination.suggest(folders, "nothing") == ([], 0)
    # With nothing typed: those at the top first.
    assert destination.suggest(folders, " ")[0][:4] == [
        "my-photos",
        "papers",
        "photo",
        "Photos old",
    ]


def test_the_folders_below_one_do_not_hide_the_others() -> None:
    folders = ["photo", "2026/photo", *(f"photo/{year}" for year in range(2000, 2020))]
    found, more = destination.suggest(folders, "phot")
    assert found[:4] == ["photo", "2026/photo", "photo/2000", "photo/2001"] and more == 14
    assert destination.suggest(folders, "photo/201")[0][:2] == ["photo/2010", "photo/2011"]


def test_at_most_eight_are_suggested() -> None:
    found, more = destination.suggest([f"photo {n:02}" for n in range(20)], "photo")
    assert (len(found), more) == (8, 12)
    assert found[0] == "photo 00"


def test_only_folders_that_can_be_typed_are_suggested() -> None:
    odd = ["..", "a\\b", " a", "a /b", "a\u200b", "a\nb", "x" * 256, "a\udcff", "Cafe\u0301"]
    assert destination.suggest([*odd, "a", "Caf\u00e9"], "") == (["a", "Caf\u00e9"], 0)


# What the form shows


THERE = {"photo": 3, "photo/2016": 2, "Été": 1, "Été/a": 1, "empty": 0}


@pytest.mark.parametrize(
    ("typed", "keep", "name", "into", "files"),
    [
        ("photo", True, "2016", "photo/2016", 2),
        ("photo", True, "2017", "photo/2017", None),
        ("photo/", False, "2016", "photo", 3),
        ("", True, "2016", "2016", None),
        ("empty", False, "2016", "empty", 0),
        ("photo", True, None, "photo", 3),
        ("", True, None, "", None),
    ],
)
def test_the_folder_shown(
    typed: str, keep: bool, name: str | None, into: str, files: int | None
) -> None:
    found = destination.preview(THERE, Choice(typed, keep), name)
    assert (found.into, found.files, found.problem, found.instead) == (into, files, "", "")


def test_nothing_typed_and_no_name_kept() -> None:
    for name in (None, "2016"):
        assert "Type a folder" in destination.preview(THERE, Choice("", False), name).problem


@pytest.mark.parametrize(
    ("typed", "name", "into", "instead"),
    [
        ("Photo", "2016", "Photo/2016", "photo/2016"),
        ("PHOTO/new", "x", "PHOTO/new/x", "photo/new/x"),
        ("e\u0301te\u0301/A", "x", "été/A/x", "Été/a/x"),
    ],
)
def test_other_capital_letters_are_said(typed: str, name: str, into: str, instead: str) -> None:
    found = destination.preview(THERE, Choice(typed), name)
    assert (found.into, found.instead, found.why) == (into, instead, destination.CASE)


def test_both_spellings_are_there() -> None:
    both = {"Photo": 1, "photo": 1}
    assert destination.preview(both, Choice("photo", False), "x").instead == ""
    assert destination.preview(both, Choice("Photo", False), "x").instead == ""


def test_a_name_that_would_come_twice() -> None:
    found = destination.preview(THERE, Choice("photo/2016"), "2016")
    assert (found.into, found.instead, found.why) == (
        "photo/2016/2016",
        "photo/2016",
        destination.TWICE,
    )
    # Meant that way before: nothing is said.
    there = {**THERE, "photo/2016/2016": 1}
    assert destination.preview(there, Choice("photo/2016"), "2016").instead == ""
    assert destination.preview(THERE, Choice("photo/2016", False), "2016").instead == ""
