# SPDX-License-Identifier: Apache-2.0
"""The saved reviews and what a job does with them: specs/archive-reviews."""

from __future__ import annotations

import os
import sqlite3
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from icedepot.core import archive_job, media, reviews, scanner
from tests import fakes

Phase = archive_job.Phase


def hashed(rel_path: str, size: int = 3, sha256: str = "a" * 64) -> scanner.HashedFile:
    file = scanner.ScannedFile(rel_path, Path("/x") / rel_path, size, 5)
    return scanner.HashedFile(file, sha256, size, 5)


# --- The store ----------------------------------------------------------------------


def test_a_review_comes_back(tmp_path: Path) -> None:
    whole = reviews.Request(tmp_path / "été")
    some = reviews.Request(
        tmp_path, "Trips", ("a.jpg", "b\nc.jpg"), media.Previews(photo_size=1024, clips=False)
    )
    with reviews.open_store() as store:
        first, second = store.add(whole), store.add(some)
        store.keep(first, [hashed("a.jpg"), hashed("trip/b.jpg", 4)])
        store.keep(first, [hashed("a.jpg", 9)])  # read again: the last one counts
    with reviews.open_store() as store:
        assert store.reviews() == {first: whole, second: some}
        assert store.known(first) == {
            "a.jpg": reviews.Known(9, 5, "a" * 64),
            "trip/b.jpg": reviews.Known(4, 5, "a" * 64),
        }
        assert store.known(second) == {}


def test_a_removed_review_is_forgotten(tmp_path: Path) -> None:
    with reviews.open_store() as store:
        number = store.add(reviews.Request(tmp_path))
        store.keep(number, [hashed("a.jpg")])
        store.remove(number)
        store.keep(number, [hashed("b.jpg")])  # a file read just after it was removed
        assert store.reviews() == {}
        assert store.known(number) == {}
        assert store.add(reviews.Request(tmp_path)) != number  # numbers are not used again


def test_a_store_that_cannot_be_used() -> None:
    path = reviews.store_path()
    with reviews.open_store():
        pass
    with sqlite3.connect(path) as raw:
        raw.execute("PRAGMA user_version = 99")
    raw.close()
    with pytest.raises(reviews.ReviewError, match="newer IceDepot"):
        reviews.open_store()
    path.write_bytes(b"not a database, but long enough to be looked at" * 40)
    with pytest.raises(reviews.ReviewError, match="cannot be opened"):
        reviews.open_store()


def test_saved_text_that_is_not_a_review(tmp_path: Path) -> None:
    with reviews.open_store() as store:
        store.add(reviews.Request(tmp_path))
        store._db.execute("UPDATE reviews SET previews = '{\"other\": 1}'")
        good = store.add(reviews.Request(tmp_path / "good"))
        assert list(store.reviews()) == [good]
        assert store.drop_damaged() == [str(tmp_path)]
        assert store.drop_damaged() == []
        assert list(store.reviews()) == [good]


# --- A job that goes on -------------------------------------------------------------


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    root = tmp_path / "2019"
    root.mkdir()
    for name in ("a.jpg", "b.jpg", "c.txt"):
        (root / name).write_bytes(name.encode())
    return root


