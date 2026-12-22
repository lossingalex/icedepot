# SPDX-License-Identifier: Apache-2.0
"""Finding what was dropped on the page: specs/archive-page."""

from __future__ import annotations

import json
import sys
import unicodedata
from pathlib import Path

import pytest

from icedepot.core import dropped, scanner
from icedepot.core.dropped import DropError, Item


def write(path: Path, content: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    write(tmp_path / "2019" / "a.jpg")
    write(tmp_path / "2019" / "trip" / "b.jpg")
    return tmp_path / "2019"


def test_a_dropped_folder_is_found(folder: Path) -> None:
    items = [Item("2019", ("a.jpg", "trip"))]
    assert dropped.match(items, [str(folder)]) == [folder]


def test_names_match_whatever_their_unicode_form(tmp_path: Path) -> None:
    folder = tmp_path / unicodedata.normalize("NFD", "été")
    write(folder / unicodedata.normalize("NFD", "à.jpg"))
    assert dropped.match([Item("été", ("à.jpg",))], [str(folder)]) == [folder]


def test_several_files(tmp_path: Path) -> None:
    paths = [write(tmp_path / name) for name in ("a.jpg", "b.jpg")]
    items = [Item("b.jpg"), Item("a.jpg")]
    assert dropped.match(items, [str(path) for path in paths]) == paths[::-1]


@pytest.mark.parametrize(
    "items",
    [
        [Item("2020", ("a.jpg",))],  # another name
        [Item("2019", ("a.jpg", "c.jpg"))],  # the same name, another folder
        [Item("2019", ())],  # empty in the browser, not on the disk
        [Item("2019")],  # a file in the browser
        [Item("2019", ("a.jpg",)), Item("b.jpg")],  # more than the system has
        [],
    ],
)
def test_anything_but_a_full_match_is_refused(folder: Path, items: list[Item]) -> None:
    with pytest.raises(DropError, match="for certain"):
        dropped.match(items, [str(folder)])


def test_without_paths_or_with_unclear_ones_nothing_is_chosen(folder: Path) -> None:
    item = Item("2019", ("a.jpg",))
    with pytest.raises(DropError):
        dropped.match([item], [])
    with pytest.raises(DropError):
        dropped.match([item], ["2019"])  # not a full path
    with pytest.raises(DropError):  # two things with one name
        dropped.match([item, item], [str(folder), str(folder.parent / "x" / "2019")])
    with pytest.raises(DropError):
        dropped.match([Item("2018", ())], [str(folder.parent / "2018")])  # gone


def test_an_empty_folder(tmp_path: Path) -> None:
    folder = tmp_path / "empty"
    write(folder / ".DS_Store")
    assert dropped.match([Item("empty", ())], [str(folder)]) == [folder]


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need extra rights on Windows")
def test_a_link_to_a_folder_keeps_its_own_path(folder: Path) -> None:
    link = folder.parent / "shortcut"
    link.symlink_to(folder)
    assert dropped.match([Item("shortcut", ("a.jpg",))], [str(link)]) == [link]


@pytest.mark.parametrize("item", [Item("2019 alias"), Item("2019 alias", ("a.jpg",))])
def test_a_finder_alias_is_explained(tmp_path: Path, item: Item) -> None:
    alias = write(tmp_path / "2019 alias", dropped.ALIAS_START + b"\x00" * 40)
    with pytest.raises(DropError, match="Finder alias"):
        dropped.match([item], [str(alias)])


def test_a_cloud_only_file_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write(tmp_path / "film.mov")
    monkeypatch.setattr(scanner, "is_cloud_only", lambda _: True)
    monkeypatch.setattr(Path, "open", lambda *_: pytest.fail("a file was read"))
    assert dropped.match([Item("film.mov")], [str(path)]) == [path]


def test_a_folder_that_cannot_be_listed(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(_: Path) -> None:
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(dropped.os, "scandir", denied)
    with pytest.raises(DropError, match="cannot be opened: Operation not permitted"):
        dropped.match([Item("2019", ("a.jpg",))], [str(folder)])


def test_from_page() -> None:
    text = json.dumps([{"name": "2019", "inside": ["a.jpg"]}, {"name": "b.jpg"}])
    assert dropped.from_page(text) == [Item("2019", ("a.jpg",)), Item("b.jpg")]


@pytest.mark.parametrize(
    "text",
    [
        *("", "{", "[]", "{}", "3", "[3]", '[{"name": ""}]', '[{"name": 1}]', "[" * 100_000),
        *('[{"name": "a", "inside": "b"}]', '[{"name": "a", "inside": [1]}]'),
    ],
)
def test_from_page_refuses_anything_else(text: str) -> None:
    with pytest.raises(DropError):
        dropped.from_page(text)
