# SPDX-License-Identifier: Apache-2.0
"""The limit on the saved previews: specs/preview-viewing. Temporary folders only."""

from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from icedepot.core import config, preview_cache

NOW = 1_800_000_000.0
DAY = 86_400.0


def sha(number: int) -> str:
    return f"{number:064x}"[::-1]  # the number first, so the copies are in different folders


def save(root: Path, number: int, size: int, age: float, name: str = "s256.webp") -> Path:
    """A saved copy of ``size`` bytes, last used ``age`` seconds before NOW."""
    path = root / sha(number)[:2] / sha(number) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    os.utime(path, (NOW - age, NOW - age))
    return path


def test_cache_root_is_in_the_app_folder(tmp_path: Path) -> None:
    assert preview_cache.cache_root(tmp_path) == tmp_path / "previews"


def test_nothing_is_removed_within_the_limit(tmp_path: Path) -> None:
    kept = [save(tmp_path, n, 100, n * DAY) for n in range(1, 11)]
    assert preview_cache.usage(tmp_path) == 1000
    assert preview_cache.trim(tmp_path, 1000, now=NOW) == preview_cache.Trimmed(0, 0, 1000)
    assert all(path.exists() for path in kept)


def test_the_copies_used_longest_ago_go_first_down_to_90_percent(tmp_path: Path) -> None:
    paths = {age: save(tmp_path, age, 100, age * DAY) for age in range(1, 12)}
    done = preview_cache.trim(tmp_path, 1000, now=NOW)
    assert done == preview_cache.Trimmed(removed=2, freed=200, left=900)
    assert [age for age, path in paths.items() if not path.exists()] == [10, 11]
    # Their empty folders went too; the others and the cache folder stay.
    assert not paths[11].parent.exists() and paths[1].parent.is_dir()
    assert preview_cache.usage(tmp_path) == 900


def test_a_folder_with_another_copy_stays(tmp_path: Path) -> None:
    old = save(tmp_path, 1, 100, 9 * DAY)
    new = save(tmp_path, 1, 100, DAY, "p512.webp")
    assert preview_cache.trim(tmp_path, 150, now=NOW).removed == 1
    assert not old.exists() and new.exists()


def test_a_copy_that_was_shown_again_stays(tmp_path: Path) -> None:
    first = save(tmp_path, 1, 100, 9 * DAY)
    second = save(tmp_path, 2, 100, 8 * DAY)
    preview_cache.mark_used(first, NOW - 3600)
    preview_cache.trim(tmp_path, 150, now=NOW)
    assert first.exists() and not second.exists()


def test_copies_used_a_moment_ago_stay_over_the_limit(tmp_path: Path) -> None:
    fresh = [save(tmp_path, n, 100, 10.0 * n) for n in range(1, 6)]
    done = preview_cache.trim(tmp_path, 100, now=NOW)
    assert done == preview_cache.Trimmed(0, 0, 500)
    assert all(path.exists() for path in fresh)


def test_other_files_in_the_folder_are_never_counted_or_removed(tmp_path: Path) -> None:
    root = tmp_path / "previews"
    copy = save(root, 1, 100, 9 * DAY)
    folder = copy.parent
    others = [
        root / "holiday.jpg",
        root / "s256.webp",  # the right name in the wrong place
        root / "ab" / "s256.webp",
        root / "ab" / "holidays" / "s256.webp",
        root / "ab" / sha(1) / "s256.webp",  # the SHA-256 does not start with ab
        root / "AB" / ("AB" * 32) / "s256.webp",
        root / "abc" / ("abc" + "0" * 61) / "s256.webp",
        root / "ab" / ("ab" * 32 + " copy") / "s256.webp",
        root / sha(2)[:2] / sha(2) / "deeper" / "s256.webp",
        folder / "holiday.jpg",
        folder / "s256.jpg",
        folder / "S256.WEBP.bak",
        folder / "s256.3.webp",
        folder / "original.webp",
        folder / ".download-abc" / "s256.webp",
    ]
    for path in others:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"mine" * 1000)
        os.utime(path, (NOW - 99 * DAY, NOW - 99 * DAY))
    empty = root / "cd" / sha(3)
    empty.mkdir(parents=True)
    assert preview_cache.usage(root) == 100
    assert preview_cache.trim(root, 1, now=NOW) == preview_cache.Trimmed(1, 100, 0)
    assert not copy.exists()
    assert all(path.read_bytes() == b"mine" * 1000 for path in others)
    assert empty.is_dir()


