# SPDX-License-Identifier: Apache-2.0
"""The safe-to-delete report and the note: specs/safe-to-delete. Temporary folders only."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from icedepot.core import catalog, report, scanner
from icedepot.core.catalog import STATUS_MISSING, STATUS_UPLOADING, STATUS_VERIFIED
from icedepot.core.report import Reason
from icedepot.core.rules import Rules

COLLECTION = "photos"
BUCKET = "icedepot-123456789012-us-east-1"


@pytest.fixture
def cat(tmp_path: Path) -> Iterator[catalog.Catalog]:
    with catalog.open_catalog(tmp_path / "app") as opened:
        opened.start_batch("b1", "/src", COLLECTION, BUCKET)
        yield opened


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / COLLECTION
    path.mkdir()
    return path


def write(path: Path, content: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def record(
    cat: catalog.Catalog, folder: Path, rel_path: str, status: str = STATUS_VERIFIED
) -> catalog.ArchivedObject:
    """Record the file as archived, with its current size, modified time and content."""
    path = folder / rel_path
    st = path.stat()
    return cat.add_object(
        key=f"data/{COLLECTION}/{rel_path}",
        collection=COLLECTION,
        rel_path=rel_path,
        size=st.st_size,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        mtime_ns=st.st_mtime_ns,
        status=status,
        batch_id="b1",
        bucket=BUCKET,
    )


def touch(path: Path, delta_ns: int = 5_000_000_000) -> None:
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + delta_ns))


def build(folder: Path, cat: catalog.Catalog, **extra: object) -> report.Report:
    return report.build(scanner.scan(folder), COLLECTION, cat, bucket=BUCKET, **extra)  # type: ignore[arg-type]


def reasons(result: report.Report) -> dict[str, Reason]:
    return {item.rel_path: item.reason for item in result.not_safe}


def test_archived_and_untouched(folder: Path, cat: catalog.Catalog) -> None:
    write(folder / "a.jpg", b"0123456789")
    record(cat, folder, "a.jpg")
    result = build(folder, cat)
    assert result.safe == [report.SafeFile("a.jpg", "data/photos/a.jpg", 10, BUCKET)]
    assert result.not_safe == []
    assert result.whole_folder
    assert result.safe_bytes == 10
    assert result.buckets == [BUCKET]


def test_edited_after_archiving(folder: Path, cat: catalog.Catalog) -> None:
    path = write(folder / "a.jpg")
    record(cat, folder, "a.jpg")
    touch(path)
    result = build(folder, cat)
    assert result.safe == []
    assert reasons(result) == {"a.jpg": Reason.CHANGED}
    assert result.safe_folders == []


def test_size_changed(folder: Path, cat: catalog.Catalog) -> None:
    path = write(folder / "a.jpg", b"one")
    record(cat, folder, "a.jpg")
    mtime = path.stat().st_mtime_ns
    path.write_bytes(b"longer")
    os.utime(path, ns=(mtime, mtime))
    assert reasons(build(folder, cat)) == {"a.jpg": Reason.CHANGED}


def test_never_archived(folder: Path, cat: catalog.Catalog) -> None:
    write(folder / "b.jpg")
    assert reasons(build(folder, cat)) == {"b.jpg": Reason.NOT_ARCHIVED}


@pytest.mark.parametrize("status", [STATUS_UPLOADING, STATUS_MISSING])
def test_upload_not_verified(folder: Path, cat: catalog.Catalog, status: str) -> None:
    write(folder / "c.jpg")
    record(cat, folder, "c.jpg", status=status)
    assert reasons(build(folder, cat)) == {"c.jpg": Reason.NOT_ARCHIVED}


def test_found_through_an_alias(folder: Path, cat: catalog.Catalog) -> None:
    write(folder / "a.jpg", b"same")
    copy = write(folder / "copy" / "a.jpg", b"same")
    obj = record(cat, folder, "a.jpg")
    cat.add_alias(obj.id, COLLECTION, "copy/a.jpg", "b1", copy.stat().st_mtime_ns)
    result = build(folder, cat)
    assert [(item.rel_path, item.key) for item in result.safe] == [
        ("a.jpg", "data/photos/a.jpg"),
        ("copy/a.jpg", "data/photos/a.jpg"),
    ]
    assert result.whole_folder


def test_old_alias_is_not_confirmed(folder: Path, cat: catalog.Catalog) -> None:
    write(folder / "a.jpg", b"same")
    write(folder / "copy" / "a.jpg", b"same")
    obj = record(cat, folder, "a.jpg")
    cat.add_alias(obj.id, COLLECTION, "copy/a.jpg", "b1")  # no time: catalog version 1
    result = build(folder, cat)
    assert reasons(result) == {"copy/a.jpg": Reason.NOT_CONFIRMED}
    assert "run `icedepot archive`" in Reason.NOT_CONFIRMED.value
    assert result.safe_folders == []


def test_any_matching_record_will_do(folder: Path, cat: catalog.Catalog) -> None:
    path = write(folder / "a.jpg", b"old")
    record(cat, folder, "a.jpg")
    path.write_bytes(b"new content")
    touch(path)
    st = path.stat()
    cat.add_object(
        key="data/photos/a (2).jpg",
        collection=COLLECTION,
        rel_path="a.jpg",
        size=st.st_size,
        sha256="f" * 64,
        mtime_ns=st.st_mtime_ns,
        status=STATUS_VERIFIED,
        batch_id="b1",
        bucket=BUCKET,
    )
    result = build(folder, cat)
    assert [item.key for item in result.safe] == ["data/photos/a (2).jpg"]


@pytest.mark.parametrize("with_hashes", [False, True])
def test_stale_listing_is_not_trusted(
    folder: Path, cat: catalog.Catalog, monkeypatch: pytest.MonkeyPatch, with_hashes: bool
) -> None:
    """The scan's values can lag on Windows: the file is read again before it is safe."""
    write(folder / "a.jpg", b"same")
    record(cat, folder, "a.jpg")
    hashes = hashed(folder) if with_hashes else None
    scan = scanner.scan(folder)
    real_stat = os.stat

    def newer(path: Path, follow_symlinks: bool = True) -> SimpleNamespace:
        st = real_stat(path, follow_symlinks=follow_symlinks)
        return SimpleNamespace(
            st_mode=st.st_mode, st_size=st.st_size, st_mtime_ns=st.st_mtime_ns + 1
        )

    monkeypatch.setattr(report.os, "stat", newer)
    result = report.build(scan, COLLECTION, cat, hashed=hashes, bucket=BUCKET)
    expected = Reason.CHANGED_SINCE_HASHED if with_hashes else Reason.CHANGED
    assert reasons(result) == {"a.jpg": expected}


