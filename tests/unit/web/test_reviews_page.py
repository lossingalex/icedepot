# SPDX-License-Identifier: Apache-2.0
"""The list of folders under review: specs/archive-reviews.

The work is held until a test lets it run, on moto and temporary folders.
"""

from __future__ import annotations

import queue
import re
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import boto3
import pytest

from icedepot.core import archive_job, auth, awake, catalog, config, marker, reviews, rules, storage
from icedepot.web import review_list
from icedepot.web import runner as web_runner
from tests import fakes
from tests.s3_checksums import BUCKET
from tests.unit.web.test_archive_page import (
    Held,
    Overview,
    Page,
    data_keys,
    new_job,
    ready,
    session,
    write,
)

Phase = archive_job.Phase
__all__ = ["session"]


@pytest.fixture
def folders(tmp_path: Path) -> list[Path]:
    """Three folders with one file each, all different."""
    found = [tmp_path / name for name in ("one", "two", "three")]
    for root in found:
        write(root / f"{root.name}.jpg", root.name.encode())
    return found


def add(page: Page, *found: Path) -> None:
    for folder in found:
        response = page.post("/archive/plan", folder=str(folder))
        assert response.headers["location"] == "/archive"


def phases(page: Page) -> dict[str, Phase]:
    return {r.request.folder.name: r.job.view().phase for r in page.runner.reviews()}


def about(page: Page, name: str) -> dict[str, str]:
    """What the forms of the list send for the folder ``name``."""
    [review] = [r for r in page.runner.reviews() if r.request.folder.name == name]
    return {"id": str(review.id), "shown": review.job.view().shown, "from": "list"}


def saved() -> list[str]:
    with reviews.open_store() as store:
        return [request.folder.name for request in store.reviews().values()]


# --- Adding and reading -------------------------------------------------------------


def test_folders_are_added_while_others_are_read(
    folders: list[Path], session: boto3.Session
) -> None:
    held = Held()
    page = Page(ready(session), start=held)
    assert "Your list" not in page.text("/archive")
    add(page, *folders)
    assert len(held.work) == 3  # side by side, each in its own thread
    assert list(phases(page).values()) == [Phase.WAITING] * 3
    html = page.get("/archive").text
    assert "Add another folder" in html
    assert 'hx-get="/archive/list?mark=' in html
    assert 'http-equiv="refresh"' not in html  # it would wipe what is typed in the form
    held.run()
    assert list(phases(page).values()) == [Phase.PLANNED] * 3
    text = page.text("/archive")
    assert text.count("Reviewed") == 3
    assert "1 file to upload, 3 bytes" in text
    assert text.count("Archive for under $0.01") == 3
    assert "Remove one from the list" in text
    assert "htmx" not in page.get("/archive").text  # nothing moves any more
    assert data_keys(session) == []


class Reads:
    """Real reading threads, where each folder waits with its first file until it may go on."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.begun: queue.SimpleQueue[str] = queue.SimpleQueue()
        self.go: dict[str, threading.Event] = {}
        original = archive_job.scanner.sha256_of

        def wait_first(path: Path, *given: Any) -> str:
            name = path.parent.name
            self.begun.put(name)
            assert self.go.setdefault(name, threading.Event()).wait(20)
            return original(path, *given)

        monkeypatch.setattr(archive_job.scanner, "sha256_of", wait_first)

    def seen(self, count: int) -> set[str]:
        return {self.begun.get(timeout=20) for _ in range(count)}

    def let(self, *names: str) -> None:
        for name in names:
            self.go.setdefault(name, threading.Event()).set()


def test_folders_are_read_side_by_side_and_uploaded_in_turn(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = ["a", "b", "c", "d", "e"]
    for name in names:
        write(tmp_path / name / f"{name}.jpg", name.encode())
    reads = Reads(monkeypatch)
    page = Page(ready(session), start=web_runner.start_thread)
    add(page, *(tmp_path / name for name in names))
    assert reads.seen(web_runner.READERS) == {"a", "b", "c", "d"}  # all at the same time
    assert phases(page)["e"] is Phase.WAITING
    assert "Waits for its turn to be read" in page.text("/archive")

    reads.let("c")  # the last one takes the place of the first that is done
    assert reads.seen(1) == {"e"}
    assert page.text("/archive").count("Archive for under $0.01") == 1  # and c can be answered
    assert data_keys(session) == []
    page.post("/archive/upload", **about(page, "c"))
    reads.let(*names)
    assert page.runner.wait(20)
    assert data_keys(session) == ["data/c/c.jpg"]  # the others wait for their answer
    assert phases(page) == {name: Phase.PLANNED for name in names} | {"c": Phase.DONE}


def test_one_of_the_folders_being_read_is_stopped_or_removed(
    folders: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    for root in folders:
        write(root / "z.jpg", b"z")  # not read before the first one is done
    reads = Reads(monkeypatch)
    page = Page(fakes.overview(), start=web_runner.start_thread)
    add(page, *folders)
    assert reads.seen(3) == {"one", "two", "three"}
    page.post("/archive/stop", id="1")
    page.post("/archive/remove", id="2")
    reads.let("one", "two", "three")
    assert page.runner.wait(20)
    assert phases(page) == {"one": Phase.STOPPED, "three": Phase.PLANNED}
    assert saved() == ["one", "three"]
    with reviews.open_store() as store:
        assert store.stopped() == {1}


def test_the_end_of_the_app_stops_every_folder_being_read(
    folders: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    for root in folders:
        write(root / "z.jpg", b"z")
    reads = Reads(monkeypatch)
    page = Page(fakes.overview(), start=web_runner.start_thread)
    add(page, *folders)
    reads.seen(3)
    page.runner.stop()
    reads.let("one", "two", "three")
    assert page.runner.wait(20)
    assert set(phases(page).values()) == {Phase.STOPPED}
    with reviews.open_store() as store:
        assert store.stopped() == set()  # they go on by themselves at the next start


def test_one_thread_at_a_time_writes_the_saved_list(
    folders: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """SQLite's own waiting is no queue: one of several writers could lose for seconds."""
    guard, now, most = threading.Lock(), 0, 0
    original = reviews.open_store

    @contextmanager
    def watched() -> Iterator[reviews.Store]:
        nonlocal now, most
        with guard:
            now += 1
            most = max(most, now)
        time.sleep(0.01)
        with original() as store:
            yield store
        with guard:
            now -= 1

    runner = web_runner.ArchiveRunner(fakes.overview(), new_job=new_job, open_store=watched)  # type: ignore[arg-type]
    for folder in folders:
        runner.plan(folder, None)
    assert runner.wait(20)
    assert most == 1
    assert {review.job.view().phase for review in runner.reviews()} == {Phase.PLANNED}


