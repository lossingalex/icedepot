# SPDX-License-Identifier: Apache-2.0
"""What the access of a phone over Wi-Fi needs (specs/phone-access): the address of this computer
on the home network, the password, a brake on guessing it, and the files a phone sends.

``Sending`` keeps the files of one sending in a new folder of its own. While a file arrives, it is
in a temporary file without a name, which the system drops by itself when it is closed, also after
a crash. Only a whole file gets a name, never one that is taken: no half photo looks like a photo,
and nothing is moved or deleted (safety rule 2). The archive then reads that folder like any other.
"""

from __future__ import annotations

import enum
import ipaddress
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from collections import Counter
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import IO

from platformdirs import user_pictures_dir

from icedepot.core import file_icons, local_paths, media, plan
from icedepot.core.processes import NO_WINDOW

MACOS = "darwin"
WINDOWS = "win32"

# This computer on the home network.

HOME_NETWORKS = tuple(
    ipaddress.IPv4Network(text) for text in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
IFCONFIG = "/sbin/ifconfig"
SCUTIL = "/usr/sbin/scutil"
# An address of nobody (RFC 5737). Nothing is ever sent to it: see ``_way_out``.
NOBODY = ("192.0.2.1", 9)
# Wi-Fi and Ethernet have a broadcast address on macOS; a VPN has none.
_MAC_ADDRESS = re.compile(r"^\s+inet (\S+) netmask \S+ broadcast ", re.MULTILINE)
_MAC_NAME = re.compile(r"[A-Za-z0-9-]{1,63}")

Ask = Callable[[Sequence[str]], str]


def _ask(command: Sequence[str]) -> str:
    """What a fixed system command prints, or "" when it fails."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed arguments
            list(command),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=10,
            check=False,
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout if done.returncode == 0 else ""


def is_home_address(text: str) -> bool:
    """Whether ``text`` is an IPv4 address that homes use inside, and the internet never does."""
    try:
        address = ipaddress.IPv4Address(text)
    except ValueError:
        return False
    return any(address in network for network in HOME_NETWORKS)


def _way_out() -> str:
    """The address this computer uses towards the internet. Connecting a UDP socket only chooses
    a way: nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(NOBODY)
            return str(sock.getsockname()[0])
        except OSError:  # no network
            return ""


def _of_own_name() -> list[str]:
    try:
        found = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except (OSError, UnicodeError):
        return []
    return [str(entry[4][0]) for entry in found]


def home_addresses(
    system: str = sys.platform,
    ask: Ask = _ask,
    way_out: Callable[[], str] = _way_out,
    of_own_name: Callable[[], list[str]] = _of_own_name,
) -> list[str]:
    """The addresses of this computer on a home network, the most likely one first."""
    first = way_out()
    if system == MACOS:
        # Not by its own name: macOS would ask for the permission to use the local network.
        found = _MAC_ADDRESS.findall(ask([IFCONFIG]))
        found.sort(key=lambda address: address != first)
    else:
        found = [first, *(of_own_name() if system == WINDOWS else [])]
    return [address for address in dict.fromkeys(found) if is_home_address(address)]


def mac_name(system: str = sys.platform, ask: Ask = _ask) -> str:
    """The name of this Mac on the home network, such as ``alexs-mac-mini.local``, which an
    iPhone finds by itself. "" on other systems, where that is not certain."""
    name = ask([SCUTIL, "--get", "LocalHostName"]).strip() if system == MACOS else ""
    return f"{name.lower()}.local" if _MAC_NAME.fullmatch(name) else ""


# The password.

# Without letters and digits that look alike: 31 to the power of 4 is 923,521 passwords.
_SIGNS = "abcdefghjkmnpqrstuvwxyz23456789"
PASSWORD_LENGTHS = range(8, 65)


class PasswordError(ValueError):
    """The password cannot be used. The message says why."""


def suggested_password() -> str:
    """The password proposed for this run, such as ``ice-7kf3``: random, since a fixed one would
    be known to all. It is short, so ``Guesses`` ends the guessing long before it is found."""
    return "ice-" + "".join(secrets.choice(_SIGNS) for _ in range(4))


def checked_password(text: str) -> str:
    password = unicodedata.normalize("NFC", text.strip())
    if len(password) not in PASSWORD_LENGTHS or not password.isprintable():
        raise PasswordError(
            f"The password must have {PASSWORD_LENGTHS.start} to {PASSWORD_LENGTHS.stop - 1} "
            "letters, digits or signs."
        )
    return password


class Guesses:
    """Counts wrong passwords: after ``IN_A_ROW`` everybody waits, after ``IN_ALL`` it is over."""

    IN_A_ROW = 5
    WAIT_SECONDS = 30.0
    IN_ALL = 30

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._guard = threading.Lock()
        self._wait_until = 0.0
        self._row = 0
        self.wrong = 0

    @property
    def too_many(self) -> bool:
        return self.wrong >= self.IN_ALL

    def check(self, given: str, password: str) -> bool | None:
        """Whether ``given`` is the password. None when it was not looked at: wait first."""
        with self._guard:
            if self.too_many or self._clock() < self._wait_until:
                return None
            sent = unicodedata.normalize("NFC", given.strip())
            if secrets.compare_digest(sent.encode("utf-8", "replace"), password.encode()):
                self._row = 0
                return True
            self.wrong += 1
            self._row += 1
            if self._row >= self.IN_A_ROW:
                self._row = 0
                self._wait_until = self._clock() + self.WAIT_SECONDS
            return False


# The files a phone sends.

FOLDER = "IceDepot from phone"
KEPT_FREE = 10**9  # 1 GB of the disk stays free
COPY_BYTES = 2**20
MOST_NAME_BYTES = 200
# A photo from before digital photos, or from the future, has a wrong clock.
OLDEST_MS = 631_152_000_000  # 1990
UNNAMED = "photo"


class Refusal(enum.Enum):
    """Why a file is not taken, in words for the person with the phone."""

    NOT_A_PHOTO = "Only photos and videos can be sent."
    EMPTY = "This file is empty."
    DISK_FULL = "There is not enough free space on the computer."
    NOT_WHOLE = "This file did not arrive whole."
    NOT_WRITTEN = "The computer could not save this file."


class PhoneError(Exception):
    """A file cannot be taken."""

    def __init__(self, why: Refusal) -> None:
        super().__init__(why.value)
        self.why = why


def pictures_folder() -> Path:
    """Where the files of a phone go: a folder in the user's Pictures."""
    return Path(user_pictures_dir()) / FOLDER


def _free(folder: Path) -> int:
    """The free space where ``folder`` is, or will be."""
    there = next(one for one in (folder, *folder.parents) if one.exists())
    return shutil.disk_usage(there).free


def file_name(given: str) -> str:
    """The name to save a sent file under: its last part, without what a file name cannot hold.
    Raises PhoneError when it is not the name of a photo or a video."""
    name = unicodedata.normalize("NFC", given.replace("\\", "/")).rpartition("/")[2]
    name = "".join(char for char in name if unicodedata.category(char)[0] != "C")
    name = local_paths.windows_name(name).strip().lstrip(".")
    if file_icons.icon_for(name) not in ("photo", "video"):
        raise PhoneError(Refusal.NOT_A_PHOTO)
    stem, suffix = Path(name).stem, Path(name).suffix
    while len((stem + suffix).encode()) > MOST_NAME_BYTES:
        stem = stem[:-1]
    return (stem.rstrip() or UNNAMED) + suffix


@dataclass(frozen=True)
class Arrived:
    """A file that arrived whole. ``place``: whether it says where it was taken, None when that
    is not known (a video, or a photo that cannot be read)."""

    name: str
    size: int
    place: bool | None = None

    @property
    def type(self) -> str:
        """The type as people write it: ``HEIC``, ``JPEG``, ``MOV``."""
        ending = Path(self.name).suffix[1:].upper()
        return {"JPG": "JPEG", "JPE": "JPEG", "HEIF": "HEIC", "TIF": "TIFF"}.get(ending, ending)


def _write(handle: IO[bytes], data: bytes) -> None:
    """Write all of ``data``: a file without a buffer may take a part of it only."""
    left = memoryview(data)
    while left:
        left = left[handle.write(left) :]


class Arriving:
    """One file on its way. ``write`` its bytes, then ``done``. ``cut`` always, at the end: what
    has no name yet is gone then."""

    def __init__(self, sending: Sending, name: str, handle: IO[bytes], size: int) -> None:
        self._sending = sending
        self._name = name
        self._handle = handle
        self._size = size
        self._written = 0

    def write(self, data: bytes) -> None:
        if self._written + len(data) > self._size:
            raise PhoneError(Refusal.NOT_WHOLE)
        try:
            _write(self._handle, data)
        except OSError:
            raise PhoneError(Refusal.NOT_WRITTEN) from None
        self._written += len(data)

    def done(self, modified_ms: int = 0) -> Arrived:
        """The file is whole, and on the disk under its name. Raises PhoneError when it is not."""
        if self._written != self._size:
            raise PhoneError(Refusal.NOT_WHOLE)
        try:
            path = self._sending.keep(self._name, self._handle)
        except OSError:
            raise PhoneError(Refusal.NOT_WRITTEN) from None
        if OLDEST_MS <= modified_ms <= time.time() * 1000:
            with suppress(OSError):  # the date of a file is no reason to refuse it
                os.utime(path, ns=(modified_ms * 10**6, modified_ms * 10**6))
        arrived = Arrived(path.name, self._size, media.has_place(path))
        self._sending.count(arrived)
        return arrived

    def cut(self) -> None:
        with suppress(OSError):
            self._handle.close()


class Sending:
    """The files one phone sends in one go, in a new folder of ``root``."""

    def __init__(
        self,
        root: Path,
        now: datetime | None = None,
        free: Callable[[Path], int] = _free,
    ) -> None:
        self.id = secrets.token_hex(8)
        self.at = now or datetime.now()
        self._root = root
        self._free = free
        self._guard = threading.Lock()
        self._folder: Path | None = None
        self._taken: set[str] = set()
        self._empty: dict[str, Path] = {}  # by the name it was meant for
        self._arrived: list[Arrived] = []

    @property
    def folder(self) -> Path | None:
        """Where the files are. None until the first one comes."""
        return self._folder

    @property
    def arrived(self) -> tuple[Arrived, ...]:
        with self._guard:
            return tuple(self._arrived)

    def _make_folder(self) -> Path:
        # A dot, since Windows has no colon in names and the Mac shows one as a slash.
        name = f"{self.at:%Y-%m-%d %H.%M.%S}"
        self._root.mkdir(parents=True, exist_ok=True)
        number = 1
        while True:
            folder = self._root / (name if number == 1 else f"{name} ({number})")
            try:
                folder.mkdir()
                return folder
            except FileExistsError:
                number += 1

    def _open(self, folder: Path, name: str) -> tuple[Path, IO[bytes]]:
        """A new file for ``name``, with a number when the name is taken. A file that could not be
        filled at an earlier try is used again."""
        path = self._empty.pop(name, None)
        if path is not None and path.is_file() and not path.stat().st_size:
            return path, path.open("r+b", buffering=0)
        number = 1
        while True:
            one = name if number == 1 else plan.numbered_key(name, number)
            number += 1
            if one.casefold() in self._taken:
                continue
            self._taken.add(one.casefold())
            with suppress(FileExistsError):
                return folder / one, (folder / one).open("xb", buffering=0)

    def receive(self, given: str, size: int) -> Arriving:
        """Begin to take a file of ``size`` bytes. Raises PhoneError."""
        name = file_name(given)
        if size <= 0:
            raise PhoneError(Refusal.EMPTY)
        with self._guard:
            try:
                # Twice, since it is copied once it is whole.
                if self._free(self._root) - 2 * size < KEPT_FREE:
                    raise PhoneError(Refusal.DISK_FULL)
                if self._folder is None:
                    self._folder = self._make_folder()
                # On the same disk, but not in the folder that is archived.
                handle = tempfile.TemporaryFile(  # noqa: SIM115 - Arriving closes it
                    dir=self._root, buffering=0, prefix="arriving ", suffix=".part"
                )
            except OSError:
                raise PhoneError(Refusal.NOT_WRITTEN) from None
        return Arriving(self, name, handle, size)

    def keep(self, name: str, whole: IO[bytes]) -> Path:
        """Copy a whole file to its place, on the disk for good. Raises OSError; an empty file is
        left then, which the next try fills."""
        with self._guard:
            assert self._folder is not None  # noqa: S101 - ``receive`` made it
            path, handle = self._open(self._folder, name)
        with handle:
            try:
                whole.seek(0)
                while data := whole.read(COPY_BYTES):
                    _write(handle, data)
                os.fsync(handle.fileno())
            except OSError:
                with suppress(OSError):
                    handle.truncate(0)
                with self._guard:
                    self._empty[name] = path
                raise
        return path

    def count(self, arrived: Arrived) -> None:
        with self._guard:
            self._arrived.append(arrived)


def types(files: Sequence[Arrived]) -> list[tuple[str, int]]:
    """How many files of each type, most first: ``[("JPEG", 10), ("MOV", 2)]``."""
    return Counter(one.type for one in files).most_common()


def without_place(files: Sequence[Arrived]) -> int:
    """How many photos do not say where they were taken."""
    return sum(1 for one in files if one.place is False)