def test_file_gone_before_the_check(folder: Path, cat: catalog.Catalog) -> None:
    path = write(folder / "a.jpg")
    record(cat, folder, "a.jpg")
    scan = scanner.scan(folder)
    hashes = hashed(folder)
    path.unlink()
    assert reasons(report.build(scan, COLLECTION, cat, bucket=BUCKET)) == {"a.jpg": Reason.CHANGED}
    assert reasons(report.build(scan, COLLECTION, cat, hashed=hashes, bucket=BUCKET)) == {
        "a.jpg": Reason.CHANGED_SINCE_HASHED
    }


def test_key_prefixes_and_file_count(folder: Path, cat: catalog.Catalog) -> None:
    write(folder / "a.jpg", b"same")
    obj = cat.add_object(
        key="data/other/a.jpg",
        collection="other",
        rel_path="a.jpg",
        size=4,
        sha256="a" * 64,
        mtime_ns=1,
        status=STATUS_VERIFIED,
        bucket=BUCKET,
    )
    cat.add_alias(obj.id, COLLECTION, "a.jpg", None, (folder / "a.jpg").stat().st_mtime_ns)
    write(folder / "b.jpg")
    write(folder / "notes.tmp")
    result = build(folder, cat)
    assert result.key_prefixes == ["data/other/"]
    assert result.files_not_safe == 1
    text = report.note_text(result, "0.1.0")
    assert "Key prefix: data/other/" in text
    assert "Files left out because they were not safe to delete: 1" in text


# With this run's hashes


def hashed(folder: Path) -> dict[str, scanner.HashedFile]:
    return {item.file.rel_path: item for item in scanner.hash_files(scanner.scan(folder)).hashed}