def test_links_are_left_alone(tmp_path: Path) -> None:
    root = tmp_path / "previews"
    mine = tmp_path / "Pictures" / sha(1)
    mine.mkdir(parents=True)
    photo = mine / "s256.webp"
    photo.write_bytes(b"my photo")
    os.utime(photo, (NOW - 99 * DAY, NOW - 99 * DAY))
    prefix, link_name = sha(1)[:2], sha(2)
    links = [
        root / prefix / sha(1),  # a folder of copies that leads elsewhere
        root / link_name[:2] / link_name / "p512.webp",  # a copy that leads elsewhere
        root / "ef",  # a first folder that leads elsewhere
    ]
    for link, target in zip(links, (mine, photo, tmp_path / "Pictures"), strict=True):
        link.parent.mkdir(parents=True, exist_ok=True)
        try:
            link.symlink_to(target, target_is_directory=target.is_dir())
        except OSError:
            pytest.skip("this system does not let the tests make links")
    assert preview_cache.usage(root) == 0
    assert preview_cache.trim(root, 0, now=NOW) == preview_cache.Trimmed(0, 0, 0)
    assert all(link.is_symlink() for link in links)
    # Showing a link does not change the time of the file it leads to.
    preview_cache.mark_used(links[1], NOW)
    preview_cache.mark_used(links[0] / "s256.webp", NOW)
    preview_cache.mark_used(links[2] / sha(1) / "s256.webp", NOW)
    assert photo.stat().st_mtime == NOW - 99 * DAY
    assert photo.read_bytes() == b"my photo"


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are folder links of Windows")
def test_junctions_are_left_alone(tmp_path: Path) -> None:
    import _winapi

    root = tmp_path / "previews"
    photo = save(tmp_path / "Pictures", 1, 100, 99 * DAY)
    first = root / sha(1)[:2]  # a first folder that leads elsewhere
    second = root / sha(2)[:2] / sha(2)  # a folder of copies that leads elsewhere
    second.parent.mkdir(parents=True)
    _winapi.CreateJunction(str(photo.parent.parent), str(first))
    _winapi.CreateJunction(str(photo.parent), str(second))
    assert preview_cache.usage(root) == 0
    assert preview_cache.trim(root, 0, now=NOW) == preview_cache.Trimmed(0, 0, 0)
    preview_cache.mark_used(first / sha(1) / "s256.webp", NOW)
    preview_cache.mark_used(second / "s256.webp", NOW)
    assert photo.stat().st_mtime == NOW - 99 * DAY
    assert first.exists() and second.exists()


