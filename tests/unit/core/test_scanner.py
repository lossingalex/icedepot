# SPDX-License-Identifier: Apache-2.0
"""Folder scan and hashing: specs/folder-scan. Temporary folders only (safety rule 1)."""

import inspect
import os
import sys
import threading
import time
import unicodedata
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from icedepot.core import scanner
from icedepot.core.rules import Rules

ABC_SHA256 = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def write(path: Path, content: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def rel_paths(result: scanner.ScanResult) -> list[str]:
    return [f.rel_path for f in result.files]


def skipped(result: scanner.ScanResult) -> dict[str, scanner.SkipReason]:
    return {item.rel_path: item.reason for item in result.skipped}


def test_nested_folders_are_listed_in_order_and_unchanged(tmp_path: Path) -> None:
    b = write(tmp_path / "trip" / "b.jpg", b"bb")
    a = write(tmp_path / "a.jpg", b"a")
    before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in (a, b)}

    result = scanner.scan(tmp_path)

    assert rel_paths(result) == ["a.jpg", "trip/b.jpg"]
    assert [f.size for f in result.files] == [1, 2]
    assert result.files[0].mtime_ns == a.stat().st_mtime_ns
    assert result.total_bytes == 3
    assert {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in (a, b)} == before
    assert scanner.scan(tmp_path).files == result.files


def test_nfd_names_become_nfc(tmp_path: Path) -> None:
    nfd = unicodedata.normalize("NFD", "Café")
    write(tmp_path / nfd / f"{nfd}.jpg")
    assert rel_paths(scanner.scan(tmp_path)) == ["Café/Café.jpg"]


