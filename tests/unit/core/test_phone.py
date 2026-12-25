# SPDX-License-Identifier: Apache-2.0
"""What the access of a phone needs: specs/phone-access. Temporary folders, no network."""

from __future__ import annotations

import errno
import io
import os
import re
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import IO, Any

import pytest

from icedepot.core import phone
from tests.media_fixtures import photo

IFCONFIG = """lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384
\tinet 127.0.0.1 netmask 0xff000000
en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet6 fe80::1c2b%en0 prefixlen 64 secured scopeid 0xb
\tinet 192.168.1.20 netmask 0xffffff00 broadcast 192.168.1.255
en5: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet 10.0.0.5 netmask 0xffffff00 broadcast 10.0.0.255
en6: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet 169.254.10.10 netmask 0xffff0000 broadcast 169.254.255.255
utun3: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST> mtu 1380
\tinet 10.8.0.2 --> 10.8.0.2 netmask 0xffffffff
"""


def answers(text: str) -> phone.Ask:
    def ask(command: Sequence[str]) -> str:
        return text

    return ask


# --- The computer on the home network -----------------------------------------------


@pytest.mark.parametrize(
    ("text", "home"),
    [
        ("192.168.1.20", True),
        ("10.0.0.5", True),
        ("172.16.0.1", True),
        ("172.32.0.1", False),
        ("127.0.0.1", False),
        ("169.254.1.1", False),
        ("100.64.0.1", False),
        ("8.8.8.8", False),
        ("::1", False),
        ("::ffff:192.168.1.20", False),
        ("", False),
        ("evil.example", False),
    ],
)
def test_home_addresses_only(text: str, home: bool) -> None:
    assert phone.is_home_address(text) is home


def test_a_mac_lists_its_wifi_and_ethernet_but_no_vpn() -> None:
    found = phone.home_addresses("darwin", answers(IFCONFIG), lambda: "10.0.0.5")
    assert found == ["10.0.0.5", "192.168.1.20"]  # the one towards the internet first
    # With a VPN on, the way to the internet is the VPN: the phone is not there.
    behind_vpn = phone.home_addresses("darwin", answers(IFCONFIG), lambda: "10.8.0.2")
    assert behind_vpn == ["192.168.1.20", "10.0.0.5"]


def test_windows_adds_the_addresses_of_its_name() -> None:
    names = lambda: ["192.168.56.1", "192.168.1.20"]  # noqa: E731
    found = phone.home_addresses("win32", answers(""), lambda: "192.168.1.20", names)
    assert found == ["192.168.1.20", "192.168.56.1"]


def test_no_home_network() -> None:
    assert phone.home_addresses("linux", answers(""), lambda: "") == []
    assert phone.home_addresses("linux", answers(""), lambda: "203.0.113.7") == []


def test_the_way_out_is_an_address_or_nothing() -> None:
    assert isinstance(phone._way_out(), str)


def test_name_of_a_mac() -> None:
    assert phone.mac_name("darwin", answers("Anna-Mac-mini\n")) == "anna-mac-mini.local"
    assert phone.mac_name("darwin", answers("")) == ""
    assert phone.mac_name("darwin", answers("two words\n")) == ""
    assert phone.mac_name("linux", answers("pc\n")) == ""


def test_a_missing_command_is_no_answer() -> None:
    assert phone._ask(["/no/such/command"]) == ""


# --- The password -------------------------------------------------------------------


def test_a_new_password_each_time() -> None:
    found = {phone.suggested_password() for _ in range(50)}
    assert len(found) > 45
    for one in found:
        assert phone.checked_password(one) == one
        assert re.fullmatch(r"ice-[a-hj-km-np-z2-9]{4}", one)  # none that looks like another


@pytest.mark.parametrize("text", ["", "abc", "1234567", "x" * 65, "        ", "12345\x0078"])
def test_password_that_cannot_be_used(text: str) -> None:
    with pytest.raises(phone.PasswordError, match="8 to 64"):
        phone.checked_password(text)


def test_spaces_around_a_password_do_not_count() -> None:
    assert phone.checked_password("  icedepot-wifi ") == "icedepot-wifi"


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_guessing_is_slow() -> None:
    clock = Clock()
    guesses = phone.Guesses(clock)
    assert [guesses.check("no", "right-one") for _ in range(5)] == [False] * 5
    assert guesses.check("right-one", "right-one") is None  # also the right one waits
    clock.now += phone.Guesses.WAIT_SECONDS
    assert guesses.check(" right-one ", "right-one") is True
    assert guesses.wrong == 5


def test_guessing_ends() -> None:
    clock = Clock()
    guesses = phone.Guesses(clock)
    while not guesses.too_many:
        guesses.check("no", "right-one")
        clock.now += 10
    assert guesses.wrong == phone.Guesses.IN_ALL
    clock.now += 1000
    assert guesses.check("right-one", "right-one") is None