def test_a_copy_another_program_removed_counts_as_room(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`icedepot settings` and the web app may make room at the same moment."""
    paths = [save(tmp_path, n, 100, (20 - n) * DAY) for n in range(1, 11)]
    copies = list(preview_cache.saved_copies(tmp_path))
    monkeypatch.setattr(preview_cache, "saved_copies", lambda root: iter(copies))
    for path in paths[:5]:
        path.unlink()  # by the other program, after this one listed them
    assert preview_cache.trim(tmp_path, 500, now=NOW) == preview_cache.Trimmed(1, 600, 400)
    assert [path.exists() for path in paths] == [False] * 6 + [True] * 4


def test_marking_a_copy_says_whether_it_is_still_there(tmp_path: Path) -> None:
    path = save(tmp_path, 1, 1, DAY)
    assert preview_cache.mark_used(path, NOW)
    path.unlink()
    assert not preview_cache.mark_used(path, NOW)


def test_a_copy_shown_since_it_was_listed_stays(tmp_path: Path) -> None:
    path = save(tmp_path, 1, 100, 9 * DAY)
    (listed,) = preview_cache.saved_copies(tmp_path)
    os.utime(path, (NOW, NOW))  # shown in the meantime
    assert not preview_cache._remove(listed)
    assert path.exists()


def test_a_copy_that_cannot_be_removed_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stuck = save(tmp_path, 1, 100, 9 * DAY)
    other = save(tmp_path, 2, 100, 8 * DAY)
    unlink = Path.unlink

    def refuse(path: Path, missing_ok: bool = False) -> None:
        if path == stuck:
            raise PermissionError("in use by another program")
        unlink(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)
    assert preview_cache.trim(tmp_path, 100, now=NOW) == preview_cache.Trimmed(1, 100, 100)
    assert stuck.exists() and not other.exists()


def test_a_missing_cache_is_empty(tmp_path: Path) -> None:
    assert preview_cache.usage(tmp_path / "none") == 0
    assert preview_cache.trim(tmp_path / "none", 1).left == 0


def test_a_copy_is_marked_at_most_once_a_minute(tmp_path: Path) -> None:
    path = save(tmp_path, 1, 1, 30)
    preview_cache.mark_used(path, NOW)
    assert path.stat().st_mtime == NOW - 30
    preview_cache.mark_used(path, NOW + 60)
    assert path.stat().st_mtime == NOW + 60
    preview_cache.mark_used(tmp_path / "gone.webp", NOW)  # no error


class Limits:
    """A Keeper with a limit in bytes, that runs its checks when told to."""

    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch, limit: int) -> None:
        self.limit = limit
        monkeypatch.setattr(preview_cache, "limit_bytes", lambda: self.limit)
        self.waiting: list[Callable[[], None]] = []
        self.keeper = preview_cache.Keeper(root, start=self.waiting.append)

    def run(self) -> int:
        """Run the checks that wait. Returns how many there were."""
        found, self.waiting[:] = list(self.waiting), []
        for work in found:
            work()
        return len(found)


def test_the_first_download_of_a_run_is_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    limits = Limits(tmp_path, monkeypatch, 1000)
    old = [save(tmp_path, n, 100, n * DAY) for n in range(1, 15)]
    limits.keeper.saved(100)
    assert all(path.exists() for path in old)  # the download did not wait for the check
    assert limits.run() == 1
    assert preview_cache.usage(tmp_path) == 900


def test_checks_are_not_made_for_every_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    limits = Limits(tmp_path, monkeypatch, 10_000)
    save(tmp_path, 1, 5000, DAY)
    limits.keeper.saved(1)
    limits.keeper.saved(1)  # while a check is waiting, no second one
    assert limits.run() == 1
    for _ in range(9):
        limits.keeper.saved(100)
    assert limits.run() == 0
    limits.keeper.saved(100)  # a tenth of the limit since the last check
    assert limits.run() == 1


def test_passing_the_limit_is_checked_sooner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    limits = Limits(tmp_path, monkeypatch, 10_000)
    old = save(tmp_path, 1, 9900, DAY)
    limits.keeper.saved(1)
    limits.run()
    assert old.exists()
    save(tmp_path, 2, 200, 0)
    limits.keeper.saved(200)
    assert limits.run() == 1
    assert not old.exists()


def test_copies_that_cannot_go_do_not_cause_a_check_each_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    limits = Limits(tmp_path, monkeypatch, 10_000)
    fresh = save(tmp_path, 1, 20_000, 0)
    os.utime(fresh)  # in use: it stays, and the cache stays over its limit
    limits.keeper.saved(1)
    assert limits.run() == 1
    limits.keeper.saved(99)
    assert limits.run() == 0
    limits.keeper.saved(1)
    assert limits.run() == 1


def test_a_failed_check_is_logged_and_the_next_one_still_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    limits = Limits(tmp_path, monkeypatch, 1000)

    def broken(root: Path, limit: int) -> preview_cache.Trimmed:
        raise ValueError("broken")

    with monkeypatch.context() as patch:
        patch.setattr(preview_cache, "trim", broken)
        limits.keeper.saved(1)
        limits.run()
    assert "could not be kept within their limit" in caplog.text
    limits.keeper.saved(1)
    assert limits.run() == 1


def test_no_thread_left_to_check(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    def full(work: Callable[[], None]) -> None:
        raise RuntimeError("can't start new thread")

    keeper = preview_cache.Keeper(tmp_path, start=full)
    keeper.saved(1)
    keeper.saved(1)
    assert caplog.text.count("were not checked") == 2


def test_a_settings_file_that_cannot_be_read_removes_nothing(tmp_path: Path) -> None:
    config.data_dir().mkdir(parents=True)
    (config.data_dir() / config.CONFIG_FILE).write_text('preview_limit_gb = "none"\n')
    old = save(tmp_path, 1, 100, 9 * DAY)
    preview_cache.Keeper(tmp_path, start=preview_cache.at_once).saved(1)
    assert old.exists()


def test_the_check_runs_in_the_background(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(preview_cache, "limit_bytes", lambda: 150)
    old = save(tmp_path, 1, 100, 9 * DAY)
    save(tmp_path, 2, 100, 8 * DAY)
    preview_cache.Keeper(tmp_path).saved(100)
    for _ in range(500):
        if not old.exists():
            break
        time.sleep(0.01)
    assert not old.exists()


def test_the_limit_comes_from_the_settings() -> None:
    assert preview_cache.limit_bytes() == 5 * 10**9
    config.save(config.Settings(preview_limit_gb=12))
    assert preview_cache.limit_bytes() == 12 * 10**9


def test_making_room_soon_does_not_hold_the_caller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    old = save(tmp_path, 1, 100, 9 * DAY)
    keeper = preview_cache.Keeper(tmp_path)
    assert keeper.make_room_soon(10, 30)
    assert not old.exists()
    go = threading.Event()

    def slow(root: Path, limit: int, stop: Callable[[], bool]) -> preview_cache.Trimmed:
        go.wait(30)
        raise ValueError("broken")

    monkeypatch.setattr(preview_cache, "trim", slow)
    assert not keeper.make_room_soon(10, 0.01)
    left = [one for one in threading.enumerate() if one.name == "icedepot-preview-room"]
    assert left and all(one.daemon for one in left)  # the program can end meanwhile
    go.set()
    assert keeper.make_room_soon(10, 30)  # waits for the first one, then fails too
    for one in left:
        one.join(30)  # the first one lets the other go before it writes its own line
    assert caplog.text.count("could not be kept within their limit") == 2


def test_a_new_limit_ends_the_work_for_the_earlier_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A limit saved by mistake and corrected at once: no more copies go for it."""
    paths = [save(tmp_path, n, 100, (20 - n) * DAY) for n in range(1, 11)]
    keeper = preview_cache.Keeper(tmp_path)
    removing, go, remove = threading.Event(), threading.Event(), preview_cache._remove

    def slow(copy: preview_cache.SavedCopy) -> bool | None:
        removing.set()
        go.wait(30)
        return remove(copy)

    monkeypatch.setattr(preview_cache, "_remove", slow)
    assert not keeper.make_room_soon(100, 0.01)
    assert removing.wait(30)
    assert not keeper.make_room_soon(10_000, 0.01)
    go.set()
    assert keeper.make_room_soon(10_000, 30)
    assert [path.exists() for path in paths] == [False] + [True] * 9


def test_a_check_begun_before_a_new_limit_removes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(preview_cache, "GB", 10**6)
    config.save(config.Settings(preview_limit_gb=1))
    waiting: list[Callable[[], None]] = []
    keeper = preview_cache.Keeper(tmp_path, start=waiting.append)
    copy = save(tmp_path, 1, 2 * 10**6, DAY)
    keeper.saved(100)
    assert keeper.make_room_soon(10**9, 30)
    waiting[0]()
    assert copy.exists()