@pytest.mark.parametrize("make", ["missing", "file"])
def test_folder_must_exist(tmp_path: Path, make: str) -> None:
    target = tmp_path / "target"
    if make == "file":
        write(target)
    with pytest.raises(scanner.ScanError, match="target"):
        scanner.scan(target)


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need extra rights on Windows")
def test_links_are_not_followed(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    write(outside / "secret.jpg")
    chosen = tmp_path / "chosen"
    write(chosen / "a.jpg")
    (chosen / "to-outside").symlink_to(outside, target_is_directory=True)
    (chosen / "link.jpg").symlink_to(chosen / "a.jpg")

    result = scanner.scan(chosen)

    assert rel_paths(result) == ["a.jpg"]
    assert skipped(result) == {
        "link.jpg": scanner.SkipReason.LINK,
        "to-outside": scanner.SkipReason.LINK,
    }


def test_junction_tag_counts_as_link() -> None:
    assert scanner._is_junction(SimpleNamespace(st_reparse_tag=scanner.IO_REPARSE_TAG_MOUNT_POINT))
    assert not scanner._is_junction(SimpleNamespace(st_reparse_tag=0))
    assert not scanner._is_junction(SimpleNamespace())


def test_default_ignore_rules(tmp_path: Path) -> None:
    for name in (
        ".DS_Store",
        "._IMG_1.jpg",
        "THUMBS.DB",
        "desktop.ini",
        "~$report.docx",
        ".~lock.notes.odt#",
        "upload.TMP",
        "IMG_1.jpg",
    ):
        write(tmp_path / name)
    result = scanner.scan(tmp_path)
    assert rel_paths(result) == ["IMG_1.jpg"]
    assert len(result.ignored) == 7


def test_extra_ignore_pattern(tmp_path: Path) -> None:
    write(tmp_path / "cat.lrcat-wal")
    write(tmp_path / "a.jpg")
    result = scanner.scan(tmp_path, Rules(("*.lrcat-wal",)))
    assert rel_paths(result) == ["a.jpg"]
    assert [item.file.rel_path for item in result.ruled_out] == ["cat.lrcat-wal"]


def test_google_pointer_files_are_skipped(tmp_path: Path) -> None:
    write(tmp_path / "Budget.gsheet", b'{"url": "https://example.invalid"}')
    write(tmp_path / "Notes.GDOC")
    write(tmp_path / "a.jpg")
    result = scanner.scan(tmp_path)
    assert rel_paths(result) == ["a.jpg"]
    assert skipped(result) == {
        "Budget.gsheet": scanner.SkipReason.GOOGLE_POINTER,
        "Notes.GDOC": scanner.SkipReason.GOOGLE_POINTER,
    }
    assert "export" in scanner.SkipReason.GOOGLE_POINTER.value


def test_library_bundles_are_not_entered(tmp_path: Path) -> None:
    write(tmp_path / "Photos Library.photoslibrary" / "originals" / "x.heic")
    write(tmp_path / "a.jpg")
    result = scanner.scan(tmp_path)
    assert rel_paths(result) == ["a.jpg"]
    assert skipped(result) == {"Photos Library.photoslibrary": scanner.SkipReason.LIBRARY_BUNDLE}
    assert "Apple Photos import" in scanner.SkipReason.LIBRARY_BUNDLE.value


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_special_files_are_skipped(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "pipe")
    assert skipped(scanner.scan(tmp_path)) == {"pipe": scanner.SkipReason.NOT_A_FILE}


@pytest.mark.parametrize(
    ("stat", "expected"),
    [
        (SimpleNamespace(st_flags=scanner.SF_DATALESS), True),
        (SimpleNamespace(st_flags=0x20), False),
        (SimpleNamespace(st_file_attributes=scanner.FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS), True),
        (SimpleNamespace(st_file_attributes=scanner.FILE_ATTRIBUTE_RECALL_ON_OPEN), True),
        (SimpleNamespace(st_file_attributes=scanner.FILE_ATTRIBUTE_OFFLINE | 0x20), True),
        (SimpleNamespace(st_file_attributes=0x20), False),
        (SimpleNamespace(), False),
    ],
)
def test_cloud_only_detection(stat: object, expected: bool) -> None:
    assert scanner.is_cloud_only(stat) is expected


def cloud_scan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> scanner.ScanResult:
    """A scan where files named cloud-* look like placeholders."""
    write(tmp_path / "local.jpg", b"local")
    write(tmp_path / "cloud-1.mov", b"12345")
    write(tmp_path / "cloud-2.mov", b"123")
    real = scanner.is_cloud_only
    names = iter(["cloud-1.mov", "cloud-2.mov", "local.jpg"])  # sorted scan order

    def fake(st: object) -> bool:
        return next(names).startswith("cloud") or real(st)

    monkeypatch.setattr(scanner, "is_cloud_only", fake)
    return scanner.scan(tmp_path)


def test_cloud_only_files_are_counted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = cloud_scan(tmp_path, monkeypatch)
    assert [f.rel_path for f in result.cloud_only] == ["cloud-1.mov", "cloud-2.mov"]
    assert result.cloud_only_bytes == 8


def test_not_enough_space_reads_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = cloud_scan(tmp_path, monkeypatch)

    def no_reads(path: Path, stopped: object) -> str:
        raise AssertionError("a file was read")

    monkeypatch.setattr(scanner, "sha256_of", no_reads)
    with pytest.raises(scanner.NotEnoughSpace) as caught:
        scanner.hash_files(result, disk_usage=lambda _: 10**9)
    assert caught.value.needed == 8 + scanner.FREE_SPACE_HEADROOM
    assert caught.value.free == 10**9


def test_enough_space_hashes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = cloud_scan(tmp_path, monkeypatch)
    hashes = scanner.hash_files(result, disk_usage=lambda _: 8 + scanner.FREE_SPACE_HEADROOM)
    assert len(hashes.hashed) == 3


def test_no_space_check_without_cloud_only_files(tmp_path: Path) -> None:
    write(tmp_path / "a.jpg")

    def never(path: Path) -> int:
        raise AssertionError("disk usage checked")

    scanner.check_free_space(scanner.scan(tmp_path), disk_usage=never)


def test_real_disk_usage_is_used_by_default(tmp_path: Path) -> None:
    assert scanner.free_bytes(tmp_path) > 0


def test_sha256(tmp_path: Path) -> None:
    write(tmp_path / "abc.txt", b"abc")
    hashes = scanner.hash_files(scanner.scan(tmp_path))
    assert [(h.file.rel_path, h.sha256) for h in hashes.hashed] == [("abc.txt", ABC_SHA256)]


def test_large_file_is_hashed_in_chunks(tmp_path: Path) -> None:
    import hashlib

    content = os.urandom(scanner.CHUNK_SIZE * 2 + 7)
    path = write(tmp_path / "big.bin", content)
    assert scanner.sha256_of(path) == hashlib.sha256(content).hexdigest()


def test_file_changed_while_reading(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write(tmp_path / "a.jpg", b"abc")
    result = scanner.scan(tmp_path)
    real = scanner.sha256_of

    def change_during_read(target: Path, stopped: object) -> str:
        digest = real(target)
        target.write_bytes(b"abcd")
        return digest

    monkeypatch.setattr(scanner, "sha256_of", change_during_read)
    hashes = scanner.hash_files(result)
    assert hashes.hashed == []
    assert [f.rel_path for f in hashes.changed] == ["a.jpg"]
    assert path.read_bytes() == b"abcd"


def test_file_gone_before_hashing(tmp_path: Path) -> None:
    write(tmp_path / "a.jpg")
    write(tmp_path / "b.jpg", b"abc")
    result = scanner.scan(tmp_path)
    # Swap a.jpg for a folder: the scan list is stale, reading it fails.
    (tmp_path / "a.jpg").unlink()  # test setup in tmp_path only
    (tmp_path / "a.jpg").mkdir()
    seen: list[str] = []
    hashes = scanner.hash_files(result, progress=lambda f: seen.append(f.rel_path))
    assert [p.rel_path for p in hashes.unreadable] == ["a.jpg"]
    assert [h.sha256 for h in hashes.hashed] == [ABC_SHA256]
    assert seen == ["a.jpg", "b.jpg"]


def test_hash_keeps_the_values_read_at_hashing_time(tmp_path: Path) -> None:
    path = write(tmp_path / "a.jpg", b"ab")
    result = scanner.scan(tmp_path)
    path.write_bytes(b"abc")  # edited between scan and hash
    os.utime(path, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    [hashed] = scanner.hash_files(result).hashed
    assert hashed.sha256 == ABC_SHA256
    assert (hashed.size, hashed.mtime_ns) == (3, 1_700_000_000_000_000_000)
    assert hashed.file.size == 2  # the scan's values stay as they were


@pytest.mark.parametrize("chosen", ["Photos Library.photoslibrary", "Old.aplibrary/Masters"])
def test_choosing_a_bundle_is_refused(tmp_path: Path, chosen: str) -> None:
    target = tmp_path / chosen
    write(target / "x.heic")
    with pytest.raises(scanner.ScanError, match="library bundle"):
        scanner.scan(target)


def test_icloud_stubs_are_skipped(tmp_path: Path) -> None:
    write(tmp_path / ".IMG_1.jpg.icloud")
    write(tmp_path / "IMG_2.jpg")
    result = scanner.scan(tmp_path)
    assert rel_paths(result) == ["IMG_2.jpg"]
    assert skipped(result) == {".IMG_1.jpg.icloud": scanner.SkipReason.ICLOUD_STUB}


def test_deep_folders_do_not_hit_the_recursion_limit(tmp_path: Path) -> None:
    folder = tmp_path
    for _ in range(60):
        folder = folder / "d"
    write(folder / "deep.jpg")
    depth = len(inspect.stack())
    previous = sys.getrecursionlimit()
    sys.setrecursionlimit(depth + 40)  # less than the 60 levels of folders
    try:
        result = scanner.scan(tmp_path)
    finally:
        sys.setrecursionlimit(previous)
    assert rel_paths(result) == ["d/" * 60 + "deep.jpg"]


def test_empty_files_are_not_duplicates(tmp_path: Path) -> None:
    write(tmp_path / "a.txt", b"")
    write(tmp_path / "b.txt", b"")
    assert scanner.hash_files(scanner.scan(tmp_path)).duplicates() == []


def test_names_that_clash_after_nfc(tmp_path: Path) -> None:
    nfc = unicodedata.normalize("NFC", "Café.jpg")
    nfd = unicodedata.normalize("NFD", "Café.jpg")
    write(tmp_path / nfc)
    try:
        write(tmp_path / nfd)
    except OSError:
        pytest.skip("this file system cannot hold both forms")
    if len(list(tmp_path.iterdir())) < 2:
        pytest.skip("this file system treats both forms as one name")
    result = scanner.scan(tmp_path)
    assert rel_paths(result) == [nfc]
    assert [p.reason for p in result.unreadable] == [
        "another file has the same name in a different Unicode form"
    ]


def test_ignore_rules_compare_nfc(tmp_path: Path) -> None:
    write(tmp_path / unicodedata.normalize("NFD", "Brouillé.tmp2"))
    result = scanner.scan(tmp_path, Rules((unicodedata.normalize("NFC", "brouillé.*"),)))
    assert result.files == []


@pytest.mark.skipif(sys.platform in ("win32", "darwin"), reason="needs non-UTF-8 file names")
def test_names_that_are_not_unicode(tmp_path: Path) -> None:
    write(tmp_path / "ok.jpg")
    try:
        (Path(os.fsdecode(bytes(tmp_path) + b"/bad-\xff.jpg"))).write_bytes(b"x")
    except OSError:
        pytest.skip("this file system refuses non-UTF-8 names")
    result = scanner.scan(tmp_path)
    assert rel_paths(result) == ["ok.jpg"]
    assert [p.reason for p in result.unreadable] == ["name is not valid Unicode"]


def test_duplicates_inside_the_folder(tmp_path: Path) -> None:
    write(tmp_path / "a.jpg", b"same")
    write(tmp_path / "copy" / "a.jpg", b"same")
    write(tmp_path / "other.jpg", b"other")
    groups = scanner.hash_files(scanner.scan(tmp_path)).duplicates()
    assert [[h.file.rel_path for h in group] for group in groups] == [["a.jpg", "copy/a.jpg"]]


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs POSIX permissions and a non-root user",
)
def test_unreadable_folder_does_not_stop_the_scan(tmp_path: Path) -> None:
    write(tmp_path / "a.jpg")
    locked = tmp_path / "locked"
    write(locked / "b.jpg")
    locked.chmod(0)
    try:
        result = scanner.scan(tmp_path)
    finally:
        locked.chmod(0o755)
    assert rel_paths(result) == ["a.jpg"]
    assert [p.rel_path for p in result.unreadable] == ["locked"]


def test_unreadable_subfolder_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Same as above, on every OS and as root: listing the subfolder fails."""
    write(tmp_path / "a.jpg")
    write(tmp_path / "locked" / "b.jpg")
    real = os.scandir

    def refuse(path: "os.PathLike[str] | str") -> "os._ScandirIterator[str]":
        if Path(path).name == "locked":
            raise PermissionError(13, "Permission denied")
        return real(path)

    monkeypatch.setattr(scanner.os, "scandir", refuse)
    result = scanner.scan(tmp_path)
    assert rel_paths(result) == ["a.jpg"]
    assert result.unreadable == [scanner.Problem("locked", "Permission denied", folder=True)]


def test_unreadable_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(path: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(scanner.os, "scandir", refuse)
    with pytest.raises(scanner.ScanError, match="Permission denied"):
        scanner.scan(tmp_path)


def test_entry_that_cannot_be_statted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(tmp_path / "a.jpg")
    write(tmp_path / "b.jpg")
    real = os.scandir

    class Broken:
        def __init__(self, entry: os.DirEntry[str]) -> None:
            self._entry = entry
            self.name = entry.name

        def stat(self, follow_symlinks: bool = True) -> os.stat_result:
            raise OSError(5, "Input/output error")

    class Listing:
        def __init__(self, path: str) -> None:
            self._it = real(path)

        def __enter__(self) -> list[object]:
            entries = list(self._it)
            return [Broken(e) if e.name == "b.jpg" else e for e in entries]

        def __exit__(self, *args: object) -> None:
            self._it.close()

    monkeypatch.setattr(scanner.os, "scandir", Listing)
    result = scanner.scan(tmp_path)
    assert rel_paths(result) == ["a.jpg"]
    assert result.unreadable == [scanner.Problem("b.jpg", "Input/output error")]


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need extra rights on Windows")
def test_file_swapped_for_a_link_is_not_read(tmp_path: Path) -> None:
    outside = write(tmp_path / "outside.jpg", b"secret")
    chosen = tmp_path / "chosen"
    path = write(chosen / "a.jpg")
    result = scanner.scan(chosen)
    path.unlink()  # test setup in tmp_path only
    path.symlink_to(outside)
    seen: list[str] = []
    hashes = scanner.hash_files(result, progress=lambda f: seen.append(f.rel_path))
    assert hashes.hashed == []
    assert hashes.unreadable == [scanner.Problem("a.jpg", "no longer a regular file")]
    assert seen == ["a.jpg"]


def test_file_deleted_before_hashing(tmp_path: Path) -> None:
    path = write(tmp_path / "a.jpg")
    result = scanner.scan(tmp_path)
    path.unlink()  # test setup in tmp_path only
    hashes = scanner.hash_files(result)
    assert [p.rel_path for p in hashes.unreadable] == ["a.jpg"]
    assert hashes.hashed == []


# Several files read at the same time


def _flag_cloud(result: scanner.ScanResult, prefix: str = "cloud") -> scanner.ScanResult:
    result.files = [
        replace(item, cloud_only=item.rel_path.startswith(prefix)) for item in result.files
    ]
    return result


def _many(tmp_path: Path, count: int, local: int = 0) -> scanner.ScanResult:
    for number in range(count):
        write(tmp_path / f"cloud-{number:02}.jpg", b"%d" % number)
    for number in range(local):
        write(tmp_path / f"disk-{number:02}.jpg", b"d%d" % number)
    return _flag_cloud(scanner.scan(tmp_path))


def _plenty(_: Path) -> int:
    return 10**12


def test_cloud_only_files_are_read_side_by_side(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = _many(tmp_path, scanner.CLOUD_READS)
    real = scanner.sha256_of
    # Passes only when all of them are being read at the same time.
    together = threading.Barrier(scanner.CLOUD_READS, timeout=20)

    def download(target: Path, stopped: object) -> str:
        together.wait()
        return real(target)

    monkeypatch.setattr(scanner, "sha256_of", download)
    hashes = scanner.hash_files(result, disk_usage=_plenty)
    assert len(hashes.hashed) == scanner.CLOUD_READS
    assert hashes.unreadable == []


def test_never_more_reads_at_once_than_the_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = _many(tmp_path, 40, local=12)
    real = scanner.sha256_of
    guard = threading.Lock()
    now = {"cloud": 0, "disk": 0}
    most = {"cloud": 0, "disk": 0}

    def count(target: Path, stopped: object) -> str:
        kind = target.name.split("-")[0]
        with guard:
            now[kind] += 1
            most[kind] = max(most[kind], now[kind])
        time.sleep(0.002)
        try:
            return real(target)
        finally:
            with guard:
                now[kind] -= 1

    monkeypatch.setattr(scanner, "sha256_of", count)
    assert len(scanner.hash_files(result, disk_usage=_plenty).hashed) == 52
    assert 1 < most["cloud"] <= scanner.CLOUD_READS
    assert most["disk"] == 1


def test_a_folder_uses_its_share_of_the_downloads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fewer while others are read beside it, and all of them again after that."""
    result = _many(tmp_path, 30, local=2)
    real = scanner.sha256_of
    guard = threading.Lock()
    share, now, read = 2, 0, 0
    most = {2: 0, scanner.CLOUD_READS: 0}
    monkeypatch.setattr(scanner, "SHARE_SECONDS", 0.001)

    def count(target: Path, stopped: object) -> str:
        nonlocal share, now, read
        if not target.name.startswith("cloud"):
            return real(target)
        with guard:
            now += 1
            read += 1
            most[share] = max(most[share], now)
        time.sleep(0.01)
        with guard:
            now -= 1
            if read >= 10:  # not ==: the next read can start before this one ends
                share = scanner.CLOUD_READS
        return real(target)

    monkeypatch.setattr(scanner, "sha256_of", count)
    hashes = scanner.hash_files(result, disk_usage=_plenty, cloud_reads=lambda: share)
    assert len(hashes.hashed) == 32
    assert most[2] <= 2 < most[scanner.CLOUD_READS] <= scanner.CLOUD_READS


def test_results_are_in_scan_order_whichever_is_read_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = _many(tmp_path, 8, local=3)
    real = scanner.sha256_of

    def last_first(target: Path, stopped: object) -> str:
        if target.name.startswith("cloud"):
            time.sleep(0.02 * (8 - int(target.stem.split("-")[1])))
        return real(target)

    monkeypatch.setattr(scanner, "sha256_of", last_first)
    seen: list[str] = []
    threads: set[int] = set()

    def progress(item: scanner.ScannedFile) -> None:
        seen.append(item.rel_path)
        threads.add(threading.get_ident())

    hashes = scanner.hash_files(result, progress=progress, disk_usage=_plenty)
    names = [item.rel_path for item in result.files]
    assert [item.file.rel_path for item in hashes.hashed] == names
    assert seen != names
    assert sorted(seen) == names
    assert threads == {threading.get_ident()}


def test_a_refused_download_is_tried_again_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = _many(tmp_path, 6)
    real = scanner.sha256_of
    calls: list[str] = []

    def busy(target: Path, stopped: object) -> str:
        calls.append(target.name)
        if target.name == "cloud-05.jpg" or calls.count(target.name) == 1:
            raise TimeoutError(60, "Operation timed out")
        return real(target)

    monkeypatch.setattr(scanner, "sha256_of", busy)
    seen: list[str] = []
    hashes = scanner.hash_files(
        result, progress=lambda item: seen.append(item.rel_path), disk_usage=_plenty
    )
    names = [item.rel_path for item in result.files]
    assert [item.file.rel_path for item in hashes.hashed] == names[:5]
    assert hashes.unreadable == [scanner.Problem("cloud-05.jpg", "Operation timed out")]
    assert calls[6:] == names  # one at a time, in order
    assert sorted(seen) == names  # each once, not again for its second try


def test_second_tries_end_when_every_download_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = _many(tmp_path, 12)
    calls: list[str] = []

    def offline(target: Path, stopped: object) -> str:
        calls.append(target.name)
        raise TimeoutError(60, "Operation timed out")

    monkeypatch.setattr(scanner, "sha256_of", offline)
    hashes = scanner.hash_files(result, disk_usage=_plenty)
    assert len(calls) == 12 + scanner.FAILED_RETRIES
    assert [problem.rel_path for problem in hashes.unreadable] == [
        item.rel_path for item in result.files
    ]


@pytest.mark.parametrize("stop_after", [9, 13])  # among the first reads, then the second tries
def test_stop_is_seen_while_every_download_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stop_after: int
) -> None:
    result = _many(tmp_path, 12)
    calls: list[str] = []

    def offline(target: Path, stopped: object) -> str:
        calls.append(target.name)
        time.sleep(0.01)
        raise TimeoutError(60, "Operation timed out")

    monkeypatch.setattr(scanner, "sha256_of", offline)
    with pytest.raises(scanner.ReadingStopped):
        scanner.hash_files(result, disk_usage=_plenty, stop=lambda: len(calls) >= stop_after)
    assert len(calls) <= stop_after + scanner.CLOUD_READS


def test_a_download_that_hangs_does_not_hold_up_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = _many(tmp_path, 2)
    reading, let_go = threading.Event(), threading.Event()

    def hangs(target: Path, stopped: object) -> str:
        reading.set()
        let_go.wait(30)
        raise scanner.ReadingStopped

    monkeypatch.setattr(scanner, "sha256_of", hangs)
    monkeypatch.setattr(scanner, "END_SECONDS", 0.05)
    since = time.monotonic()
    try:
        with pytest.raises(scanner.ReadingStopped):
            scanner.hash_files(result, disk_usage=_plenty, stop=reading.is_set)
        assert time.monotonic() - since < 10
    finally:
        let_go.set()


def test_stopping_ends_every_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = _many(tmp_path, 30)
    started: list[str] = []

    def endless(target: Path, stopped: threading.Event) -> str:
        started.append(target.name)
        if target.name == "cloud-00.jpg":
            return "0" * 64
        assert stopped.wait(20)
        raise scanner.ReadingStopped

    class Stop(Exception):
        pass

    def progress(_: scanner.ScannedFile) -> None:
        raise Stop

    monkeypatch.setattr(scanner, "sha256_of", endless)
    with pytest.raises(Stop):
        scanner.hash_files(result, progress=progress, disk_usage=_plenty)
    assert len(started) <= scanner.CLOUD_READS + 1
    assert not [t for t in threading.enumerate() if t.name == "icedepot-read"]


def test_a_read_that_was_stopped_gives_no_hash(tmp_path: Path) -> None:
    path = write(tmp_path / "a.jpg", b"abc")
    stopped = threading.Event()
    assert scanner.sha256_of(path, stopped) == ABC_SHA256
    stopped.set()
    with pytest.raises(scanner.ReadingStopped):
        scanner.sha256_of(path, stopped)


def test_an_unexpected_error_in_a_read_is_not_hidden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = _many(tmp_path, 3)

    def broken(target: Path, stopped: object) -> str:
        raise RuntimeError("a bug")

    monkeypatch.setattr(scanner, "sha256_of", broken)
    with pytest.raises(RuntimeError, match="a bug"):
        scanner.hash_files(result, disk_usage=_plenty)


# Windows: files in use and long paths


def _in_use() -> OSError:
    error = PermissionError(13, "Permission denied")
    error.winerror = 32  # type: ignore[attr-defined]
    return error


def test_file_in_use_is_tried_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(tmp_path / "a.jpg", b"abc")
    result = scanner.scan(tmp_path)
    real = scanner.sha256_of
    calls: list[Path] = []

    def busy_once(target: Path, stopped: object) -> str:
        calls.append(target)
        if len(calls) == 1:
            raise _in_use()
        return real(target)

    waits: list[float] = []
    monkeypatch.setattr(scanner, "sha256_of", busy_once)
    hashes = scanner.hash_files(result, wait=waits.append)
    assert [h.sha256 for h in hashes.hashed] == [ABC_SHA256]
    assert waits == [scanner.READ_RETRY_SECONDS]
    assert hashes.unreadable == []


def test_file_kept_in_use_is_reported_in_plain_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(tmp_path / "a.jpg", b"abc")
    write(tmp_path / "b.jpg", b"abc")
    result = scanner.scan(tmp_path)
    real = scanner.sha256_of

    def a_always_busy(target: Path, stopped: object) -> str:
        if target.name == "a.jpg":
            raise _in_use()
        return real(target)

    waits: list[float] = []
    monkeypatch.setattr(scanner, "sha256_of", a_always_busy)
    hashes = scanner.hash_files(result, wait=waits.append)
    assert [(p.rel_path, p.reason) for p in hashes.unreadable] == [
        ("a.jpg", scanner.local_paths.IN_USE)
    ]
    assert len(waits) == scanner.READ_TRIES - 1
    assert [h.file.rel_path for h in hashes.hashed] == ["b.jpg"]


def test_other_read_errors_are_not_tried_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(tmp_path / "a.jpg", b"abc")
    result = scanner.scan(tmp_path)

    def denied(target: Path, stopped: object) -> str:
        raise PermissionError(13, "Permission denied")

    waits: list[float] = []
    monkeypatch.setattr(scanner, "sha256_of", denied)
    hashes = scanner.hash_files(result, wait=waits.append)
    assert [p.reason for p in hashes.unreadable] == ["Permission denied"]
    assert waits == []


def test_scanned_paths_have_no_long_path_prefix(tmp_path: Path) -> None:
    write(tmp_path / "sub" / "a.jpg")
    result = scanner.scan(tmp_path)
    assert [f.path for f in result.files] == [tmp_path / "sub" / "a.jpg"]


@pytest.mark.skipif(sys.platform != "win32", reason="real long paths: Windows only")
def test_long_paths_are_scanned_and_hashed_on_windows(tmp_path: Path) -> None:
    deep = tmp_path.joinpath(*["a folder with a long name"] * 12)
    assert len(str(deep)) > 260
    scanner.local_paths.long_path(deep).mkdir(parents=True)
    scanner.local_paths.long_path(deep / "a.jpg").write_bytes(b"abc")
    result = scanner.scan(tmp_path)
    assert result.unreadable == []
    assert [f.path for f in result.files] == [deep / "a.jpg"]
    assert not str(result.files[0].path).startswith("\\\\?\\")
    hashes = scanner.hash_files(result)
    assert [h.sha256 for h in hashes.hashed] == [ABC_SHA256]


# --- Chosen files -------------------------------------------------------------------


def test_choose_a_folder_or_files(tmp_path: Path) -> None:
    write(tmp_path / "a.jpg", b"a")
    write(tmp_path / "b.jpg", b"b")
    write(tmp_path / "trip" / "c.jpg", b"c")
    assert scanner.choose([tmp_path]) == scanner.Target(tmp_path)
    both = scanner.choose([tmp_path / "b.jpg", tmp_path / "a.jpg", tmp_path / "b.jpg"])
    assert both == scanner.Target(tmp_path, ("b.jpg", "a.jpg"))
    for paths, words in (
        ([], "Choose a folder"),
        ([tmp_path / "a.jpg", tmp_path / "trip"], "is a folder"),
        ([tmp_path / "a.jpg", tmp_path / "gone.jpg"], "does not exist"),
        ([tmp_path / "a.jpg", tmp_path / "trip" / "c.jpg"], "different folders"),
    ):
        with pytest.raises(scanner.ScanError, match=words):
            scanner.choose(paths)


def test_name_on_disk_in_another_form() -> None:
    names = ["Cafe\u0301.jpg", "IMG_1.JPG", "x.txt", "X.txt"]
    assert scanner._name_on_disk(names, "Caf\u00e9.jpg") == "Caf\u00e9.jpg"
    assert scanner._name_on_disk(names, "img_1.jpg") == "IMG_1.JPG"
    assert scanner._name_on_disk(names, "x.txt") == "x.txt"
    assert scanner._name_on_disk(["x.txt", "X.txt"], "x.TXT") is None


def test_scan_of_chosen_files_only(tmp_path: Path) -> None:
    for name in ("a.jpg", "b.jpg", "x.tmp", "d.gdoc"):
        write(tmp_path / name, b"a")
    write(tmp_path / "trip" / "a.jpg", b"c")
    result = scanner.scan(tmp_path, names=["a.jpg", "x.tmp", "d.gdoc", "gone.jpg", "trip"])
    assert result.chosen_only
    assert [item.rel_path for item in result.files] == ["a.jpg"]
    assert result.ignored == ["x.tmp"]
    assert [item.rel_path for item in result.skipped] == ["d.gdoc"]
    assert [item.rel_path for item in result.unreadable] == ["gone.jpg", "trip"]
    assert not scanner.scan(tmp_path).chosen_only


def test_a_file_with_an_impossible_date_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its time does not fit in the catalog. The others are read."""
    write(tmp_path / "a.jpg", b"a")
    write(tmp_path / "late.jpg", b"late")
    # Not every disk can hold such a date, so the limit is moved instead.
    os.utime(tmp_path / "a.jpg", (1_000_000_000, 1_000_000_000))
    monkeypatch.setattr(scanner, "DATE_LIMIT_NS", 1_500_000_000 * 10**9)
    found = scanner.scan(tmp_path)
    assert [item.rel_path for item in found.files] == ["a.jpg"]
    assert [(item.rel_path, item.reason) for item in found.unreadable] == [
        ("late.jpg", "its modified time is not a real date")
    ]
    [done] = scanner.hash_files(found).hashed
    assert done.ctime_ns == 0  # changed just now, after the limit


@pytest.mark.skipif(sys.platform == "win32", reason="needs a link")
def test_a_link_to_itself_is_not_a_folder(tmp_path: Path) -> None:
    loop = tmp_path / "loop"
    loop.symlink_to(loop)
    with pytest.raises(scanner.ScanError, match="is not a folder, or does not exist"):
        scanner.scan(loop)


def test_rules_of_the_user(tmp_path: Path) -> None:
    write(tmp_path / "a.jpg", b"0123456789")
    write(tmp_path / "trip" / "film.mov", b"01234")
    write(tmp_path / "trip" / "Notes.BAK", b"01234567")
    write(tmp_path / "tiny.txt", b"1")
    write(tmp_path / ".DS_Store", b"1")
    rules = Rules(("*.bak",), ("video",), smaller_than=2)
    result = scanner.scan(tmp_path, rules)
    assert [item.rel_path for item in result.files] == ["a.jpg"]
    assert result.ignored == [".DS_Store"]
    assert {item.file.rel_path: item.why for item in result.ruled_out} == {
        "tiny.txt": "smaller than 2 bytes",
        "trip/film.mov": "a video",
        "trip/Notes.BAK": "its name matches *.bak",
    }
    assert result.ruled_out_bytes == 14
    assert result.rules == rules
