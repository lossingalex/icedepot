# SPDX-License-Identifier: Apache-2.0
"""The archive plan: specs/archive-plan. Temporary folders only, no AWS call."""

import hashlib
import re
import unicodedata
from collections.abc import Iterator
from pathlib import Path

import pytest

from icedepot.core import catalog, plan, scanner
from icedepot.core.catalog import STATUS_UPLOADING, STATUS_VERIFIED
from icedepot.core.plan import Action, PlanError
from tests.s3_checksums import BUCKET

COLLECTION = "photos"


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def hashed(*files: tuple[str, bytes]) -> scanner.HashResult:
    """A hash result for (relative path, content) pairs, in the given order."""
    result = scanner.HashResult()
    for rel_path, content in files:
        item = scanner.ScannedFile(rel_path, Path("/nowhere") / rel_path, len(content), 1)
        result.hashed.append(scanner.HashedFile(item, sha(content), len(content), 1))
    return result


@pytest.fixture
def cat(tmp_path: Path) -> Iterator[catalog.Catalog]:
    with catalog.open_catalog(tmp_path / "catalog") as opened:
        yield opened


def archive(
    cat: catalog.Catalog,
    key: str,
    content: bytes,
    status: str = STATUS_VERIFIED,
    rel_path: str | None = None,
) -> catalog.ArchivedObject:
    collection, _, natural = key.removeprefix("data/").partition("/")
    return cat.add_object(
        key=key,
        collection=collection,
        rel_path=rel_path or natural,
        size=len(content),
        sha256=sha(content),
        mtime_ns=1,
        status=status,
        bucket=BUCKET,
    )


def only(result: plan.ArchivePlan, rel_path: str) -> plan.PlanEntry:
    [entry] = [e for e in result.entries if e.rel_path == rel_path]
    return entry


# Keys and collections


def test_key_keeps_the_original_path(cat: catalog.Catalog) -> None:
    result = plan.build_plan(
        hashed(("Koh Samui/IMG_4821.HEIC", b"x")), "photos-2019", cat, bucket=BUCKET
    )
    entry = only(result, "Koh Samui/IMG_4821.HEIC")
    assert entry.action is Action.UPLOAD
    assert entry.key == "data/photos-2019/Koh Samui/IMG_4821.HEIC"
    assert not entry.renamed


def test_key_is_nfc_and_keeps_windows_characters() -> None:
    nfd = unicodedata.normalize("NFD", "Café")
    key = plan.key_for(nfd, 'what?: "a" <b>|c*.jpg')
    assert key == 'data/Café/what?: "a" <b>|c*.jpg'
    assert unicodedata.is_normalized("NFC", key)


def test_default_collection_is_the_folder_name(tmp_path: Path) -> None:
    folder = tmp_path / unicodedata.normalize("NFD", "photos-2019-é")
    folder.mkdir()
    assert plan.collection_name(folder) == unicodedata.normalize("NFC", "photos-2019-é")
    assert plan.collection_name(folder, "Trips") == "Trips"


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("2019/trips", re.escape("'/'")),
        ("a\\b", re.escape(repr("\\"))),
        ("", "empty"),
        (".", "cannot be a collection name"),
        ("..", "cannot be a collection name"),
        ("a\tb", "control"),
        ("a\nb", "control"),
        (" photos", "space"),
        ("photos ", "space"),
    ],
)
def test_invalid_collection_names(tmp_path: Path, name: str, message: str) -> None:
    with pytest.raises(PlanError, match=message):
        plan.collection_name(tmp_path, name)


def test_root_folder_needs_a_collection_name() -> None:
    root = Path(Path.cwd().anchor)
    with pytest.raises(PlanError, match="--collection"):
        plan.collection_name(root)


# Already archived and duplicates


def test_same_folder_archived_twice(cat: catalog.Catalog) -> None:
    archive(cat, "data/photos/a.jpg", b"aaa")
    archive(cat, "data/photos/trip/b.jpg", b"bbb")
    result = plan.build_plan(
        hashed(("a.jpg", b"aaa"), ("trip/b.jpg", b"bbb")), COLLECTION, cat, bucket=BUCKET
    )
    assert result.count(Action.UPLOAD) == 0
    assert result.count(Action.ALREADY_ARCHIVED) == 2


def test_already_archived_through_an_alias(cat: catalog.Catalog) -> None:
    obj = archive(cat, "data/photos/a.jpg", b"aaa")
    cat.add_alias(obj.id, COLLECTION, "copy.jpg")
    entry = only(
        plan.build_plan(hashed(("copy.jpg", b"aaa")), COLLECTION, cat, bucket=BUCKET), "copy.jpg"
    )
    assert entry.action is Action.ALREADY_ARCHIVED
    assert entry.object_id == obj.id


