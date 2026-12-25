# SPDX-License-Identifier: Apache-2.0
"""The files to leave out of the archive: specs/leave-out-rules. No files, no AWS call."""

from __future__ import annotations

import unicodedata

import pytest

from icedepot.core import file_icons, rules
from icedepot.core.rules import NO_RULES, RuleError, Rules, checked


def test_no_rules_leave_nothing_out() -> None:
    assert not NO_RULES
    assert NO_RULES.why("anything.bak", 0) == ""
    assert NO_RULES.lines() == []


@pytest.mark.parametrize(
    ("pattern", "name", "matches"),
    [
        ("*.bak", "Notes.BAK", True),
        ("*.bak", "notes.bak.txt", False),
        ("draft*", "Draft 2.txt", True),
        ("img_?.jpg", "IMG_1.jpg", True),
        ("img_?.jpg", "IMG_12.jpg", False),
        ("a.b", "aXb", False),
        ("photo [1].jpg", "Photo [1].jpg", True),
        ("photo [1].jpg", "photo 1.jpg", False),
        ("[draft]*", "[draft] a.txt", True),
        ("[draft]*", "taxes.pdf", False),
        (unicodedata.normalize("NFD", "été*"), unicodedata.normalize("NFC", "Été 1.jpg"), True),
    ],
)
def test_by_name(pattern: str, name: str, matches: bool) -> None:
    found = checked([pattern])
    assert found
    assert bool(found.why(name, 1)) is matches


def test_the_reason_names_the_rule() -> None:
    found = checked(["*.old", "*.bak"], ["video"], "10 KB", "4 GB")
    assert found.why("a.bak", 20_000) == "its name matches *.bak"
    assert found.why("a.mov", 20_000) == "a video"
    assert found.why("a.jpg", 9_999) == "smaller than 10 KB"
    assert found.why("a.jpg", 10_000) == ""
    assert found.why("a.jpg", 4_000_000_000) == ""
    assert found.why("a.jpg", 4_000_000_001) == "larger than 4 GB"


def test_types_are_those_of_the_icons() -> None:
    assert set(rules.TYPES) == set(file_icons.ICONS)
    found = Rules(types=("photo",))
    assert found.why("a.CR2", 1) == "a photo" and found.why("a.heic", 1) == "a photo"
    assert found.why("a.mov", 1) == ""
    assert Rules(types=("unknown",)).why("no ending", 1) == "a type IceDepot does not know"


def test_checked_tidies_what_was_written() -> None:
    found = checked([" *.bak ", "", "*.BAK", "b"], ["video", "photo", "video"], " 1kb", "")
    assert found == Rules(("*.bak", "b"), ("photo", "video"), 1000, None)


@pytest.mark.parametrize("name", ["*", "*.*", "?", "a/b", "a\\b", 'a"b', "a\x07b", "x" * 256])
def test_names_that_cannot_be_used(name: str) -> None:
    with pytest.raises(RuleError):
        checked([name])


@pytest.mark.parametrize(
    ("types", "smaller", "larger"),
    [
        (["film"], "", ""),
        (list(rules.TYPES), "", ""),
        ([], "big", ""),
        ([], "0", ""),
        ([], "", "0"),
        ([], "2 GB", "1 GB"),
    ],
)
def test_rules_that_make_no_sense(types: list[str], smaller: str, larger: str) -> None:
    with pytest.raises(RuleError):
        checked([], types, smaller, larger)


def test_too_many_names() -> None:
    names = [f"{number}.bak" for number in range(rules.MAX_NAMES + 1)]
    assert len(checked(names[1:]).names) == rules.MAX_NAMES
    with pytest.raises(RuleError):
        checked(names)


def test_changes() -> None:
    first = NO_RULES.changed(add=["*.bak", "*.old"], add_types=["video"], larger_than="4GB")
    assert first == Rules(("*.bak", "*.old"), ("video",), None, 4 * 10**9)
    assert first.changed(remove=["*.BAK"], remove_types=["video"], larger_than="none") == Rules(
        ("*.old",)
    )
    assert first.changed(smaller_than="1KB") == Rules(first.names, first.types, 1000, 4 * 10**9)
    for wrong in ({"remove": ["*.txt"]}, {"remove_types": ["photo"]}):
        with pytest.raises(RuleError, match="is not one of"):
            first.changed(**wrong)


def test_more_names_for_one_run() -> None:
    assert Rules(("*.bak",)).adding(["*.old", "*.bak"]).names == ("*.bak", "*.old")


@pytest.mark.parametrize(
    "name", ["*.bak, *.old", "*.bak,*.old", "*.bak; *.old", "draft*, old*", "*.bak *.old"]
)
def test_several_names_in_one(name: str) -> None:
    with pytest.raises(RuleError, match="several names"):
        checked([name])


@pytest.mark.parametrize("name", ["scan *.pdf", "a, b.txt", "* copy.*", "* final *.doc"])
def test_spaces_and_commas_of_one_name(name: str) -> None:
    assert checked([name]).names == (name,)