def test_touched_but_same_content(folder: Path, cat: catalog.Catalog) -> None:
    path = write(folder / "a.jpg", b"same")
    obj = record(cat, folder, "a.jpg")
    touch(path)
    assert reasons(build(folder, cat)) == {"a.jpg": Reason.CHANGED}
    assert "run `icedepot archive`" in Reason.CHANGED.value
    result = build(folder, cat, hashed=hashed(folder))
    assert [item.rel_path for item in result.safe] == ["a.jpg"]
    assert result.whole_folder
    assert report.record_confirmations(result, cat) == 1
    # A report from the catalog alone now finds it safe; the upload's time is kept.
    assert build(folder, cat).whole_folder
    kept = cat.object_by_id(obj.id)
    assert kept is not None
    assert kept.mtime_ns == obj.mtime_ns
    # Nothing new to record on the next run.
    assert build(folder, cat, hashed=hashed(folder)).confirmations == []


def test_old_alias_is_confirmed_by_a_run(folder: Path, cat: catalog.Catalog) -> None:
    write(folder / "a.jpg", b"same")
    write(folder / "copy" / "a.jpg", b"same")
    obj = record(cat, folder, "a.jpg")
    cat.add_alias(obj.id, COLLECTION, "copy/a.jpg", "b1")  # no time: catalog version 1
    result = build(folder, cat, hashed=hashed(folder))
    assert result.whole_folder
    report.record_confirmations(result, cat)
    assert build(folder, cat).whole_folder


def test_edited_during_the_run(folder: Path, cat: catalog.Catalog) -> None:
    path = write(folder / "a.jpg", b"same")
    record(cat, folder, "a.jpg")
    hashes = hashed(folder)
    touch(path)
    assert reasons(build(folder, cat, hashed=hashes)) == {"a.jpg": Reason.CHANGED_SINCE_HASHED}


def test_hashed_content_not_archived(folder: Path, cat: catalog.Catalog) -> None:
    path = write(folder / "a.jpg", b"old")
    record(cat, folder, "a.jpg")
    path.write_bytes(b"new")
    write(folder / "b.jpg", b"never")
    hashes = hashed(folder)
    assert reasons(build(folder, cat, hashed=hashes)) == {
        "a.jpg": Reason.CHANGED,
        "b.jpg": Reason.NOT_ARCHIVED,
    }


def test_added_during_the_run(folder: Path, cat: catalog.Catalog) -> None:
    write(folder / "trip" / "a.jpg")
    record(cat, folder, "trip/a.jpg")
    hashes = hashed(folder)
    write(folder / "trip" / "new.jpg")
    result = build(folder, cat, hashed=hashes)
    assert reasons(result) == {"trip/new.jpg": Reason.NOT_ARCHIVED}
    assert result.safe_folders == []
    assert [item.rel_path for item in result.loose_files] == ["trip/a.jpg"]


# Folders


def test_nested_safe_folders(folder: Path, cat: catalog.Catalog) -> None:
    for rel in ("trip/a.jpg", "trip/day1/b.jpg", "trip/day1/c.jpg", "home/d.jpg"):
        write(folder / rel)
        record(cat, folder, rel)
    write(folder / "home" / "new.jpg")
    result = build(folder, cat)
    assert result.safe_folders == ["trip"]
    assert [item.rel_path for item in result.loose_files] == ["home/d.jpg"]
    assert not result.whole_folder


def test_one_file_not_archived(folder: Path, cat: catalog.Catalog) -> None:
    for rel in ("trip/a.jpg", "trip/day1/b.jpg", "trip/day2/x.jpg"):
        write(folder / rel)
        record(cat, folder, rel)
    write(folder / "trip" / "day2" / "c.jpg")
    result = build(folder, cat)
    assert result.safe_folders == ["trip/day1"]
    assert sorted(item.rel_path for item in result.loose_files) == [
        "trip/a.jpg",
        "trip/day2/x.jpg",
    ]