def test_a_right_password_starts_the_row_again() -> None:
    guesses = phone.Guesses(Clock())
    for _ in range(3):
        for _ in range(4):
            assert guesses.check("no", "right-one") is False
        assert guesses.check("right-one", "right-one") is True


def test_an_odd_password_is_only_wrong() -> None:
    assert phone.Guesses(Clock()).check("\ud800é", "right-one") is False


# --- The files ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "name"),
    [
        ("IMG_0001.HEIC", "IMG_0001.HEIC"),
        ("../../evil.jpg", "evil.jpg"),
        ("C:\\Users\\x\\evil.jpg", "evil.jpg"),
        ("/etc/evil.jpg", "evil.jpg"),
        (".hidden.jpg", "hidden.jpg"),
        ("a\u202egpj.jpg", "agpj.jpg"),
        ("line\nbreak.mov", "linebreak.mov"),
    ],
)
def test_file_names(given: str, name: str) -> None:
    assert phone.file_name(given) == name


@pytest.mark.parametrize("given", ["CON.jpg", "a:b.jpg", "a?.jpg", "end .jpg"])
def test_names_windows_cannot_hold_are_changed(given: str) -> None:
    found = phone.file_name(given)
    assert found.endswith(".jpg")
    assert not set(found) & set(':?*"<>|')
    assert found != "CON.jpg"


def test_a_long_name_keeps_its_type() -> None:
    found = phone.file_name("é" * 400 + ".HEIC")
    assert found.endswith(".HEIC")
    assert len(found.encode()) <= phone.MOST_NAME_BYTES


@pytest.mark.parametrize("given", ["notes.pdf", "run.exe", "noending", "", "..", ".jpg", "x.html"])
def test_only_photos_and_videos(given: str) -> None:
    with pytest.raises(phone.PhoneError, match="Only photos"):
        phone.file_name(given)


def plenty(_: Path) -> int:
    return 10**12


def sending(root: Path) -> phone.Sending:
    return phone.Sending(root, datetime(2026, 12, 25, 18, 5, 9), plenty)


def take(one: phone.Sending, name: str, content: bytes, modified: int = 0) -> phone.Arrived:
    arriving = one.receive(name, len(content))
    arriving.write(content)
    return arriving.done(modified)


def test_files_go_to_a_new_folder(tmp_path: Path) -> None:
    root = tmp_path / "Pictures" / phone.FOLDER
    one = sending(root)
    assert one.folder is None
    assert not root.exists()  # nothing is made before a file comes
    arrived = take(one, "IMG_1.HEIC", b"heic", 1_700_000_000_000)
    assert one.folder == root / "2026-12-25 18.05.09"
    path = one.folder / "IMG_1.HEIC"
    assert path.read_bytes() == b"heic"
    assert path.stat().st_mtime == 1_700_000_000
    assert (arrived.name, arrived.size, arrived.type) == ("IMG_1.HEIC", 4, "HEIC")
    assert one.arrived == (arrived,)


def test_a_second_sending_of_the_same_second_gets_its_own_folder(tmp_path: Path) -> None:
    one, two = sending(tmp_path), sending(tmp_path)
    take(one, "a.jpg", b"1")
    take(two, "a.jpg", b"2")
    assert two.folder == tmp_path / "2026-12-25 18.05.09 (2)"
    assert one.folder is not None
    assert (one.folder / "a.jpg").read_bytes() == b"1"


def test_two_files_with_one_name(tmp_path: Path) -> None:
    one = sending(tmp_path)
    names = [take(one, name, name.encode()).name for name in ("a.jpg", "a.jpg", "A.JPG")]
    assert names == ["a.jpg", "a (2).jpg", "A (3).JPG"]


def test_never_over_a_file_that_is_there(tmp_path: Path) -> None:
    one = sending(tmp_path)
    take(one, "a.jpg", b"1")
    assert one.folder is not None
    (one.folder / "b.jpg").write_bytes(b"mine")
    assert take(one, "b.jpg", b"new").name == "b (2).jpg"
    assert (one.folder / "b.jpg").read_bytes() == b"mine"


def photos_in(root: Path) -> list[str]:
    return sorted(path.name for path in root.rglob("*.jpg"))


def test_no_half_file_has_the_name_of_a_photo(tmp_path: Path) -> None:
    one = sending(tmp_path)
    arriving = one.receive("a.jpg", 10)
    arriving.write(b"half")
    # What a crash now would leave, and what archiving the folder on the computer would find.
    assert photos_in(tmp_path) == []
    if os.name != "nt":
        assert [path for path in tmp_path.rglob("*") if path.is_file()] == []
    with pytest.raises(phone.PhoneError, match="whole"):
        arriving.done()
    arriving.cut()
    arriving.cut()  # a second time does nothing
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []
    assert one.arrived == ()
    assert take(one, "a.jpg", b"0123456789").name == "a.jpg"


