# SPDX-License-Identifier: Apache-2.0
"""Windows paths: long paths, files in use and names Windows does not allow.

specs/folder-scan and specs/restore-downloads. Text handling is tested for Windows on every
system; the tests that open real long paths run on Windows only (CI has a Windows runner).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from icedepot.core import local_paths
from icedepot.core.local_paths import extended, plain, windows_name

WIN = "win32"


def test_short_paths_and_other_systems_are_left_alone() -> None:
    assert extended("C:\\Users\\me\\a.jpg", WIN) == "C:\\Users\\me\\a.jpg"
    long = "/home/me/" + "a" * 300
    assert extended(long, "linux") == long
    assert extended(long, "darwin") == long


def test_long_windows_path_gets_the_prefix() -> None:
    long = "C:\\Users\\me\\" + "\\".join(["folder"] * 40) + "\\a.jpg"
    assert extended(long, WIN) == "\\\\?\\" + long


def test_long_path_is_normalized_before_the_prefix() -> None:
    long = "C:/Users/me/" + "/".join(["folder"] * 40) + "/./x/../a.jpg"
    got = extended(long, WIN)
    assert got.startswith("\\\\?\\C:\\Users\\me\\folder\\")
    assert "/" not in got and "\\.\\" not in got and ".." not in got
    assert got.endswith("\\folder\\a.jpg")


def test_long_network_path_gets_the_unc_prefix() -> None:
    long = "\\\\server\\share\\" + "\\".join(["folder"] * 40) + "\\a.jpg"
    assert extended(long, WIN) == "\\\\?\\UNC\\server\\share\\" + long[len("\\\\server\\share\\") :]


def test_prefixed_and_relative_paths_are_left_alone() -> None:
    prefixed = "\\\\?\\C:\\" + "a" * 300
    assert extended(prefixed, WIN) == prefixed
    relative = "folder\\" + "a" * 300
    assert extended(relative, WIN) == relative
    device = "\\\\.\\" + "a" * 300
    assert extended(device, WIN) == device


def test_plain_removes_the_prefix() -> None:
    assert plain("\\\\?\\C:\\Users\\a.jpg") == "C:\\Users\\a.jpg"
    assert plain("\\\\?\\UNC\\server\\share\\a.jpg") == "\\\\server\\share\\a.jpg"
    assert plain("/home/me/a.jpg") == "/home/me/a.jpg"


def test_long_path_keeps_short_path_objects() -> None:
    path = Path("a.jpg")
    assert local_paths.long_path(path, WIN) is path


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("IMG_0001.jpg", "IMG_0001.jpg"),
        ("été 2019.jpg", "été 2019.jpg"),
        ("📷 beach.heic", "📷 beach.heic"),
        ("a:b.jpg", "a_b.jpg"),
        ('who? "me" <you>|*.txt', "who_ _me_ _you___.txt"),
        ("back\\slash", "back_slash"),
        ("tab\there", "tab_here"),
        ("ends with dot.", "ends with dot_"),
        ("ends with space ", "ends with space_"),
        ("dots..", "dots__"),
        ("CON", "CON_"),
        ("con.txt", "con_.txt"),
        ("Nul.tar.gz", "Nul_.tar.gz"),
        ("COM1.jpg", "COM1_.jpg"),
        ("lpt9", "lpt9_"),
        ("COM¹", "COM¹_"),
        ("CONSOLE.txt", "CONSOLE.txt"),
        ("aux file.txt", "aux file.txt"),
        ("", "_"),
    ],
)
def test_windows_names(name: str, expected: str) -> None:
    assert windows_name(name) == expected


def test_names_change_only_on_windows() -> None:
    assert local_paths.local_name("a:b.jpg", "darwin") == "a:b.jpg"
    assert local_paths.local_name("a:b.jpg", "linux") == "a:b.jpg"
    assert local_paths.local_name("a:b.jpg", WIN) == "a_b.jpg"


def test_in_use_is_told_in_plain_words() -> None:
    error = OSError(13, "Permission denied")
    error.winerror = 32  # type: ignore[attr-defined]
    assert local_paths.in_use(error)
    assert local_paths.read_problem(error) == local_paths.IN_USE
    locked = OSError(13, "Permission denied")
    locked.winerror = 33  # type: ignore[attr-defined]
    assert local_paths.in_use(locked)
    plain_error = OSError(13, "Permission denied")
    assert not local_paths.in_use(plain_error)
    assert local_paths.read_problem(plain_error) == "Permission denied"


def test_plain_permission_denied_on_windows_asks_windows_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[str] = []

    def answer(code: int) -> None:
        monkeypatch.setattr(local_paths, "windows_open_error", lambda p: asked.append(p) or code)

    denied = PermissionError(13, "Permission denied", "C:\\mail\\box.pst")
    answer(local_paths.SHARING_VIOLATION)
    assert local_paths.in_use(denied, WIN)
    assert asked[0] == "C:\\mail\\box.pst"
    answer(local_paths.LOCK_VIOLATION)
    assert local_paths.in_use(denied, WIN)
    answer(5)  # access denied: a real permission problem
    assert not local_paths.in_use(denied, WIN)
    asked.clear()
    assert not local_paths.in_use(denied, "darwin")
    assert not local_paths.in_use(PermissionError(13, "Permission denied"), WIN)
    assert not local_paths.in_use(FileNotFoundError(2, "No such file", "x"), WIN)
    assert asked == []


def test_windows_open_error_is_zero_elsewhere(tmp_path: Path) -> None:
    (tmp_path / "a.jpg").write_bytes(b"abc")
    assert local_paths.windows_open_error(str(tmp_path / "a.jpg")) == 0


@pytest.mark.skipif(sys.platform != "win32", reason="real long paths: Windows only")
def test_real_long_path_on_windows(tmp_path: Path) -> None:
    deep = tmp_path.joinpath(*["a folder with a long name"] * 12)
    assert len(str(deep)) > 260
    local_paths.long_path(deep).mkdir(parents=True)
    target = deep / "photo.jpg"
    local_paths.long_path(target).write_bytes(b"abc")
    assert local_paths.long_path(target).read_bytes() == b"abc"
    assert local_paths.resolved(target).is_relative_to(local_paths.resolved(tmp_path))