def test_renamed_file_is_already_archived_on_the_next_run(cat: catalog.Catalog) -> None:
    archive(cat, "data/photos/a.jpg", b"old")
    archive(cat, "data/photos/a (2).jpg", b"new", rel_path="a.jpg")
    entry = only(
        plan.build_plan(hashed(("a.jpg", b"new")), COLLECTION, cat, bucket=BUCKET), "a.jpg"
    )
    assert entry.action is Action.ALREADY_ARCHIVED
    assert entry.key == "data/photos/a (2).jpg"


def test_copy_of_an_archived_photo(cat: catalog.Catalog) -> None:
    obj = archive(cat, "data/photos/a.jpg", b"aaa")
    entry = only(
        plan.build_plan(hashed(("b.jpg", b"aaa")), COLLECTION, cat, bucket=BUCKET), "b.jpg"
    )
    assert entry.action is Action.DUPLICATE_OF_ARCHIVE
    assert entry.key == "data/photos/a.jpg"
    assert entry.object_id == obj.id


def test_duplicate_of_another_collection(cat: catalog.Catalog) -> None:
    archive(cat, "data/old/a.jpg", b"aaa")
    entry = only(
        plan.build_plan(hashed(("a.jpg", b"aaa")), COLLECTION, cat, bucket=BUCKET), "a.jpg"
    )
    assert entry.action is Action.DUPLICATE_OF_ARCHIVE
    assert entry.key == "data/old/a.jpg"


@pytest.mark.parametrize("status", [STATUS_UPLOADING, catalog.STATUS_MISSING])
def test_object_not_verified_is_not_a_duplicate(cat: catalog.Catalog, status: str) -> None:
    archive(cat, "data/photos/a.jpg", b"aaa", status=status)
    entry = only(
        plan.build_plan(hashed(("b.jpg", b"aaa")), COLLECTION, cat, bucket=BUCKET), "b.jpg"
    )
    assert entry.action is Action.UPLOAD
    assert entry.key == "data/photos/b.jpg"


def test_two_copies_in_one_folder(cat: catalog.Catalog) -> None:
    result = plan.build_plan(
        hashed(("a.jpg", b"same"), ("copy/a.jpg", b"same")), COLLECTION, cat, bucket=BUCKET
    )
    assert only(result, "a.jpg").action is Action.UPLOAD
    duplicate = only(result, "copy/a.jpg")
    assert duplicate.action is Action.DUPLICATE_IN_BATCH
    assert duplicate.key == "data/photos/a.jpg"


def test_duplicate_in_batch_points_to_the_renamed_key(cat: catalog.Catalog) -> None:
    archive(cat, "data/photos/a.jpg", b"old")
    result = plan.build_plan(
        hashed(("a.jpg", b"new"), ("b.jpg", b"new")), COLLECTION, cat, bucket=BUCKET
    )
    assert only(result, "a.jpg").key == "data/photos/a (2).jpg"
    assert only(result, "b.jpg").action is Action.DUPLICATE_IN_BATCH
    assert only(result, "b.jpg").key == "data/photos/a (2).jpg"


def test_two_empty_files_are_both_uploaded(cat: catalog.Catalog) -> None:
    result = plan.build_plan(hashed(("a.txt", b""), ("b.txt", b"")), COLLECTION, cat, bucket=BUCKET)
    assert result.count(Action.UPLOAD) == 2


def test_empty_file_is_not_a_duplicate_of_the_archive(cat: catalog.Catalog) -> None:
    archive(cat, "data/photos/empty.txt", b"")
    result = plan.build_plan(
        hashed(("other.txt", b""), ("empty.txt", b"")), COLLECTION, cat, bucket=BUCKET
    )
    assert only(result, "other.txt").action is Action.UPLOAD
    assert only(result, "empty.txt").action is Action.ALREADY_ARCHIVED


# Never overwrite


def test_different_photo_at_an_archived_path(cat: catalog.Catalog) -> None:
    archive(cat, "data/photos/IMG_1.jpg", b"old")
    result = plan.build_plan(hashed(("IMG_1.jpg", b"new")), COLLECTION, cat, bucket=BUCKET)
    entry = only(result, "IMG_1.jpg")
    assert entry.action is Action.UPLOAD
    assert entry.key == "data/photos/IMG_1 (2).jpg"
    assert entry.renamed
    assert result.renamed == [entry]