def test_a_folder_whose_upload_ends_at_this_moment_is_not_listed_twice(
    folders: list[Path], session: boto3.Session
) -> None:
    page = Page(ready(session))
    add(page, folders[0])
    page.post("/archive/upload", **about(page, "one"))
    page.runner._uploading = 1  # the thread has not put it down yet
    add(page, folders[0])
    assert [review.id for review in page.runner.reviews()] == [1]
    page.runner._uploading = None
    add(page, folders[0])
    assert [review.id for review in page.runner.reviews()] == [2]


def test_the_first_folder_of_the_list_gets_the_room(
    folders: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also when it takes longer to list, as a big one does."""
    gb = 10**9
    monkeypatch.setattr(archive_job.scanner, "is_cloud_only", lambda st: True)
    monkeypatch.setattr(archive_job.scanner, "free_bytes", lambda path: gb + 6)  # for one
    original = archive_job.scanner.scan
    listed, begun = threading.Event(), threading.Event()

    def slow_first(folder: Path, *given: Any, **more: Any) -> Any:
        if folder.name == "one":
            begun.set()
            assert listed.wait(20)
        return original(folder, *given, **more)

    monkeypatch.setattr(archive_job.scanner, "scan", slow_first)
    page = Page(fakes.overview(), start=web_runner.start_thread)
    write(folders[0] / "one.jpg", b"123456")
    add(page, folders[0], folders[1])
    assert begun.wait(20)
    time.sleep(0.2)
    second = page.runner.reviews()[1].job
    assert second.view().running and not second.room_asked  # it waits for the first
    listed.set()
    assert page.runner.wait(20)
    assert phases(page)["one"] is Phase.PLANNED

    # A folder that waits can be stopped, and one that never asks is not waited for long.
    begun.clear()
    listed.clear()
    page.post("/archive/again", id="1")
    assert begun.wait(20)
    monkeypatch.setattr(web_runner, "ROOM_WAIT_S", 0.05)
    write(folders[1] / "a.jpg", b"new")  # something to read, or it asks for no room
    page.post("/archive/again", id="2")
    until = time.monotonic() + 10
    while page.runner.reviews()[1].job.view().running and time.monotonic() < until:
        time.sleep(0.01)
    assert not page.runner.reviews()[1].job.view().running
    monkeypatch.setattr(web_runner, "ROOM_WAIT_S", 60.0)
    write(folders[1] / "a.jpg", b"a")
    page.post("/archive/again", id="2")
    page.post("/archive/stop", id="2")
    while phases(page)["two"] is not Phase.STOPPED and time.monotonic() < until:
        time.sleep(0.01)
    assert phases(page)["two"] is Phase.STOPPED
    listed.set()
    assert page.runner.wait(20)


def test_a_folder_waits_for_the_room_of_the_one_before_it_not_for_its_end(
    folders: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(archive_job.scanner, "is_cloud_only", lambda st: True)
    original = archive_job.scanner.sha256_of
    go_on = threading.Event()

    def slow_first(path: Path, stopped: threading.Event | None = None) -> str:
        if path.parent.name == "one":
            assert go_on.wait(20)
        return original(path, stopped)

    monkeypatch.setattr(archive_job.scanner, "sha256_of", slow_first)
    page = Page(fakes.overview(), start=web_runner.start_thread)
    add(page, folders[0], folders[1])
    until = time.monotonic() + 10
    while phases(page)["two"] is not Phase.PLANNED and time.monotonic() < until:
        time.sleep(0.01)
    found = phases(page)
    go_on.set()
    assert found["one"] is Phase.HASHING and found["two"] is Phase.PLANNED
    assert page.runner.wait(20)


def test_a_folder_stopped_while_it_waits_for_its_room_begins_no_download(
    folders: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(archive_job.scanner, "is_cloud_only", lambda st: True)
    scan, read_file = archive_job.scanner.scan, archive_job.scanner.sha256_of
    listed = threading.Event()
    read: list[str] = []

    def slow_first(folder: Path, *given: Any, **more: Any) -> Any:
        if folder.name == "one":
            assert listed.wait(20)
        return scan(folder, *given, **more)

    def noted(path: Path, stopped: threading.Event | None = None) -> str:
        read.append(path.parent.name)
        return read_file(path, stopped)

    monkeypatch.setattr(archive_job.scanner, "scan", slow_first)
    monkeypatch.setattr(archive_job.scanner, "sha256_of", noted)
    page = Page(fakes.overview(), start=web_runner.start_thread)
    add(page, folders[0], folders[1])
    second = page.runner.reviews()[1]
    until = time.monotonic() + 10
    while not second.job.view().to_hash and time.monotonic() < until:
        time.sleep(0.01)
    time.sleep(0.1)  # it was listed, and waits for the room of the first
    page.post("/archive/stop", id="2")
    while second.job.view().running and time.monotonic() < until:
        time.sleep(0.01)
    assert second.job.view().phase is Phase.STOPPED
    assert read == []
    listed.set()
    assert page.runner.wait(20)


def test_a_review_waits_for_the_sync_of_another_one(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    guard, now, order = threading.Lock(), [0], []

    def sync_first(self: archive_job.ArchiveJob, *_: Any) -> None:
        with guard:
            now[0] += 1
            order.append(now[0])
        time.sleep(0.05)
        with guard:
            now[0] -= 1

    monkeypatch.setattr(archive_job.ArchiveJob, "_sync_first", sync_first)
    page = Page(ready(session), start=web_runner.start_thread)
    add(page, *folders)
    assert page.runner.wait(20)
    assert order == [1, 1, 1]  # each one synced, and never two at once


def test_a_review_that_waits_for_a_sync_can_be_stopped(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, go_on = threading.Event(), threading.Event()

    def sync_first(self: archive_job.ArchiveJob, *_: Any) -> None:
        started.set()
        assert go_on.wait(20)

    monkeypatch.setattr(archive_job.ArchiveJob, "_sync_first", sync_first)
    page = Page(ready(session), start=web_runner.start_thread)
    add(page, folders[0])
    assert started.wait(20)
    add(page, folders[1])
    second = page.runner.reviews()[1]
    until = time.monotonic() + 10
    while not second.job.view().hashed and time.monotonic() < until:
        time.sleep(0.01)
    time.sleep(0.1)  # it was read, and waits for the sync of the first
    assert second.job.view().running
    page.runner.stop(second.id)
    while second.job.view().running and time.monotonic() < until:
        time.sleep(0.01)
    ended = not second.job.view().running  # while the first still syncs
    go_on.set()
    assert ended
    assert page.runner.wait(20)


def test_the_list_is_sent_again_only_when_it_changed(folders: list[Path]) -> None:
    held = Held()
    page = Page(fakes.overview(), start=held)
    add(page, folders[0])
    [mark] = re.findall(r"mark=(\w+)", page.get("/archive").text)
    same = page.get(f"/archive/list?mark={mark}")
    assert same.text == "" and same.headers["hx-reswap"] == "none"
    held.run()
    changed = page.get(f"/archive/list?mark={mark}")
    assert changed.text.lstrip().startswith('<div id="reviews"')
    assert "every 2s" not in changed.text
    assert "Reviewed" in changed.text and 'id="run-pill"' in changed.text


def test_the_same_folder_is_not_added_twice(folders: list[Path]) -> None:
    page = Page(fakes.overview())
    add(page, folders[0])
    write(folders[0] / "new.jpg", b"new")
    add(page, folders[0])
    [review] = page.runner.reviews()
    scan = review.job.view().scan
    assert scan is not None and len(scan.files) == 2  # it was looked at again
    assert saved() == ["one"]


def test_two_presses_at_once_add_one_folder(folders: list[Path]) -> None:
    runner = web_runner.ArchiveRunner(fakes.overview(), start=Held(), new_job=new_job)
    both = threading.Barrier(2)

    def press() -> None:
        both.wait()
        runner.plan(folders[0], None)

    presses = [threading.Thread(target=press) for _ in range(2)]
    for one in presses:
        one.start()
    for one in presses:
        one.join()
    assert len(runner.reviews()) == 1 and saved() == ["one"]


def unreadable(monkeypatch: pytest.MonkeyPatch, *names: str) -> None:
    """Make files impossible to read, as online-only files are without a connection."""
    original = archive_job.scanner.sha256_of

    def read(path: Path, *more: Any) -> str:
        if path.name in names:
            raise OSError("no connection")
        return original(path, *more)

    monkeypatch.setattr(archive_job.scanner, "sha256_of", read)


def test_files_that_cannot_be_read_are_said_in_the_list(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(folders[0] / "other.jpg", b"other")
    unreadable(monkeypatch, "one.jpg", "two.jpg")
    page = Page(ready(session))
    add(page, *folders[:2])
    text = page.text("/archive")
    assert "1 file to upload, 5 bytes, of 2 files" in text
    assert "1 file could not be read or used." in text
    assert "Not read two 1 file, and none could be read" in text
    assert "Make the report" not in text
    assert "IceDepot archives the others only." in page.text("/archive/run?id=1")
    overview = page.text("/")
    assert "Try again two could not be read" in overview
    assert "one waits for your answer" in overview
    monkeypatch.undo()


def test_a_folder_where_nothing_could_be_read_has_no_report_to_make(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    unreadable(monkeypatch, "one.jpg")
    page = Page(ready(session))
    add(page, folders[0])
    text = page.text("/archive/run?id=1")
    assert "1 file, and none could be read" in text
    assert "Read them again" in text and "one.jpg: " in text
    assert "Make the report" not in text and "/archive/upload" not in text
    monkeypatch.undo()


def test_a_subfolder_that_cannot_be_opened_is_not_called_a_file(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(folders[0] / "sub" / "deep.jpg", b"deep")
    original = archive_job.scanner._scan_folder

    def scan(folder: Path, *more: Any) -> None:
        if folder.name == "sub":
            raise PermissionError(13, "Permission denied")
        original(folder, *more)

    monkeypatch.setattr(archive_job.scanner, "_scan_folder", scan)
    page = Page(ready(session))
    add(page, folders[0])
    assert "1 file or folder could not be read or used." in page.text("/archive")
    assert "1 file or folder could not be read or used." in page.text("/archive/run?id=1")
    page.post("/archive/upload", **about(page, "one"))
    assert "1 file or folder not archived, left in place" in page.text("/archive")
    assert "1 file or folder of one not archived" in page.text("/")


def test_files_archived_by_an_earlier_upload_count_as_archived(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(folders[0] / "other.jpg", b"other")
    unreadable(monkeypatch, "other.jpg")
    page = Page(ready(session))
    add(page, folders[0])
    page.post("/archive/upload", **about(page, "one"))
    assert "Not all archived" in page.text("/archive")
    page.post("/archive/again", id="1")
    assert "nothing new to upload" in page.text("/archive")
    page.post("/archive/upload", **about(page, "one"))  # makes the report
    text = page.text("/archive")
    assert "Not all archived" in text and "1 file not archived" in text
    monkeypatch.undo()


class Awake:
    """Notes what happens while the computer is kept awake, and when it is not."""

    def __init__(self) -> None:
        self.on = False
        self.log: list[tuple[str, bool]] = []

    @contextmanager
    def block(self) -> Iterator[awake.Awake]:
        self.log.append(("on", self.on))
        self.on = True
        try:
            yield awake.Awake(awake.State.ON)
        finally:
            self.on = False


def test_the_computer_stays_awake_from_the_first_folder_to_the_last(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept, held = Awake(), Held()
    monkeypatch.setattr(awake, "keep_awake", kept.block)
    overview = ready(session)
    asked: list[bool] = []

    def ask() -> Any:
        asked.append(kept.on)
        return overview()

    page = Page(ask, start=held)
    add(page, *folders)
    asked.clear()
    held.run()  # reads the three
    held.work.clear()
    assert kept.log == [("on", False)] and asked and all(asked)
    for name in ("one", "two", "three"):
        page.post("/archive/upload", **about(page, name))
    asked.clear()
    kept.log.clear()
    held.run()
    assert len(data_keys(session)) == 3
    assert kept.log == [("on", False)] and asked and all(asked)
    assert not kept.on


def test_chosen_files_are_said_in_the_list(folders: list[Path]) -> None:
    page = Page(fakes.overview())
    write(folders[0] / "other.jpg", b"other")
    page.runner.plan(folders[0], None)
    page.runner.plan(folders[0], None, names=("one.jpg",))
    text = page.text("/archive")
    assert text.count(str(folders[0])) == 2
    assert text.count("(1 chosen file)") == 1


def test_a_review_that_is_saved_in_part_says_so(
    folders: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*_: object) -> None:
        raise reviews.ReviewError("disk full")

    monkeypatch.setattr(reviews.Store, "keep", full)
    page = Page(fakes.overview())
    add(page, folders[0])
    assert web_runner.NOT_SAVED_WHOLE in page.text("/archive")
    assert web_runner.NOT_SAVED_WHOLE in page.text("/archive/run?id=1")


def test_overview_names_the_folders_that_wait(folders: list[Path]) -> None:
    page = Page(fakes.overview())
    assert "for your answer" not in page.text("/")
    add(page, folders[0])
    assert "one waits for your answer" in page.text("/")
    add(page, folders[1])
    assert "2 folders wait for your answer" in page.text("/")


# --- Removing -----------------------------------------------------------------------


def test_remove_touches_no_file(folders: list[Path], session: boto3.Session) -> None:
    page = Page(ready(session))
    add(page, *folders[:2])
    page.post("/archive/upload", **about(page, "one"))
    page.post("/archive/remove", **about(page, "one"))
    page.post("/archive/remove", **about(page, "two"))
    assert page.runner.reviews() == [] and saved() == []
    assert [(root / f"{root.name}.jpg").exists() for root in folders] == [True] * 3
    assert data_keys(session) == ["data/one/one.jpg"]
    page.post("/archive/remove", id="1")  # a second press on an old page
    assert page.post("/archive/remove", id="1").headers["location"] == "/archive"


def test_remove_while_it_is_read(folders: list[Path], monkeypatch: pytest.MonkeyPatch) -> None:
    page = Page(fakes.overview())
    original = archive_job.scanner.scan

    def removed_meanwhile(folder: Path, **kwargs: Any) -> Any:
        if folder.name == "one":
            page.post("/archive/remove", **about(page, "one"))
        return original(folder, **kwargs)

    monkeypatch.setattr(archive_job.scanner, "scan", removed_meanwhile)
    add(page, *folders[:2])
    assert phases(page) == {"two": Phase.PLANNED}
    assert saved() == ["two"]


# --- Uploading ----------------------------------------------------------------------


def test_uploads_run_one_after_the_other(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = Page(ready(session))
    add(page, *folders)
    held = Held()
    page.runner._start = held
    order: list[str] = []
    original = archive_job.archive.carry_out

    def watch(*args: Any, **kwargs: Any) -> Any:
        current = page.runner.current
        assert current is not None
        order.append(current.request.folder.name)
        return original(*args, **kwargs)

    monkeypatch.setattr(archive_job.archive, "carry_out", watch)
    for name in ("two", "one"):
        response = page.post("/archive/upload", **about(page, name))
        assert response.headers["location"] == "/archive"
    page.post("/archive/upload", **about(page, "two"))  # pressed twice: once is enough
    assert len(held.work) == 1
    assert page.text("/archive").count("Waits for its turn to upload") == 2
    assert not page.runner.run_other(lambda: pytest.fail("a sync beside an upload"))
    held.run()
    assert phases(page) == {"one": Phase.DONE, "two": Phase.DONE, "three": Phase.PLANNED}
    assert data_keys(session) == ["data/one/one.jpg", "data/two/two.jpg"]
    assert order == ["two", "one"]
    assert saved() == ["three"]  # what is archived is not a review any more
    assert "Open it to see what is safe to delete here" in page.text("/archive")


def test_take_a_folder_back_before_its_turn(folders: list[Path], session: boto3.Session) -> None:
    page = Page(ready(session))
    add(page, *folders[:2])
    held = Held()
    page.runner._start = held
    page.post("/archive/upload", **about(page, "one"))
    page.post("/archive/upload", **about(page, "two"))
    assert "Do not upload it yet" in page.text("/archive/run?id=2")
    page.post("/archive/stop", id="2")
    held.run()
    assert phases(page) == {"one": Phase.DONE, "two": Phase.PLANNED}
    assert data_keys(session) == ["data/one/one.jpg"]


@pytest.mark.parametrize("moment", ["sign-in", "last look"])
def test_stop_before_the_first_file(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch, moment: str
) -> None:
    """Stop counts from the moment the button was pressed, not only once files go up."""
    page = Page(ready(session))
    add(page, folders[0])
    stops: list[str] = []

    def stop(*_: Any) -> Any:
        if not stops:
            stops.append(page.post("/archive/stop", id="1").headers["location"])
        return ready(session)()

    if moment == "sign-in":
        page.runner._overview = stop
    else:
        original = archive_job._same_folder

        def compare(old: Any, new: Any) -> str:
            stop()
            return original(old, new)

        monkeypatch.setattr(archive_job, "_same_folder", compare)
    page.post("/archive/upload", **about(page, "one"))
    assert stops == ["/archive/run?id=1"]
    assert phases(page) == {"one": Phase.STOPPED}
    assert data_keys(session) == []
    page.post("/archive/again", **about(page, "one"))
    page.post("/archive/upload", **about(page, "one"))
    assert data_keys(session) == ["data/one/one.jpg"]


def test_an_upload_needs_the_plan_the_page_showed(
    folders: list[Path], session: boto3.Session
) -> None:
    page = Page(ready(session))
    add(page, folders[0])
    old = about(page, "one")
    write(folders[0] / "new.jpg", b"new")
    page.post("/archive/again", id="1")
    for fields in (old, {"id": "1", "shown": ""}, {"id": "9", "shown": old["shown"]}):
        response = page.post("/archive/upload", **fields)
        assert response.status_code == 409
        assert "Nothing was uploaded" in response.text
    assert data_keys(session) == []


def test_a_change_since_the_review_asks_again(folders: list[Path], session: boto3.Session) -> None:
    page = Page(ready(session))
    add(page, *folders[:2])
    old = about(page, "one")
    write(folders[0] / "new.jpg", b"new")
    held = Held()
    page.runner._start = held
    page.post("/archive/upload", **old)
    page.post("/archive/upload", **about(page, "two"))
    held.run()
    # The others go on: only this folder waits for an answer.
    assert data_keys(session) == ["data/two/two.jpg"]
    text = page.text("/archive")
    assert "Changed" in text
    assert "1 file was changed, added or removed since the review. 2 files to upload" in text
    assert "Nothing was uploaded. Look at the numbers again" in page.text("/archive/run?id=1")
    assert page.post("/archive/upload", **old).status_code == 409
    page.runner._start = lambda work: work()
    page.post("/archive/upload", **about(page, "one"))
    assert data_keys(session) == ["data/one/new.jpg", "data/one/one.jpg", "data/two/two.jpg"]


def test_a_review_with_the_prices_of_another_region_asks_again(
    folders: list[Path], session: boto3.Session
) -> None:
    config.save(config.Settings(region="eu-west-3"))
    signed_in = [fakes.overview()()]
    page = Page(lambda: signed_in[0])
    add(page, folders[0])
    before = about(page, "one")["shown"]
    page.post("/archive/upload", **about(page, "one"))
    assert phases(page)["one"] is Phase.FAILED  # not signed in
    signed_in[0] = ready(session)()  # the archive is in us-east-1
    page.post("/archive/upload", **about(page, "one"))
    text = page.text("/archive/run?id=1")
    assert "showed the prices of eu-west-3, but your archive is in us-east-1." in text
    assert "Nothing was uploaded." in text and data_keys(session) == []
    assert about(page, "one")["shown"] != before
    page.post("/archive/upload", **about(page, "one"))
    assert data_keys(session) == ["data/one/one.jpg"]


def test_a_failed_upload_holds_the_next_ones(folders: list[Path], session: boto3.Session) -> None:
    signed_in = [False]

    def overview() -> Any:
        return (ready(session) if signed_in[0] else fakes.overview(auth.SignIn.NOT_SIGNED_IN))()

    page = Page(overview)
    add(page, *folders[:2])
    held = Held()
    page.runner._start = held
    page.post("/archive/upload", **about(page, "one"))
    page.post("/archive/upload", **about(page, "two"))
    held.run()
    assert phases(page) == {"one": Phase.FAILED, "two": Phase.PLANNED}
    text = page.text("/archive")
    assert "The upload of one failed, so the next ones wait. Go on with the others" in text
    assert "Not uploaded" in text and "Waits for its turn to upload" in text
    assert held.work == []
    assert "Uploads wait The upload of one failed" in page.text("/")
    waiting = page.text(f"/archive/run?id={about(page, 'two')['id']}")
    assert "The upload of one failed, so the next ones wait. Go on from your list" in waiting

    signed_in[0] = True
    page.runner._start = lambda work: work()
    add(page, folders[2])
    page.post("/archive/upload", **about(page, "three"))  # an answer for another folder
    assert "The upload of one failed, so the next ones wait" in page.text("/archive")
    assert data_keys(session) == []
    page.post("/archive/stop", **about(page, "three"))
    page.post("/archive/go-on")
    assert data_keys(session) == ["data/two/two.jpg"]
    assert "the next ones wait" not in page.text("/archive")
    page.post("/archive/upload", **about(page, "one"))
    assert data_keys(session) == ["data/one/one.jpg", "data/two/two.jpg"]


@pytest.mark.parametrize("all_fail", [True, False])
def test_files_that_did_not_go_up_are_said_and_kept_for_a_new_try(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch, all_fail: bool
) -> None:
    write(folders[0] / "other.jpg", b"other")
    write(folders[0] / "film.mov", b"film")
    config.save(config.Settings(leave_out=rules.checked([], ["video"])))
    page = Page(ready(session))
    add(page, *folders[:2])
    held = Held()
    page.runner._start = held
    for name in ("one", "two"):
        page.post("/archive/upload", **about(page, name))
    upload = storage.upload

    def refused(s3: Any, bucket: str, key: str, *given: Any, **more: Any) -> Any:
        if all_fail or key.endswith("other.jpg"):
            raise storage.StorageError("no answer")
        return upload(s3, bucket, key, *given, **more)

    monkeypatch.setattr(storage, "upload", refused)
    held.run()
    text = page.text("/archive")
    assert "not archived, left in place. 1 file left out by your rules." in text
    if all_fail:
        assert "Not archived one 2 files not archived, left in place" in text
        assert "The upload of one failed, so the next ones wait" in text
        assert data_keys(session) == []
    else:
        assert "Not all archived one 1 file not archived, left in place" in text
        assert data_keys(session) == ["data/one/one.jpg", "data/two/two.jpg"]
    assert "Try this folder again" in page.text(f"/archive/run?id={about(page, 'one')['id']}")
    assert "one" in saved()  # also there after a restart

    monkeypatch.setattr(storage, "upload", upload)
    page.runner._start = lambda work: work()
    assert ("Uploads wait" if all_fail else "Try again 1 file of one not") in page.text("/")
    page.post("/archive/again", **about(page, "one"))
    assert "1 file to upload" in page.text("/archive") or all_fail
    page.post("/archive/upload", **about(page, "one"))
    assert "data/one/other.jpg" in data_keys(session)
    assert "Open it to see what is safe to delete here" in page.text("/archive")
    assert "one" not in saved()


def test_a_lock_left_by_the_first_upload_stops_the_queue(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = Page(ready(session))
    add(page, *folders)
    held = Held()
    page.runner._start = held
    for name in ("one", "two", "three"):
        page.post("/archive/upload", **about(page, name))
    release = marker.Held.release

    def refused(lock: marker.Held, *_: object) -> bool:
        marker._OURS.discard(lock.lock.id)
        raise marker.MarkerError("S3 refused to write icedepot.json (AccessDenied)")

    monkeypatch.setattr(marker.Held, "release", refused)
    held.run()
    assert phases(page) == {"one": Phase.DONE, "two": Phase.FAILED, "three": Phase.PLANNED}
    assert "The upload of two failed, so the next ones wait" in page.text("/archive")
    assert 'href="/unlock">remove its lock</a>' in page.get("/archive/run?id=2").text

    monkeypatch.setattr(marker.Held, "release", release)
    s3 = session.client("s3")
    lock = marker.load(s3, BUCKET).marker.lock
    assert lock is not None
    marker.remove_lock(s3, BUCKET, lock.id, lock.expires)
    page.runner._start = lambda work: work()
    page.post("/archive/upload", **about(page, "two"))
    assert set(phases(page).values()) == {Phase.DONE}


def test_trying_again_comes_before_the_ones_that_waited(
    folders: list[Path], session: boto3.Session
) -> None:
    page = Page(ready(session, fakes.one_problem()))
    add(page, *folders[:2])
    held = Held()
    page.runner._start = held
    page.post("/archive/upload", **about(page, "one"))
    page.post("/archive/upload", **about(page, "two"))
    held.run()
    page.post("/archive/upload", **about(page, "one"))
    assert page.runner._to_upload == [1, 2]
    assert len(held.work) == 1 and not page.runner.paused_by


def test_no_remove_during_the_upload(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = Page(ready(session))
    add(page, folders[0])
    original = archive_job.archive.carry_out
    answers: list[Any] = []

    def remove_meanwhile(*args: Any, **kwargs: Any) -> Any:
        answers.append(page.post("/archive/remove", id="1"))
        answers.append(page.text("/archive"))
        return original(*args, **kwargs)

    monkeypatch.setattr(archive_job.archive, "carry_out", remove_meanwhile)
    page.post("/archive/upload", **about(page, "one"))
    assert answers[0].status_code == 409
    assert "Stop the upload first" in answers[0].text
    assert "Uploading" in answers[1] and "Remove one" not in answers[1]
    assert data_keys(session) == ["data/one/one.jpg"]


def test_folders_are_read_during_an_upload_without_a_sync(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = Page(ready(session))
    synced: list[str] = []
    monkeypatch.setattr(
        archive_job.ArchiveJob,
        "_sync_first",
        lambda self, connection, bucket: synced.append(self.view().folder.name),
    )
    assert page.runner._claim()  # as an upload does
    add(page, folders[0])
    assert phases(page) == {"one": Phase.PLANNED} and synced == []
    page.runner._free()
    add(page, folders[1])
    assert synced == ["two"]


# --- After a restart ----------------------------------------------------------------


def restarted(overview: Overview, **more: Any) -> Page:
    page = Page(overview, **more)
    page.runner.load()
    return page


def test_reviews_are_there_after_a_restart(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = Page(ready(session))
    add(before, *folders[:2])
    before.runner._start = Held()  # agreed, then IceDepot was closed before the upload
    before.post("/archive/upload", **about(before, "one"))

    read: list[str] = []
    original = archive_job.scanner.hash_files

    def watch(listing: Any, **kwargs: Any) -> Any:
        read.extend(item.rel_path for item in listing.files)
        return original(listing, **kwargs)

    monkeypatch.setattr(archive_job.scanner, "hash_files", watch)
    after = restarted(ready(session))
    assert phases(after) == {"one": Phase.PLANNED, "two": Phase.PLANNED}
    assert read == []  # nothing is read again
    assert data_keys(session) == []  # and nothing is uploaded without a new answer
    after.post("/archive/upload", **about(after, "one"))
    assert data_keys(session) == ["data/one/one.jpg"]


def test_an_interrupted_review_goes_on(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "many"
    for number in range(4):
        write(folder / f"{number}.jpg", str(number).encode())
    monkeypatch.setattr(archive_job, "KEEP_FILES", 1)
    before = Page(ready(session))
    keep = reviews.Store.keep

    def closed_after_one(store: reviews.Store, review_id: int, items: Any) -> None:
        keep(store, review_id, items)
        before.runner.stop()  # as Ctrl+C does

    monkeypatch.setattr(reviews.Store, "keep", closed_after_one)
    add(before, folder)
    assert phases(before) == {"many": Phase.STOPPED}
    monkeypatch.setattr(reviews.Store, "keep", keep)
    with reviews.open_store() as store:
        [number] = store.reviews()
        known = len(store.known(number))
    assert 1 <= known < 4

    held = Held()
    after = restarted(ready(session), start=held)
    held.run()
    assert phases(after) == {"many": Phase.PLANNED}
    with reviews.open_store() as store:
        assert len(store.known(number)) == 4


def test_a_review_the_person_stopped_stays_stopped(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = Page(ready(session))
    hashing = archive_job.scanner.hash_files

    def stopped_there(listing: Any, **kwargs: Any) -> Any:
        before.post("/archive/stop", id="1")
        return hashing(listing, **kwargs)

    monkeypatch.setattr(archive_job.scanner, "hash_files", stopped_there)
    add(before, folders[0])
    monkeypatch.setattr(archive_job.scanner, "hash_files", hashing)
    add(before, folders[1])
    assert phases(before) == {"one": Phase.STOPPED, "two": Phase.PLANNED}

    held = Held()
    after = restarted(ready(session), start=held)
    held.run()
    assert phases(after) == {"one": Phase.STOPPED, "two": Phase.PLANNED}
    assert "You stopped it before" in after.text("/archive/run?id=1")
    after.runner._start = lambda work: work()
    after.post("/archive/again", **about(after, "one"))
    assert phases(after)["one"] is Phase.PLANNED
    assert phases(restarted(ready(session)))["one"] is Phase.PLANNED


def test_a_review_that_makes_no_sense_leaves_the_list(folders: list[Path]) -> None:
    add(Page(fakes.overview()), *folders[:2])
    with sqlite3.connect(reviews.store_path()) as raw:
        raw.execute("UPDATE reviews SET previews = '{\"photo_size\": 7}' WHERE id = 1")
    raw.close()
    page = restarted(fakes.overview())
    assert phases(page) == {"two": Phase.PLANNED}
    text = page.text("/archive")
    assert web_runner.NOT_BROUGHT_BACK in text and str(folders[0]) in text
    assert web_runner.NOT_BROUGHT_BACK not in restarted(fakes.overview()).text("/archive")


def test_a_folder_gone_after_a_restart(folders: list[Path], tmp_path: Path) -> None:
    add(Page(fakes.overview()), *folders[:2])
    folders[0].rename(tmp_path / "moved")
    page = restarted(fakes.overview())
    assert phases(page) == {"one": Phase.FAILED, "two": Phase.PLANNED}
    assert "Not read" in page.text("/archive")
    (tmp_path / "moved").rename(folders[0])
    page.post("/archive/again", **about(page, "one"))
    assert phases(page) == {"one": Phase.PLANNED, "two": Phase.PLANNED}


def test_work_goes_on_when_nothing_can_be_saved(
    folders: list[Path], session: boto3.Session
) -> None:
    reviews.store_path().parent.mkdir(parents=True, exist_ok=True)
    reviews.store_path().write_bytes(b"not a database, but long enough to be looked at" * 40)
    page = restarted(ready(session))
    assert web_runner.NOT_READ in page.text("/archive")
    add(page, folders[0])
    assert web_runner.NOT_SAVED in page.text("/archive/run?id=1")
    page.post("/archive/upload", **about(page, "one"))
    assert data_keys(session) == ["data/one/one.jpg"]


def test_a_synced_catalog_holds_no_review(folders: list[Path], session: boto3.Session) -> None:
    """The reviews are in a file of their own, which a sync neither sends nor changes."""
    page = Page(ready(session))
    add(page, *folders[:2])
    page.post("/archive/upload", **about(page, "one"))
    with catalog.open_read_only() as cat:
        tables = {row[0] for row in cat._db.execute("SELECT name FROM sqlite_master")}
    assert not tables & {"reviews", "hashed"}
    with sqlite3.connect(reviews.store_path()) as raw:
        assert raw.execute("SELECT count(*) FROM reviews").fetchone() == (1,)
    raw.close()


# --- The runner ---------------------------------------------------------------------


def test_a_lone_failed_upload_is_on_the_overview(folders: list[Path]) -> None:
    page = Page(fakes.overview())
    add(page, folders[0])
    page.post("/archive/upload", **about(page, "one"))
    assert "Try again one was not uploaded" in page.text("/")


def test_no_remove_once_an_upload_begins(folders: list[Path]) -> None:
    seen: list[str] = []
    ask = fakes.overview()

    def overview() -> Any:
        if page.runner.writing:
            seen.append(page.text("/archive"))
        return ask()

    page = Page(overview)
    add(page, folders[0])
    page.post("/archive/upload", **about(page, "one"))
    assert "Checking one Asking AWS who is signed in" in seen[0]
    assert "Remove one from the list" not in seen[0]
    assert "Remove one from the list" in page.text("/archive")


def test_pause_and_resume_are_for_the_folder_they_name(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = Page(ready(session))
    add(page, *folders[:2])
    seen: list[bool] = []
    upload = archive_job.archive.carry_out

    def during(*given: Any, **more: Any) -> Any:
        two = page.runner.find(2)
        assert two is not None
        for number, action in ((1, "pause"), (2, "pause"), (1, "resume"), (2, "resume")):
            page.post(f"/archive/{action}", id=str(number))
            seen.append(two.job.view().paused)
        return upload(*given, **more)

    monkeypatch.setattr(archive_job.archive, "carry_out", during)
    page.post("/archive/upload", **about(page, "two"))
    assert seen == [False, True, True, False]


def test_a_number_that_is_too_long_is_no_review(folders: list[Path]) -> None:
    page = Page(fakes.overview())
    add(page, folders[0])
    assert page.get(f"/archive/run?id={'1' * 5000}").headers["location"] == "/archive"


def test_nothing_starts_after_the_end(folders: list[Path]) -> None:
    runner = web_runner.ArchiveRunner(fakes.overview(), start=lambda work: work(), new_job=new_job)
    runner.stop()
    runner.plan(folders[0], None)
    assert [one.job.view().phase for one in runner.reviews()] == [Phase.WAITING]
    assert not runner.run_other(lambda: pytest.fail("started"))
    assert saved() == ["one"]  # and it is read the next time


def test_the_speed_limit_counts_for_every_folder(folders: list[Path]) -> None:
    page = Page(fakes.overview())
    add(page, folders[0])
    page.post("/archive/speed", speed_limit="5")
    add(page, folders[1])
    assert [r.job.view().speed_limit for r in page.runner.reviews()] == [5, 5]


def test_an_upload_tells_the_menu_that_the_sign_in_ended(
    folders: list[Path], session: boto3.Session
) -> None:
    """The real server makes its runner before the app: the app hears of its answers too."""
    now = [ready(session)()]
    page = Page(lambda: now[0])
    add(page, folders[0])
    assert "Not signed in" not in page.text("/archive")
    now[0] = fakes.overview(auth.SignIn.NOT_SIGNED_IN)()
    page.post("/archive/upload", **about(page, "one"))
    assert phases(page)["one"] is not Phase.DONE
    assert "Not signed in" in page.text("/archive")


def test_downloads_of_two_folders_share_the_free_space(
    folders: list[Path], session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A folder is read while another is uploaded, and both download to the same disk."""
    gb = 10**9
    monkeypatch.setattr(archive_job.scanner, "free_bytes", lambda path: 5 * gb // 2)
    monkeypatch.setattr(archive_job.scanner, "is_cloud_only", lambda st: True)
    page = Page(ready(session), start=Held())
    add(page, *folders[:2])
    one, two = page.runner.reviews()
    page.runner._uploading, page.runner._reading = one.id, {two.id}
    one.job._downloads = {"one.jpg": 2 * gb}
    two.job.prepare(ready(session))
    state = two.job.view()
    assert state.phase is Phase.FAILED
    assert "1.0 GB free (including 1 GB to spare), and the disk has 2.5 GB free" in state.error
    assert "other folders at work still need 2.0 GB" in state.error
    assert two.job.to_download() == 0  # it gave up

    # When it would not fit alone either, waiting for the other folder is no help.
    monkeypatch.setattr(archive_job.scanner, "free_bytes", lambda path: gb // 2)
    two.job.prepare(ready(session))
    error = two.job.view().error
    assert "the disk has 500.0 MB free" in error and "--chunked" in error
    assert "other folder" not in error
    assert one.job.others_download(None) == 0

    # What goes to another disk does not count. One that is not known counts.
    one.job.disk = 7
    assert two.job.others_download(8) == 0
    assert two.job.others_download(7) == two.job.others_download(None) == 2 * gb

    # They share the downloads at the same time too, as long as both download.
    assert two.job.cloud_reads() == archive_job.scanner.CLOUD_READS // 2
    assert one.job.cloud_reads() == archive_job.scanner.CLOUD_READS
    one.job._downloads = {}
    assert two.job.cloud_reads() == archive_job.scanner.CLOUD_READS


# --- The list at the top of a folder's page ---------------------------------------------


def reading(folder: Path, hashed: int, size: int) -> archive_job.State:
    """A folder of 26,840 files and 100 bytes, partly read."""
    return archive_job.State(
        folder,
        folder.name,
        Phase.HASHING,
        to_hash=26840,
        hashed=hashed,
        to_hash_bytes=100,
        hashed_bytes=size,
    )


def show(page: Page, name: str, state: archive_job.State) -> None:
    """Let the pages show ``state`` for the folder ``name``."""
    [review] = [r for r in page.runner.reviews() if r.request.folder.name == name]
    review.job.view = lambda: state  # type: ignore[method-assign]


def asking_for_the_top(page: Page, number: int) -> str:
    """The address the page of folder ``number`` asks for its top."""
    found = re.search(
        r'hx-get="(/archive/run/list[^"]+)"', page.get(f"/archive/run?id={number}").text
    )
    assert found is not None
    return found[1].replace("&amp;", "&")


def top(page: Page, number: int) -> str:
    """The words of the list at the top of the page of folder ``number``."""
    url = re.sub("mark=[^&]*", "mark=", asking_for_the_top(page, number))
    return page.text(url).split("Reading files")[0].strip()


def test_the_list_is_at_the_top_of_a_folders_page(
    folders: list[Path], session: boto3.Session
) -> None:
    """specs/archive-page, "The list at the top of a folder's page"."""
    page = Page(ready(session), start=Held())
    add(page, folders[0])
    html = page.get("/archive/run?id=1").text
    assert "Back to your list" in html
    assert 'href="/archive#add"' in html
    assert "Your list" not in html  # one folder: nothing to go to
    add(page, folders[1])
    show(page, "one", reading(folders[0], 12407, 64))
    show(page, "two", reading(folders[1], 9, 12))
    text = page.text("/archive/run?id=1")
    assert "Your list 2 folders, all reading one Reading 64% two Reading 12%" in text
    assert "64% 12,407 of 26,840 files Read so far 64 bytes of 100 bytes" in text
    html = page.get("/archive/run?id=1").text
    assert re.search(r'id="tab-1" [^>]*aria-current="page"', html)
    assert not re.search(r'id="tab-2" [^>]*aria-current', html)
    assert html.count("<h1>") == 1


def test_the_top_shows_the_neighbors_in_a_long_list(tmp_path: Path, session: boto3.Session) -> None:
    page = Page(ready(session), start=Held())
    names = [f"f{number}" for number in range(1, 9)]
    for name in names:
        write(tmp_path / name / "a.jpg", name.encode())
    add(page, *(tmp_path / name for name in names))
    show(page, "f1", reading(tmp_path / "f1", 1, 1))

    def shown(number: int) -> list[str]:
        return re.findall(r"f\d", top(page, number))

    assert top(page, 1).startswith("Your list 8 folders: 1 reading, 7 waiting")
    assert shown(1) == shown(2) == ["f1", "f2", "f3", "f4"]
    assert shown(6) == ["f5", "f6", "f7", "f8"]
    assert shown(8) == ["f5", "f6", "f7", "f8"]


def test_the_top_moves_while_another_folder_is_read(
    folders: list[Path], session: boto3.Session
) -> None:
    held = Held()
    page = Page(ready(session), start=held)
    add(page, folders[0])
    held.run()  # "one" is reviewed
    add(page, folders[1])
    html = page.get("/archive/run?id=1").text
    assert "What it costs" in html
    assert "htmx.min.js" in html
    assert 'http-equiv="refresh"' not in html  # it would wipe what is typed
    asking = asking_for_the_top(page, 1)
    same = page.get(asking)
    assert same.headers["hx-reswap"] == "none"
    assert 'id="list-bar"' not in same.text and 'id="run-pill"' in same.text
    show(page, "two", reading(folders[1], 1, 30))
    part = page.get(asking).text
    assert "<html" not in part and 'id="list-bar"' in part and "30%" in part
    assert 'id="run-pill"' in part
    page.runner.remove(2)
    assert "htmx" not in page.get("/archive/run?id=1").text  # nothing moves any more
    assert "hx-get" not in page.get(asking).text
    page.runner.remove(1)
    assert page.get(asking).headers["hx-refresh"] == "true"


def test_the_page_never_contradicts_its_top(folders: list[Path], session: boto3.Session) -> None:
    """The folder is agreed to in another tab, or reviewed again, while another one is read."""
    held = Held()
    page = Page(ready(session), start=held)
    add(page, folders[0])
    held.run()
    add(page, folders[1])
    asking = asking_for_the_top(page, 1)
    assert "hx-refresh" not in page.get(asking).headers
    page.post("/archive/upload", **about(page, "one"))
    assert page.get(asking).headers["hx-refresh"] == "true"
    assert "hx-refresh" not in page.get(asking_for_the_top(page, 1)).headers


def test_the_top_without_javascript(folders: list[Path], session: boto3.Session) -> None:
    held = Held()
    page = Page(ready(session), start=held)
    add(page, folders[0])
    held.run()
    assert "Refresh this page" not in page.text("/archive/run?id=1")
    add(page, folders[1])
    assert "Refresh this page" in page.text("/archive/run?id=1")
    assert "Refresh this page" not in page.text("/archive/run?id=2")  # reloads itself


def test_folders_of_the_same_name_are_told_apart() -> None:
    def one(number: int, name: str, folder: str, chosen: int = 0) -> review_list.Row:
        return review_list.Row(number, name, str(Path(folder)), "", "", "", chosen=chosen)

    rows = [
        one(1, "2016", "/u/iCloud/Photos/2016"),
        one(2, "2016", "/u/Google Drive/Photos/2016"),
        one(3, "2017", "/u/iCloud/Photos/2017"),
        one(4, "Trips", "/u/Alps"),
        one(5, "Trips", "/u/Samui"),
        one(6, "Trips", "/u/Samui", 1200),
    ]
    assert review_list.told_apart(rows) == {
        1: f"in {Path('iCloud/Photos')}",
        2: f"in {Path('Google Drive/Photos')}",
        4: "Alps",
        5: "the whole folder",
        6: "1,200 files chosen",
    }


@pytest.mark.parametrize(
    ("folders", "places"),
    [
        (
            ["iCloud/Alex", "iCloud/Family", "Google/Alex", "Google/Family"],
            ["iCloud/Alex", "iCloud/Family", "Google/Alex", "Google/Family"],
        ),
        (
            ["iCloud/Alex", "iCloud/Alex/Photos", "iCloud/Family/Photos"],
            ["Alex", "Alex/Photos", "Family/Photos"],
        ),
    ],
)
def test_many_folders_of_one_name_are_told_apart(folders: list[str], places: list[str]) -> None:
    rows = [
        review_list.Row(number, "2016", str(Path("/u", folder, "2016")), "", "", "")
        for number, folder in enumerate(folders)
    ]
    found = review_list.told_apart(rows)
    assert list(found.values()) == [f"in {Path(place)}" for place in places]


def test_the_top_names_the_place_of_a_twin(tmp_path: Path, session: boto3.Session) -> None:
    page = Page(ready(session), start=Held())
    for place in ("iCloud", "Google Drive"):
        write(tmp_path / place / "2016" / "a.jpg", b"x")
        add(page, tmp_path / place / "2016")
    text = page.text("/archive/run?id=1")
    assert "2016 in iCloud Waiting 2016 in Google Drive Waiting" in text


def test_long_lists_have_separators(folders: list[Path], session: boto3.Session) -> None:
    page = Page(ready(session))
    for number in range(1001):
        write(folders[0] / f".{number}.tmp", b"")
    add(page, folders[0])
    assert re.search(r"\(1,00\d\)", page.text("/archive/run?id=1"))


def test_progress_is_by_size() -> None:
    state = archive_job.State(Path("x"), "x", Phase.UPLOADING, to_do=4, done=1)
    assert review_list.progress(state) == 25  # empty files only: by number
    state.to_do_bytes, state.sent_bytes = 200, 20
    assert review_list.progress(state) == 10
    state.phase, state.to_hash_bytes, state.hashed_bytes = Phase.HASHING, 10, 9
    assert review_list.progress(state) == 90
    state.checking_again = True
    assert review_list.progress(state) is None
    state.checking_again, state.phase = False, Phase.PLANNED
    assert review_list.progress(state) is None


def test_rules_changed_since_the_review_ask_again(
    folders: list[Path], session: boto3.Session
) -> None:
    write(folders[0] / "film.mov", b"film")
    page = Page(ready(session))
    add(page, folders[0])
    old = about(page, "one")
    config.save(config.Settings(leave_out=rules.checked(["*.txt"])))  # no such file here
    config.save(config.Settings(leave_out=rules.checked([], ["video"])))
    page.post("/archive/upload", **old)
    assert data_keys(session) == []
    assert "What to leave out was changed in Settings since the review." in page.text("/archive")
    text = page.text("/archive/run?id=1")
    assert "1 more file, 4 bytes, is left out by your rules" in text
    assert "film.mov: a video" in text
    page.post("/archive/upload", **about(page, "one"))
    assert data_keys(session) == ["data/one/one.jpg"]


def test_the_form_says_what_is_left_out(folders: list[Path]) -> None:
    page = Page(fakes.overview())
    assert "Your rules leave out" not in page.text("/archive")
    config.save(config.Settings(leave_out=rules.checked(["*.bak"])))
    text = page.text("/archive")
    assert "Your rules leave out some files of a folder." in text and "*.bak" in text


def test_the_list_says_what_the_rules_leave_out(
    folders: list[Path], session: boto3.Session
) -> None:
    write(folders[0] / "film.mov", b"film")
    config.save(config.Settings(leave_out=rules.checked(["two*"], ["video"])))
    page = Page(ready(session))
    add(page, *folders[:2])
    text = page.text("/archive")
    assert "1 file to upload" in text and "0 files, nothing new to upload." in text
    assert text.count("1 file left out by your rules.") == 2
    page.post("/archive/upload", **about(page, "one"))
    page.post("/archive/upload", **about(page, "two"))
    text = page.text("/archive")
    assert text.count("1 file left out by your rules.") == 2
    assert "Nothing archived" in text


def test_a_new_file_is_not_blamed_on_the_rules(folders: list[Path], session: boto3.Session) -> None:
    write(folders[0] / "film.mov", b"film")
    page = Page(ready(session))
    add(page, folders[0])
    old = about(page, "one")
    write(folders[0] / "new.jpg", b"new")
    config.save(config.Settings(leave_out=rules.checked(["*.old"])))
    page.post("/archive/upload", **old)
    text = page.text("/archive")
    assert "1 file was changed, added or removed since the review." in text
    assert "What to leave out was changed" not in text
    old = about(page, "one")
    write(folders[0] / "newer.jpg", b"newer")
    config.save(config.Settings(leave_out=rules.checked([], ["video"])))
    page.post("/archive/upload", **old)
    text = page.text("/archive")
    assert "What to leave out was changed in Settings since the review. 1 file was changed" in text
    assert data_keys(session) == []
