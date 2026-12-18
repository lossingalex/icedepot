# SPDX-License-Identifier: Apache-2.0
"""Removing verified staging copies (specs/apple-photos-import). Temporary folders only."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from icedepot.core import photos_import
from icedepot.core.photos_import import AlbumDecision, Exported, PhotosError
from tests.photos_fakes import item


def write(folder: Path, *names: str) -> list[str]:
    for name in names:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
    return list(names)


def test_removes_only_the_verified_copies_and_empty_folders(tmp_path: Path) -> None:
    chunk = tmp_path / "chunk-20261218-100000"
    live = write(
        chunk,
        "2019/2019-07-14/IMG_0001.HEIC",
        "2019/2019-07-14/IMG_0001.HEIC.xmp",
        "2019/2019-07-14/IMG_0001.mov",
    )
    plain = write(chunk, "2020/2020-01-02/IMG_0003.JPG")
    decision = AlbumDecision(
        add=[Exported(item("live", live=True), live)],
        left_out=[(Exported(item("plain"), plain), "not verified")],
    )
    cleanup = photos_import.remove_staged_copies(chunk, decision)
    assert cleanup.removed == live
    assert cleanup.kept == [(plain[0], "not verified in the archive")]
    assert not cleanup.folder_removed
    assert not (chunk / "2019").exists()
    assert (chunk / plain[0]).read_bytes() == plain[0].encode()


def test_removes_the_chunk_folder_once_empty(tmp_path: Path) -> None:
    chunk = tmp_path / "chunk"
    files = write(chunk, "2019/2019-07-14/A.JPG", "2019/2019-07-14/A.JPG.xmp")
    decision = AlbumDecision(add=[Exported(item("a"), files)])
    cleanup = photos_import.remove_staged_copies(chunk, decision)
    assert cleanup.folder_removed
    assert not chunk.exists()
    assert tmp_path.exists()


def test_keeps_files_it_did_not_export(tmp_path: Path) -> None:
    chunk = tmp_path / "chunk"
    files = write(chunk, "2019/2019-07-14/A.JPG")
    write(chunk, "2019/2019-07-14/notes.txt")
    cleanup = photos_import.remove_staged_copies(
        chunk, AlbumDecision(add=[Exported(item("a"), files)])
    )
    assert cleanup.removed == files
    assert (chunk / "2019/2019-07-14/notes.txt").is_file()
    assert not cleanup.folder_removed


@pytest.mark.parametrize("rel", ["../outside.JPG", "/etc/hosts", "", "a/../../outside.JPG"])
def test_never_leaves_the_chunk_folder(tmp_path: Path, rel: str) -> None:
    chunk = tmp_path / "chunk"
    chunk.mkdir()
    outside = tmp_path / "outside.JPG"
    outside.write_bytes(b"keep me")
    cleanup = photos_import.remove_staged_copies(
        chunk, AlbumDecision(add=[Exported(item("a"), [rel])])
    )
    assert cleanup.removed == []
    assert cleanup.kept[0][0] == rel
    assert outside.read_bytes() == b"keep me"


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need extra rights on Windows")
def test_never_follows_a_link(tmp_path: Path) -> None:
    chunk = tmp_path / "chunk"
    (chunk / "2019").mkdir(parents=True)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    original = elsewhere / "A.JPG"
    original.write_bytes(b"keep me")
    os.symlink(original, chunk / "2019" / "A.JPG")
    os.symlink(elsewhere, chunk / "linked", target_is_directory=True)
    decision = AlbumDecision(add=[Exported(item("a"), ["2019/A.JPG", "linked/A.JPG"])])
    cleanup = photos_import.remove_staged_copies(chunk, decision)
    assert cleanup.removed == []
    assert [reason for _rel, reason in cleanup.kept] == [
        "a link, not a copy that IceDepot exported",
        "not inside the staging folder",
    ]
    assert original.read_bytes() == b"keep me"
    assert elsewhere.is_dir()


def test_missing_file_is_reported(tmp_path: Path) -> None:
    chunk = tmp_path / "chunk"
    chunk.mkdir()
    cleanup = photos_import.remove_staged_copies(
        chunk, AlbumDecision(add=[Exported(item("a"), ["2019/A.JPG"])])
    )
    assert cleanup.kept == [("2019/A.JPG", "not found")]
    assert cleanup.folder_removed


def test_failed_removal_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    chunk = tmp_path / "chunk"
    files = write(chunk, "A.JPG")

    def refuse(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "unlink", refuse)
    cleanup = photos_import.remove_staged_copies(
        chunk, AlbumDecision(add=[Exported(item("a"), files)])
    )
    assert cleanup.kept == [("A.JPG", "could not be removed: Permission denied")]
    assert (chunk / "A.JPG").is_file()


def test_folder_that_cannot_be_removed_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chunk = tmp_path / "chunk"
    files = write(chunk, "2019/A.JPG")

    def refuse(self: Path) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "rmdir", refuse)
    cleanup = photos_import.remove_staged_copies(
        chunk, AlbumDecision(add=[Exported(item("a"), files)])
    )
    assert cleanup.removed == files
    assert not cleanup.folder_removed
    assert (chunk / "2019").is_dir()


def test_refuses_a_folder_inside_a_photos_library(tmp_path: Path) -> None:
    chunk = tmp_path / "Photos Library.photoslibrary" / "originals"
    files = write(chunk, "A.JPG")
    with pytest.raises(PhotosError, match="inside a Photos library"):
        photos_import.remove_staged_copies(chunk, AlbumDecision(add=[Exported(item("a"), files)]))
    assert (chunk / "A.JPG").is_file()


def test_the_photos_library_interface_cannot_delete() -> None:
    methods = {name for name in vars(photos_import.PhotosLibrary) if not name.startswith("_")}
    assert methods == {"albums", "items", "export", "add_to_album"}