def test_next_number_already_taken(cat: catalog.Catalog) -> None:
    archive(cat, "data/photos/IMG_1.jpg", b"old")
    archive(cat, "data/photos/IMG_1 (2).jpg", b"older")
    entry = only(
        plan.build_plan(hashed(("IMG_1.jpg", b"new")), COLLECTION, cat, bucket=BUCKET), "IMG_1.jpg"
    )
    assert entry.key == "data/photos/IMG_1 (3).jpg"


def test_suffix_would_clash_with_a_file_of_the_batch(cat: catalog.Catalog) -> None:
    archive(cat, "data/photos/IMG_1.jpg", b"old")
    result = plan.build_plan(
        hashed(("IMG_1.jpg", b"new"), ("IMG_1 (2).jpg", b"other")), COLLECTION, cat, bucket=BUCKET
    )
    assert only(result, "IMG_1 (2).jpg").key == "data/photos/IMG_1 (2).jpg"
    assert not only(result, "IMG_1 (2).jpg").renamed
    assert only(result, "IMG_1.jpg").key == "data/photos/IMG_1 (3).jpg"


def test_two_renamed_files_get_different_keys(cat: catalog.Catalog) -> None:
    archive(cat, "data/photos/a.jpg", b"old-a")
    archive(cat, "data/photos/A.jpg", b"old-A")
    result = plan.build_plan(
        hashed(("a.jpg", b"new-a"), ("A.jpg", b"new-A")), COLLECTION, cat, bucket=BUCKET
    )
    keys = [entry.key for entry in result.entries]
    assert keys == ["data/photos/a (2).jpg", "data/photos/A (2).jpg"]


def test_unfinished_upload_of_the_same_file(cat: catalog.Catalog) -> None:
    archive(cat, "data/photos/IMG_1.jpg", b"same", status=STATUS_UPLOADING)
    entry = only(
        plan.build_plan(hashed(("IMG_1.jpg", b"same")), COLLECTION, cat, bucket=BUCKET), "IMG_1.jpg"
    )
    assert entry.action is Action.UPLOAD
    assert entry.key == "data/photos/IMG_1.jpg"
    assert not entry.renamed


def test_unfinished_upload_of_other_content_is_not_overwritten(cat: catalog.Catalog) -> None:
    archive(cat, "data/photos/IMG_1.jpg", b"other", status=STATUS_UPLOADING)
    entry = only(
        plan.build_plan(hashed(("IMG_1.jpg", b"new")), COLLECTION, cat, bucket=BUCKET), "IMG_1.jpg"
    )
    assert entry.key == "data/photos/IMG_1 (2).jpg"


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("data/p/README", "data/p/README (2)"),
        ("data/p/.bashrc", "data/p/.bashrc (2)"),
        ("data/p/archive.tar.gz", "data/p/archive.tar (2).gz"),
        ("data/p/v1.0/notes", "data/p/v1.0/notes (2)"),
    ],
)
def test_numbered_key(key: str, expected: str) -> None:
    assert plan.numbered_key(key, 2) == expected


# Key length


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("data/trips/a/IMG_1.jpg", True),
        ("data/trips/a/IMG_1 (12).jpg", True),
        ("data/trips/a/IMG_1 (2)x.jpg", False),
        ("data/trips/b/IMG_1.jpg", False),
        ("data/other/a/IMG_1.jpg", False),
    ],
)
def test_is_key_of(key: str, expected: bool) -> None:
    assert plan.is_key_of(key, "trips", "a/IMG_1.jpg") is expected


def test_key_of_exactly_1024_bytes_is_allowed(cat: catalog.Catalog) -> None:
    name = "a" * (1024 - len("data/photos/"))
    entry = only(plan.build_plan(hashed((name, b"x")), COLLECTION, cat, bucket=BUCKET), name)
    assert entry.action is Action.UPLOAD
    assert len(entry.key.encode()) == 1024


def test_very_long_path(cat: catalog.Catalog) -> None:
    name = "é" * 507  # 1,014 bytes, so the key is 1,026 bytes
    entry = only(plan.build_plan(hashed((name, b"x")), COLLECTION, cat, bucket=BUCKET), name)
    assert entry.action is Action.KEY_TOO_LONG


def test_suffix_that_makes_the_key_too_long(cat: catalog.Catalog) -> None:
    name = "a" * (1024 - len("data/photos/") - 4) + ".jpg"
    archive(cat, f"data/photos/{name}", b"old")
    entry = only(plan.build_plan(hashed((name, b"new")), COLLECTION, cat, bucket=BUCKET), name)
    assert entry.action is Action.KEY_TOO_LONG


# Totals and no changes