def test_clutter_does_not_block(folder: Path, cat: catalog.Catalog) -> None:
    write(folder / "a.jpg")
    record(cat, folder, "a.jpg")
    for name in (".DS_Store", "._a.jpg", "sub/Thumbs.db", "sub/DESKTOP.INI"):
        write(folder / name)
    write(folder / "sub" / "b.jpg")
    record(cat, folder, "sub/b.jpg")
    result = build(folder, cat)
    assert result.not_safe == []
    assert result.safe_folders == [""]


def test_temporary_file_blocks(folder: Path, cat: catalog.Catalog) -> None:
    write(folder / "a.jpg")
    record(cat, folder, "a.jpg")
    write(folder / "docs" / "notes.tmp")
    write(folder / "docs" / "b.jpg")
    record(cat, folder, "docs/b.jpg")
    result = build(folder, cat)
    assert reasons(result) == {"docs/notes.tmp": Reason.IGNORED}
    assert result.safe_folders == []
    assert {item.rel_path for item in result.loose_files} == {"a.jpg", "docs/b.jpg"}


def test_link_blocks(folder: Path, cat: catalog.Catalog, tmp_path: Path) -> None:
    write(folder / "trip" / "a.jpg")
    record(cat, folder, "trip/a.jpg")
    target = write(tmp_path / "elsewhere.jpg")
    try:
        (folder / "trip" / "link.jpg").symlink_to(target)
    except OSError:
        pytest.skip("this system cannot make symbolic links")
    result = build(folder, cat)
    assert [(item.rel_path, item.reason) for item in result.not_safe] == [
        ("trip/link.jpg", Reason.SKIPPED)
    ]
    assert "link" in result.not_safe[0].text
    assert result.safe_folders == []


def test_unreadable_folder_blocks(folder: Path, cat: catalog.Catalog) -> None:
    write(folder / "trip" / "a.jpg")
    record(cat, folder, "trip/a.jpg")
    write(folder / "other" / "b.jpg")
    record(cat, folder, "other/b.jpg")
    scan = scanner.scan(folder)
    scan.unreadable.append(scanner.Problem("trip/locked", "Permission denied"))
    result = report.build(scan, COLLECTION, cat, bucket=BUCKET)
    assert result.safe_folders == ["other"]
    assert result.not_safe[0].text == "cannot be read: Permission denied"


def test_folder_without_safe_files_is_not_listed(folder: Path, cat: catalog.Catalog) -> None:
    write(folder / "only" / ".DS_Store")
    result = build(folder, cat)
    assert result.safe_folders == []
    assert result.safe == []


def test_no_catalog_yet(folder: Path, tmp_path: Path) -> None:
    write(folder / "a.jpg")
    with catalog.open_read_only(tmp_path / "none") as empty:
        result = build(folder, empty)
    assert reasons(result) == {"a.jpg": Reason.NOT_ARCHIVED}
    assert not (tmp_path / "none").exists()


def test_report_only_reads(
    folder: Path, cat: catalog.Catalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(folder / "a.jpg", b"content")
    record(cat, folder, "a.jpg")
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.rglob("*")}

    def no_reads(*_: object, **__: object) -> None:
        pytest.fail("a file was opened")

    monkeypatch.setattr("builtins.open", no_reads)
    monkeypatch.setattr(Path, "open", no_reads)
    build(folder, cat)
    monkeypatch.undo()
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.rglob("*")} == before


# The note


def test_note_text(folder: Path, cat: catalog.Catalog) -> None:
    write(folder / "Koh Samui" / "IMG_4821.HEIC")
    record(cat, folder, "Koh Samui/IMG_4821.HEIC")
    write(folder / "new.jpg")
    result = build(folder, cat)
    moment = datetime(2026, 12, 17, 11, 5, tzinfo=UTC)
    result.checked = datetime(2026, 12, 16, 9, 30, tzinfo=UTC)
    text = report.note_text(result, "0.1.0", now=moment)
    looked = result.checked.astimezone()
    assert f"last looked at, on {looked:%Y-%m-%d %H:%M}" in text  # not the time it is written
    assert text.startswith("IceDepot: where did my files go\n")
    assert f"Folder on this computer: {folder}" in text
    assert "Collection: photos" in text
    assert f"Bucket: {BUCKET}" in text
    assert "Key prefix: data/photos/" in text
    assert "Files listed: 1 (1 bytes)" in text
    assert "Files left out because they were not safe to delete: 1" in text
    assert "Initiate restore" in text
    assert "Bulk retrieval" in text
    assert "48 hours" in text
    assert "planned" not in text
    assert "icedepot restore request" in text
    assert "icedepot restore download" in text
    assert "IceDepot 0.1.0" in text
    assert text.endswith("Koh Samui/IMG_4821.HEIC -> data/photos/Koh Samui/IMG_4821.HEIC\n")
    assert "new.jpg" not in text