def test_photos_of_one_name_with_one_cut(tmp_path: Path) -> None:
    """An iPhone can call every photo ``image.jpg``."""
    one = sending(tmp_path)
    take(one, "image.jpg", b"first")
    one.receive("image.jpg", 10).cut()
    take(one, "image.jpg", b"second")
    assert photos_in(tmp_path) == ["image (2).jpg", "image.jpg"]
    assert all(path.stat().st_size for path in tmp_path.rglob("*.jpg"))


def test_the_disk_is_full_at_the_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    one = sending(tmp_path)
    take(one, "a.jpg", b"first")
    arriving = one.receive("a.jpg", 10)
    arriving.write(b"0123456789")
    real = phone._write

    def full(handle: IO[bytes], data: bytes) -> None:
        real(handle, data[:4])
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(phone, "_write", full)
    with pytest.raises(phone.PhoneError, match="could not save"):
        arriving.done()
    arriving.cut()
    assert one.folder is not None
    left = one.folder / "a (2).jpg"
    assert left.read_bytes() == b""  # no half photo, and the room is given back
    monkeypatch.undo()
    assert take(one, "a.jpg", b"0123456789").name == left.name  # it is used again
    assert photos_in(tmp_path) == ["a (2).jpg", "a.jpg"]


def test_an_emptied_file_filled_by_somebody_else_is_left_alone(tmp_path: Path) -> None:
    one = sending(tmp_path)
    take(one, "b.jpg", b"1")
    assert one.folder is not None
    path = one.folder / "a.jpg"
    path.write_bytes(b"mine")
    one._empty["a.jpg"] = path
    assert take(one, "a.jpg", b"new").name == "a (2).jpg"
    assert path.read_bytes() == b"mine"


def test_a_write_in_parts() -> None:
    class Slow(io.BytesIO):
        def write(self, data: Any) -> int:
            return super().write(bytes(data)[:3])

    handle = Slow()
    phone._write(handle, b"0123456789")
    assert handle.getvalue() == b"0123456789"


def test_more_than_was_said_is_refused(tmp_path: Path) -> None:
    arriving = sending(tmp_path).receive("a.jpg", 3)
    with pytest.raises(phone.PhoneError, match="whole"):
        arriving.write(b"four")
    arriving.cut()


def test_an_empty_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(phone.PhoneError, match="empty"):
        sending(tmp_path).receive("a.jpg", 0)


def test_some_room_stays_free(tmp_path: Path) -> None:
    one = phone.Sending(tmp_path / "new", free=lambda _: phone.KEPT_FREE + 199)
    with pytest.raises(phone.PhoneError, match="free space"):
        one.receive("a.jpg", 100)
    assert not (tmp_path / "new").exists()
    assert one.receive("a.jpg", 99)


def test_the_real_free_space_of_a_folder_to_come(tmp_path: Path) -> None:
    assert phone._free(tmp_path / "not" / "yet") > 0


@pytest.mark.skipif(os.name == "nt" or os.getuid() == 0, reason="needs a folder one cannot write")
def test_a_folder_that_cannot_be_written(tmp_path: Path) -> None:
    tmp_path.chmod(0o500)
    try:
        with pytest.raises(phone.PhoneError, match="could not save"):
            sending(tmp_path / "new").receive("a.jpg", 1)
    finally:
        tmp_path.chmod(0o700)


def test_a_file_where_the_folder_should_be(tmp_path: Path) -> None:
    (tmp_path / "new").write_bytes(b"")
    with pytest.raises(phone.PhoneError, match="could not save"):
        sending(tmp_path / "new").receive("a.jpg", 1)


@pytest.mark.parametrize("modified", [0, 1000, 99_999_999_999_999])
def test_a_date_that_cannot_be_right_is_left_out(tmp_path: Path, modified: int) -> None:
    one = sending(tmp_path)
    take(one, "a.jpg", b"1", modified)
    assert one.folder is not None
    assert (one.folder / "a.jpg").stat().st_mtime > 1_700_000_000


def test_types_and_photos_without_a_place(tmp_path: Path) -> None:
    here = ((7.0, 53.0, 24.0), "N", (98.0, 23.0, 52.8), "E")
    with_place = photo(tmp_path / "in" / "a.jpg", gps=here).read_bytes()
    without = photo(tmp_path / "in" / "b.jpg").read_bytes()
    one = sending(tmp_path / "out")
    take(one, "a.jpg", with_place)
    take(one, "b.jpeg", without)
    take(one, "broken.jpg", b"no picture")
    take(one, "c.mov", b"a video")
    assert [file.place for file in one.arrived] == [True, False, None, None]
    assert phone.types(one.arrived) == [("JPEG", 3), ("MOV", 1)]
    assert phone.without_place(one.arrived) == 1


def test_the_folder_is_in_the_pictures() -> None:
    assert phone.pictures_folder().name == "IceDepot from phone"