def test_mixed_folder_totals(cat: catalog.Catalog) -> None:
    archive(cat, "data/photos/old.jpg", b"archived!")
    result = plan.build_plan(
        hashed(("new.jpg", b"0123456789"), ("old.jpg", b"archived!"), ("dup.jpg", b"archived!")),
        COLLECTION,
        cat,
        bucket=BUCKET,
    )
    assert result.count(Action.UPLOAD) == 1
    assert result.bytes(Action.UPLOAD) == 10
    assert result.count(Action.ALREADY_ARCHIVED) == 1
    assert result.count(Action.DUPLICATE_OF_ARCHIVE) == 1
    assert result.bytes(Action.DUPLICATE_OF_ARCHIVE) == 9
    assert result.count(Action.DUPLICATE_IN_BATCH) == 0


def test_planning_changes_nothing(tmp_path: Path) -> None:
    folder = tmp_path / "photos"
    (folder / "trip").mkdir(parents=True)
    (folder / "a.jpg").write_bytes(b"aaa")
    (folder / "trip" / "b.jpg").write_bytes(b"aaa")
    with catalog.open_catalog(tmp_path / "data") as writable:
        archive(writable, "data/photos/a.jpg", b"old")

    def snapshot() -> dict[str, tuple[bytes, int]]:
        return {
            str(path): (path.read_bytes(), path.stat().st_mtime_ns)
            for path in sorted(tmp_path.rglob("*"))
            if path.is_file()
        }

    before = snapshot()
    hashes = scanner.hash_files(scanner.scan(folder))
    with catalog.open_read_only(tmp_path / "data") as read_only:
        result = plan.build_plan(hashes, plan.collection_name(folder), read_only, bucket=BUCKET)
    assert result.count(Action.UPLOAD) == 1
    assert result.count(Action.DUPLICATE_IN_BATCH) == 1
    assert snapshot() == before


# Review round 1


@pytest.mark.parametrize("status", [STATUS_UPLOADING, catalog.STATUS_MISSING])
def test_interrupted_renamed_upload_keeps_its_key(cat: catalog.Catalog, status: str) -> None:
    archive(cat, "data/photos/a.jpg", b"old")
    archive(cat, "data/photos/a (2).jpg", b"new", status=status, rel_path="a.jpg")
    entry = only(
        plan.build_plan(hashed(("a.jpg", b"new")), COLLECTION, cat, bucket=BUCKET), "a.jpg"
    )
    assert entry.action is Action.UPLOAD
    assert entry.key == "data/photos/a (2).jpg"
    assert entry.renamed


def test_interrupted_upload_prefers_an_archived_copy(cat: catalog.Catalog) -> None:
    archive(cat, "data/photos/a (2).jpg", b"new", status=STATUS_UPLOADING, rel_path="a.jpg")
    archive(cat, "data/old/copy.jpg", b"new")
    entry = only(
        plan.build_plan(hashed(("a.jpg", b"new")), COLLECTION, cat, bucket=BUCKET), "a.jpg"
    )
    assert entry.action is Action.DUPLICATE_OF_ARCHIVE
    assert entry.key == "data/old/copy.jpg"


@pytest.mark.parametrize(
    "name",
    [
        "a\u200bb",  # zero-width space (Cf)
        "a\u202eb",  # right-to-left override (Cf)
        "a\u2028b",  # line separator (Zl)
        "a\u2029b",  # paragraph separator (Zp)
    ],
)
def test_invisible_characters_in_collection_names(tmp_path: Path, name: str) -> None:
    with pytest.raises(PlanError, match="invisible"):
        plan.collection_name(tmp_path, name)


@pytest.mark.parametrize("name", ["photos\u2003", "photos\u00a0", "\u3000photos"])
def test_other_whitespace_around_collection_names(tmp_path: Path, name: str) -> None:
    with pytest.raises(PlanError, match="space"):
        plan.collection_name(tmp_path, name)


def test_collection_name_length(tmp_path: Path) -> None:
    assert plan.collection_name(tmp_path, "a" * 255) == "a" * 255
    with pytest.raises(PlanError, match="at most 255 bytes"):
        plan.collection_name(tmp_path, "a" * 256)
    with pytest.raises(PlanError, match="at most 255 bytes"):
        plan.collection_name(tmp_path, "é" * 128)  # 256 bytes


def test_default_collection_keeps_the_name_of_a_linked_folder(tmp_path: Path) -> None:
    target = tmp_path / "real-name"
    target.mkdir()
    link = tmp_path / "Trips 2019"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are not allowed here (Windows without developer mode)")
    assert plan.collection_name(link) == "Trips 2019"