def test_note_says_how_old_the_catalog_is(folder: Path, cat: catalog.Catalog) -> None:
    line = f"This computer's catalog last matched the bucket {BUCKET} at 2026-12-16 09:30. " * 2
    text = report.note_text(build(folder, cat), "0.1.0", old_catalog=line)
    before = text.partition("\n\nFolder on this computer")[0].splitlines()
    assert (
        " ".join(
            before[
                before.index(
                    "yourself. A file changed after that time is not in the archive as it is now."
                )
                + 2 :
            ]
        )
        == line.strip()
    )
    assert max(map(len, before)) <= 88


def test_note_names_the_bucket_checked(folder: Path, cat: catalog.Catalog) -> None:
    path = write(folder / "a.jpg")
    cat.add_object(
        key="data/photos/a.jpg",
        collection=COLLECTION,
        rel_path="a.jpg",
        size=1,
        sha256="a" * 64,
        mtime_ns=path.stat().st_mtime_ns,
        status=STATUS_VERIFIED,
        bucket=BUCKET,
    )
    text = report.note_text(build(folder, cat), "0.1.0")
    assert f"Bucket: {BUCKET}\n" in text


def test_note_without_a_known_bucket(folder: Path) -> None:
    result = report.Report(root=folder, collection=COLLECTION)
    result.safe.append(report.SafeFile("a.jpg", "data/photos/a.jpg", 1, None))
    text = report.note_text(result, "0.1.0")
    assert "Bucket: the IceDepot bucket of your AWS account" in text


def test_note_escapes_line_breaks(folder: Path) -> None:
    result = report.Report(root=folder, collection=COLLECTION)
    result.safe.append(report.SafeFile("a\nb.jpg", "data/photos/a\nb.jpg", 1, None))
    text = report.note_text(result, "0.1.0")
    assert "a\\nb.jpg -> data/photos/a\\nb.jpg\n" in text


def test_write_note(tmp_path: Path, folder: Path) -> None:
    path = tmp_path / "where.txt"
    report.write_note("héllo\n", path, folder)
    assert path.read_bytes() == "héllo\n".encode()


def test_note_never_replaces_a_file(tmp_path: Path, folder: Path) -> None:
    path = write(tmp_path / "where.txt", b"keep me")
    with pytest.raises(report.NoteError, match="already exists"):
        report.write_note("new", path, folder)
    assert path.read_bytes() == b"keep me"
    with pytest.raises(report.NoteError, match="already exists"):
        report.write_note("new", tmp_path, folder)


def test_note_never_follows_a_dangling_link(tmp_path: Path, folder: Path) -> None:
    link = tmp_path / "where.txt"
    try:
        link.symlink_to(tmp_path / "missing.txt")
    except OSError:
        pytest.skip("this system cannot make symbolic links")
    with pytest.raises(report.NoteError, match="already exists"):
        report.write_note("new", link, folder)
    assert not (tmp_path / "missing.txt").exists()


def test_note_in_a_missing_folder(tmp_path: Path, folder: Path) -> None:
    with pytest.raises(report.NoteError, match="cannot be created"):
        report.write_note("new", tmp_path / "missing" / "where.txt", folder)
    assert not (tmp_path / "missing").exists()


@pytest.mark.parametrize("rel", ["where.txt", "trip/where.txt", "trip/../where.txt"])
def test_note_inside_the_folder_is_refused(folder: Path, rel: str) -> None:
    (folder / "trip").mkdir()
    with pytest.raises(report.NoteError, match="inside"):
        report.write_note("new", folder / rel, folder)
    assert sorted(p.name for p in folder.rglob("*")) == ["trip"]