@pytest.fixture
def read(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The names of the files read, in order."""
    names: list[str] = []
    original = scanner.hash_files

    def watch(listing: scanner.ScanResult, **kwargs: Any) -> scanner.HashResult:
        names.extend(item.rel_path for item in listing.files)
        return original(listing, **kwargs)

    monkeypatch.setattr(archive_job.scanner, "hash_files", watch)
    return names


def reviewed(folder: Path) -> archive_job.ArchiveJob:
    job = archive_job.ArchiveJob(folder)
    job.prepare(fakes.overview())
    assert job.view().phase is Phase.PLANNED
    return job


def test_files_read_before_are_not_read_again(folder: Path, read: list[str]) -> None:
    kept: list[scanner.HashedFile] = []
    first = archive_job.ArchiveJob(folder)
    first.keep = lambda items: kept.extend(items) or True
    first.prepare(fakes.overview())
    assert sorted(item.file.rel_path for item in kept) == ["a.jpg", "b.jpg", "c.txt"]

    read.clear()
    (folder / "b.jpg").write_bytes(b"another size")
    second = archive_job.ArchiveJob(folder)
    second.known = {item.file.rel_path: reviews.Known.of(item) for item in kept}
    second.prepare(fakes.overview())
    assert read == ["b.jpg"]
    found = second.view()
    assert (found.hashed, found.to_hash) == (3, 3)
    assert found.hashed_bytes == found.to_hash_bytes
    assert found.hashes is not None
    assert [item.file.rel_path for item in found.hashes.hashed] == ["a.jpg", "b.jpg", "c.txt"]


def test_what_was_read_is_kept_when_a_review_is_stopped(
    folder: Path, read: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(archive_job, "KEEP_FILES", 1)
    kept: list[scanner.HashedFile] = []
    job = archive_job.ArchiveJob(folder)

    def keep(items: list[scanner.HashedFile]) -> bool:
        kept.extend(items)
        job.stop()
        return True

    job.keep = keep
    job.prepare(fakes.overview())
    assert job.view().phase is Phase.STOPPED
    assert 1 <= len(kept) < 3

    read.clear()
    again = archive_job.ArchiveJob(folder)
    again.known = {item.file.rel_path: reviews.Known.of(item) for item in kept}
    again.prepare(fakes.overview())
    assert again.view().phase is Phase.PLANNED
    assert len(read) == 3 - len(kept)


def test_check_again_with_nothing_changed(folder: Path, read: list[str]) -> None:
    job = reviewed(folder)
    shown = job.view().shown
    read.clear()
    assert job.check_again(fakes.overview())
    assert read == []
    assert job.view().shown == shown
    assert not job.view().changed
    assert not job.view().checking_again


@pytest.mark.parametrize("change", ["changed", "added", "removed"])
def test_check_again_with_a_change(folder: Path, change: str) -> None:
    job = reviewed(folder)
    shown = job.view().shown
    if change == "changed":
        (folder / "a.jpg").write_bytes(b"something else")
    elif change == "added":
        (folder / "d.jpg").write_bytes(b"new")
    else:
        (folder / "a.jpg").unlink()
    assert not job.check_again(fakes.overview())
    found = job.view()
    assert found.phase is Phase.PLANNED
    assert found.changed == "1 file was changed, added or removed since the review."
    assert found.shown != shown
    # The person looks at the new plan, which is then the one that counts.
    assert job.check_again(fakes.overview())


def test_what_cannot_be_kept_is_given_again(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(archive_job, "KEEP_FILES", 1)
    kept: list[str] = []
    seen: list[bool] = []
    job = archive_job.ArchiveJob(folder)

    def keep(items: list[scanner.HashedFile]) -> bool:
        seen.append(job.view().unsaved)
        if len(seen) == 1:  # the disk is full for a moment
            return False
        kept.extend(item.file.rel_path for item in items)
        return True

    job.keep = keep
    job.prepare(fakes.overview())
    assert sorted(kept) == ["a.jpg", "b.jpg", "c.txt"]
    assert seen[:2] == [False, True] and not job.view().unsaved


@pytest.mark.skipif(sys.platform == "win32", reason="Windows does not keep this time")
def test_other_content_with_the_same_size_and_date_is_read_again(
    folder: Path, read: list[str]
) -> None:
    job = reviewed(folder)
    before = (folder / "a.jpg").stat()
    time.sleep(0.02)  # more than one tick of the file system's clock
    (folder / "a.jpg").write_bytes(b"other")
    os.utime(folder / "a.jpg", ns=(before.st_atime_ns, before.st_mtime_ns))
    read.clear()
    assert not job.check_again(fakes.overview())
    assert read == ["a.jpg"]
    assert "1 file was changed" in job.view().changed


def test_a_file_moved_to_the_cloud_is_not_downloaded_again() -> None:
    def seen(cloud_only: bool, ctime_ns: int) -> scanner.ScannedFile:
        return scanner.ScannedFile("a.jpg", Path("/x/a.jpg"), 3, 5, cloud_only, ctime_ns)

    known = reviews.Known(3, 5, "a" * 64, 7)
    assert known.fits(seen(False, 7))
    assert not known.fits(seen(False, 8))
    assert known.fits(seen(True, 8))


def test_no_upload_without_room_for_its_downloads(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    free = [10**12]
    job = archive_job.ArchiveJob(folder, disk_usage=lambda _: free[0])
    monkeypatch.setattr(scanner, "is_cloud_only", lambda st: True)
    job.prepare(fakes.overview())
    free[0] = 100
    assert not job.check_again(fakes.overview())
    found = job.view()
    assert found.phase is Phase.FAILED and found.can_upload
    assert "Not enough free space" in found.error and "Nothing was uploaded." in found.error
    assert job.to_download() == 0
    free[0] = 10**12
    assert job.check_again(fakes.overview())
    assert job.to_download() > 0  # until the upload ends


def test_two_folders_that_start_at_once_never_take_the_same_room(tmp_path: Path) -> None:
    def cloud(root: Path) -> scanner.ScanResult:
        item = scanner.ScannedFile("a.jpg", root / "a.jpg", 5 * 10**9, 5, cloud_only=True)
        return scanner.ScanResult(root, [item])

    def room(_: Path) -> int:
        return 8 * 10**9  # enough for one of them

    def asked_slowly(other: archive_job.ArchiveJob) -> int:
        needed = other.to_download()
        time.sleep(0.1)  # time for the other thread to ask too, were it let in
        return needed

    jobs = [archive_job.ArchiveJob(tmp_path / name, disk_usage=room) for name in "ab"]
    jobs[0].others_download = lambda _: asked_slowly(jobs[1])
    jobs[1].others_download = lambda _: asked_slowly(jobs[0])
    refused: list[archive_job.ArchiveJob] = []

    def start(job: archive_job.ArchiveJob) -> None:
        try:
            job._take_room(cloud(tmp_path))
        except scanner.NotEnoughSpace:
            refused.append(job)

    threads = [threading.Thread(target=start, args=(job,)) for job in jobs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    [second] = refused  # one, and not both
    assert sorted(job.to_download() for job in jobs) == [0, 5 * 10**9]
    assert second.to_download() == 0
    [first] = [job for job in jobs if job is not second]
    assert first.disk == os.stat(tmp_path).st_dev  # what the other folders compare with


def test_a_review_downloads_no_more_files_at_once_than_its_share(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for number in range(12):
        (folder / f"cloud{number}.jpg").write_bytes(b"%d" % number)
    guard, now, most = threading.Lock(), 0, 0
    real = scanner.sha256_of

    def count(path: Path, stopped: threading.Event | None = None) -> str:
        nonlocal now, most
        with guard:
            now += 1
            most = max(most, now)
        time.sleep(0.01)
        with guard:
            now -= 1
        return real(path, stopped)

    monkeypatch.setattr(scanner, "sha256_of", count)
    monkeypatch.setattr(scanner, "is_cloud_only", lambda _: True)
    monkeypatch.setattr(scanner, "SHARE_SECONDS", 0.001)
    job = archive_job.ArchiveJob(folder)
    job.cloud_reads = lambda: 2
    job.prepare(fakes.overview())
    assert job.view().phase is archive_job.Phase.PLANNED
    assert most == 2


def test_a_new_date_alone_is_not_a_change(folder: Path, read: list[str]) -> None:
    job = reviewed(folder)
    read.clear()
    os.utime(folder / "a.jpg", (1_000_000_000, 1_000_000_000))
    assert job.check_again(fakes.overview())
    assert read == ["a.jpg"]


def test_check_again_when_the_folder_is_gone(folder: Path, tmp_path: Path) -> None:
    job = reviewed(folder)
    folder.rename(tmp_path / "moved")
    assert not job.check_again(fakes.overview())
    assert job.view().phase is Phase.FAILED


def test_a_drive_that_does_not_answer_holds_up_no_other_folder(tmp_path: Path) -> None:
    item = scanner.ScannedFile("a.jpg", tmp_path / "a.jpg", 5, 5, cloud_only=True)
    listing = scanner.ScanResult(tmp_path, [item])
    asked, answer = threading.Event(), threading.Event()

    def dead(_: Path) -> int:
        asked.set()
        answer.wait(20)
        return 10**12

    stuck = archive_job.ArchiveJob(tmp_path, disk_usage=dead)
    waiting = threading.Thread(target=stuck._take_room, args=(listing,))
    waiting.start()
    assert asked.wait(20)
    other = archive_job.ArchiveJob(tmp_path, disk_usage=lambda _: 10**12)
    other._take_room(listing)
    assert other.to_download() == 5 and stuck.to_download() == 0
    answer.set()
    waiting.join(20)