def test_note_next_to_the_folder_is_fine(tmp_path: Path, folder: Path) -> None:
    sibling = tmp_path / (folder.name + "-where.txt")
    report.write_note("new", sibling, folder)
    assert sibling.read_text(encoding="utf-8") == "new"


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_note_inside_the_folder_any_case(
    folder: Path, monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    monkeypatch.setattr(report.sys, "platform", platform)
    upper = folder.parent / folder.name.upper() / "where.txt"
    with pytest.raises(report.NoteError, match="inside"):
        report.check_note_path(upper, folder)


def test_note_case_matters_on_linux(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if (folder.parent / folder.name.upper()).exists():
        pytest.skip("this file system ignores case, so the other case is the same folder")
    monkeypatch.setattr(report.sys, "platform", "linux")
    report.check_note_path(folder.parent / folder.name.upper() / "where.txt", folder)


def test_note_inside_the_folder_on_a_case_insensitive_drive(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A FAT or exFAT drive on Linux: another case names the same folder."""
    monkeypatch.setattr(report.sys, "platform", "linux")
    other_case = folder.parent / folder.name.upper()
    real_samefile = os.path.samefile

    def samefile(a: Path, b: Path) -> bool:
        if Path(a) == other_case:
            return real_samefile(folder, b)
        return real_samefile(a, b)

    monkeypatch.setattr(report.os.path, "samefile", samefile)
    monkeypatch.setattr(Path, "exists", lambda self: self == other_case or os.path.lexists(self))
    with pytest.raises(report.NoteError, match="inside"):
        report.check_note_path(other_case / "where.txt", folder)


def test_note_raced_by_another_program(
    tmp_path: Path, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "where.txt"
    monkeypatch.setattr(os.path, "lexists", lambda _: False)
    write(path, b"keep me")
    with pytest.raises(report.NoteError, match="already exists"):
        report.write_note("new", path, folder)
    assert path.read_bytes() == b"keep me"


def test_note_write_fails_halfway(
    tmp_path: Path, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Broken:
        def __enter__(self) -> Broken:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def write(self, _: str) -> None:
            raise OSError(28, "No space left on device")

    monkeypatch.setattr("builtins.open", lambda *_, **__: Broken())
    with pytest.raises(report.NoteError, match="may be incomplete"):
        report.write_note("new", tmp_path / "where.txt", folder)


def test_note_check_survives_unreadable_parents(
    tmp_path: Path, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> bool:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(report.os.path, "samefile", refuse)
    report.check_note_path(tmp_path / "where.txt", folder)


def test_left_out_by_the_rules(folder: Path, cat: catalog.Catalog) -> None:
    """Archived before the rule and unchanged: safe. Otherwise never, and its folder neither."""
    for name in ("kept/a.jpg", "kept/old.mov", "new/b.jpg", "new/new.mov", "edited/c.mov"):
        write(folder / name)
    for name in ("kept/a.jpg", "kept/old.mov", "new/b.jpg", "edited/c.mov"):
        record(cat, folder, name)
    touch(folder / "edited" / "c.mov")
    listing = scanner.scan(folder, Rules(types=("video",)))
    result = report.build(listing, COLLECTION, cat, bucket=BUCKET)
    assert [item.rel_path for item in result.safe] == ["kept/a.jpg", "kept/old.mov", "new/b.jpg"]
    assert result.safe_folders == ["kept"]
    assert not result.whole_folder
    assert reasons(result) == {"new/new.mov": Reason.LEFT_OUT, "edited/c.mov": Reason.LEFT_OUT}
    assert all("a video" in item.detail for item in result.not_safe)


def test_left_out_is_never_safe_after_a_run(folder: Path, cat: catalog.Catalog) -> None:
    """The run did not read it, and its content can differ behind the same size and date."""
    path = write(folder / "vault.hc", b"one")
    record(cat, folder, "vault.hc")
    before = path.stat()
    path.write_bytes(b"two")
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    listing = scanner.scan(folder, Rules(names=("*.hc",)))
    result = report.build(listing, COLLECTION, cat, bucket=BUCKET, hashed={})
    assert result.safe == [] and result.safe_folders == []
    assert reasons(result) == {"vault.hc": Reason.LEFT_OUT}
