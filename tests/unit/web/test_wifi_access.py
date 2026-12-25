# SPDX-License-Identifier: Apache-2.0
"""The switch for a phone over Wi-Fi: specs/phone-access, specs/settings-page and
specs/local-web-server. Real connections, over this computer's own loopback addresses only."""

from __future__ import annotations

import logging
import re
import socket
import sys
import time
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient

from icedepot.core import config, phone
from icedepot.web import phone as web_phone
from icedepot.web import wifi
from icedepot.web.app import create_app
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from icedepot.web.wifi import WifiAccess
from tests import fakes
from tests.unit.web.test_shell import words

LOOPBACK = "127.0.0.1"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind((LOOPBACK, 0))
        return int(sock.getsockname()[1])


class Computer:
    """IceDepot on the computer. Its "home network" is loopback."""

    def __init__(self, tmp_path: Path, port: int) -> None:
        self.settings = ServerSettings(port=port)
        self.addresses = [LOOPBACK]
        self.app = create_app(
            self.settings,
            overview=fakes.overview(),
            home_addresses=lambda: self.addresses,
            phone_folder=lambda: tmp_path / "from phone",
        )
        self.access: WifiAccess = self.app.state.wifi
        self.browser = TestClient(self.app, base_url=f"http://{LOOPBACK}:{port}")
        self.browser.cookies.set(TOKEN_COOKIE, self.settings.token)
        self.url = f"http://{LOOPBACK}:{port}"

    def page(self) -> str:
        html = self.browser.get("/settings").text
        found = re.search(r'<section class="card" id="phone".*?</section>', html, re.DOTALL)
        assert found
        return found[0]

    @property
    def password(self) -> str:
        found = re.search(r'name="password"[^>]* value="([^"]*)"', self.page())
        assert found
        return found[1]

    def switch(self, **fields: str) -> str:
        """Press the button; what Settings says then."""
        fields = {"csrf": csrf_token(self.settings.token), **fields}
        answer = self.browser.post("/settings/phone", data=fields)
        assert answer.status_code == 200
        assert str(answer.url).endswith("/settings#phone")
        return words(self.page())


@pytest.fixture
def computer(tmp_path: Path) -> Iterator[Computer]:
    one = Computer(tmp_path, free_port())
    yield one
    one.access.turn_off()


def phone_at(url: str) -> httpx.Client:
    return httpx.Client(base_url=url, timeout=10, headers={"accept": "text/html"}, trust_env=False)


def sign_in(client: httpx.Client, password: str) -> int:
    return int(client.post("/sign-in", data={"password": password}).status_code)


def refused(url: str) -> bool:
    try:
        phone_at(url).get("/")
    except httpx.TransportError:
        return True
    return False


def test_off_at_the_start(computer: Computer) -> None:
    text = words(computer.page())
    assert "Your phone over Wi-Fi Off" in text
    assert "not encrypted" in text  # before it is on
    assert re.fullmatch(r"ice-\w{4}", computer.password)
    assert refused(computer.url)
    assert "Wi-Fi on" not in computer.browser.get("/").text


def test_on_then_off(computer: Computer) -> None:
    password = computer.password
    text = computer.switch(switch="on", password=password)
    assert "Your phone over Wi-Fi On" in text
    assert computer.url in text
    assert password in text
    assert "No device has signed in yet." in text
    for path in ("/", "/library", "/health"):
        assert "Wi-Fi on" in words(computer.browser.get(path).text)
    assert "Wi-Fi access is on" in computer.browser.get("/").text  # on a small screen

    with phone_at(computer.url) as client:
        assert client.get("/").status_code == 303
        assert sign_in(client, "wrong-one") == 403
        assert sign_in(client, password) == 303
        assert client.get("/").status_code == 200
        assert client.get("/settings").status_code == 404
        text = words(computer.page())
        assert "1 sign-in so far" in text
        assert LOOPBACK in text
        assert "1 wrong password so far." in text

        assert "Your phone over Wi-Fi Off" in computer.switch()
        assert refused(computer.url)

        # On again: the old sign-in is worth nothing.
        computer.switch(switch="on", password=password)
        assert client.get("/").status_code == 303


def test_a_file_over_a_real_connection(computer: Computer, tmp_path: Path) -> None:
    computer.switch(switch="on", password="my-own-password")
    with phone_at(computer.url) as client:
        assert sign_in(client, "my-own-password") == 303
        found = re.search(r'name="csrf" value="([^"]+)"', client.get("/").text)
        assert found
        headers = {"X-IceDepot-Csrf": found[1]}
        number = client.post("/send", headers=headers).json()["id"]
        body = bytes(range(256)) * 20_000
        address = f"/send/{number}/file?name=IMG_1.HEIC&modified=1700000000000&size="
        answer = client.post(address + str(len(body)), content=body, headers=headers)
        assert answer.json() == {"name": "IMG_1.HEIC"}
    # The connection ends in the middle of the second one.
    with socket.create_connection((LOOPBACK, computer.settings.port)) as sock:
        cookie = "; ".join(f"{name}={value}" for name, value in client.cookies.items())
        head = (
            f"POST {address.replace('IMG_1', 'IMG_2')}1000 HTTP/1.1\r\nHost: {LOOPBACK}:"
            f"{computer.settings.port}\r\nCookie: {cookie}\r\nX-IceDepot-Csrf: {found[1]}\r\n"
            "Content-Length: 1000\r\n\r\n"
        )
        sock.sendall(head.encode() + b"half")
    computer.switch()  # it waits until the server has ended
    (whole,) = [path for path in (tmp_path / "from phone").rglob("*") if path.is_file()]
    assert whole.read_bytes() == body
    assert whole.stat().st_mtime == 1_700_000_000


def signed_in(computer: Computer) -> tuple[str, str]:
    """(cookies, the number of a sending with what the page's script needs)."""
    computer.switch(switch="on", password="my-own-password")
    with phone_at(computer.url) as client:
        assert sign_in(client, "my-own-password") == 303
        found = re.search(r'name="csrf" value="([^"]+)"', client.get("/").text)
        assert found
        number = client.post("/send", headers={"X-IceDepot-Csrf": found[1]}).json()["id"]
        cookies = "; ".join(f"{name}={value}" for name, value in client.cookies.items())
    return f"Cookie: {cookies}\r\nX-IceDepot-Csrf: {found[1]}\r\n", number


def ask(computer: Computer, start: str, headers: str = "", body: bytes = b"") -> socket.socket:
    sock = socket.create_connection((LOOPBACK, computer.settings.port), timeout=10)
    host = f"Host: {LOOPBACK}:{computer.settings.port}\r\n"
    sock.sendall(f"{start} HTTP/1.1\r\n{host}{headers}".encode() + body)
    return sock


def ended(sock: socket.socket) -> bytes:
    """What came until the server closed the connection."""
    found = b""
    with sock, suppress(ConnectionError):
        while part := sock.recv(65_536):
            found += part
    return found


def test_a_phone_that_goes_silent(
    computer: Computer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(web_phone, "SILENT_SECONDS", 0.3)
    monkeypatch.setattr(wifi, "REQUEST_SECONDS", 0.1)  # not for a photo on its way
    headers, number = signed_in(computer)
    start = f"POST /send/{number}/file?name=IMG_1.HEIC&size=1000"
    answer = ended(ask(computer, start, f"{headers}Content-Length: 1000\r\n\r\n", b"half"))
    assert b"422" in answer.split(b"\r\n")[0]
    assert b"did not arrive whole" in answer
    assert [path for path in (tmp_path / "from phone").rglob("*") if path.is_file()] == []


@pytest.mark.parametrize(
    ("start", "headers"),
    [
        ("GET /sign-in", ""),  # never finished
        ("POST /sign-in", "Content-Length: 100\r\n\r\npass"),
        ("GET /sign-in", "\r\n"),  # answered, then nothing
        ("POST /send/x/file", "Content-Length: 100\r\n\r\nabc"),  # not signed in
    ],
)
def test_a_connection_that_asks_for_nothing_is_closed(
    computer: Computer, monkeypatch: pytest.MonkeyPatch, start: str, headers: str
) -> None:
    monkeypatch.setattr(wifi, "REQUEST_SECONDS", 0.2)
    monkeypatch.setattr(wifi, "REST_SECONDS", 0.2)
    computer.switch(switch="on", password="my-own-password")
    began = time.monotonic()
    ended(ask(computer, start, headers))
    assert time.monotonic() - began < 4


def test_connections_have_a_limit(computer: Computer) -> None:
    computer.switch(switch="on", password="my-own-password")
    address = (LOOPBACK, computer.settings.port)
    idle = [socket.create_connection(address, timeout=10) for _ in range(wifi.MOST_AT_ONCE)]
    try:
        with phone_at(computer.url) as client, pytest.raises(httpx.TransportError):
            client.get("/sign-in")
    finally:
        for sock in idle:
            sock.close()
    with phone_at(computer.url) as client:
        for _ in range(50):  # until the server has seen that they are closed
            with suppress(httpx.TransportError):
                assert client.get("/sign-in").status_code == 200
                return
            time.sleep(0.1)
    pytest.fail("no connection is taken any more")


def test_nothing_is_kept_of_a_body_without_a_length(computer: Computer) -> None:
    computer.switch(switch="on", password="my-own-password")
    chunked = "Content-Length: 5\r\nTransfer-Encoding: chunked\r\n\r\n"
    with ask(computer, "POST /sign-in", chunked, b"5\r\nhello\r\n") as sock:
        assert b" 411 " in sock.recv(1000)


@pytest.mark.parametrize("password", ["abc", "", "x" * 65])
def test_a_password_that_cannot_be_used(computer: Computer, password: str) -> None:
    text = computer.switch(switch="on", password=password)
    assert "The password must have 8 to 64" in text
    assert "Wi-Fi Off" in text
    assert refused(computer.url)


def test_not_on_a_home_network(computer: Computer) -> None:
    computer.addresses = []
    text = computer.switch(switch="on", password="my-own-password")
    assert "not on a home network" in text
    assert not computer.access.on


def test_a_port_that_is_taken(computer: Computer) -> None:
    with socket.socket() as sock:
        sock.bind((LOOPBACK, computer.settings.port))
        sock.listen()
        text = computer.switch(switch="on", password="my-own-password")
    assert "could not listen" in text
    assert "Wi-Fi Off" in text
    assert "Wi-Fi On" in computer.switch(switch="on", password="my-own-password")


@pytest.mark.skipif(sys.platform == "darwin", reason="a Mac has one loopback address only")
def test_one_of_several_addresses(computer: Computer) -> None:
    computer.addresses = [LOOPBACK, "127.0.0.2"]
    assert "<option>127.0.0.2</option>" in computer.page()
    computer.switch(switch="on", password="my-own-password", address="127.0.0.2")
    assert refused(computer.url)  # that address only
    with phone_at(computer.url.replace(LOOPBACK, "127.0.0.2")) as client:
        assert client.get("/sign-in").status_code == 200
        wrong_host = client.get(
            "/sign-in", headers={"host": f"{LOOPBACK}:{computer.settings.port}"}
        )
        assert wrong_host.status_code == 400


def test_an_address_that_is_not_ours_is_not_taken(computer: Computer) -> None:
    computer.switch(switch="on", password="my-own-password", address="0.0.0.0")  # noqa: S104
    assert computer.access.view().address == LOOPBACK


@pytest.mark.parametrize("address", ["", "0.0.0.0", "::", "localhost"])  # noqa: S104 (refused)
def test_it_never_listens_on_every_address(address: str) -> None:
    with pytest.raises(OSError, match="address"):
        wifi._listen(address, 0)


def test_another_network(computer: Computer) -> None:
    computer.switch(switch="on", password="my-own-password")
    computer.addresses = ["192.168.7.7"]
    assert "another address on your network now" in words(computer.page())


def test_much_guessing_turns_it_off(computer: Computer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(phone.Guesses, "WAIT_SECONDS", 0.0)
    computer.switch(switch="on", password="my-own-password")
    with phone_at(computer.url) as client:
        codes = [sign_in(client, "wrong-one") for _ in range(phone.Guesses.IN_ALL)]
    assert set(codes) == {403}
    text = words(computer.page())
    assert "Somebody sent 30 wrong passwords" in text
    assert "Wi-Fi Off" in text
    assert re.fullmatch(r"ice-\w{4}", computer.password)  # not the one that was guessed at
    computer.access.turn_off()
    assert "Somebody sent" not in words(computer.page())


def test_guesses_wait(computer: Computer) -> None:
    computer.switch(switch="on", password="my-own-password")
    with phone_at(computer.url) as client:
        for _ in range(phone.Guesses.IN_A_ROW):
            assert sign_in(client, "wrong-one") == 403
        assert sign_in(client, "my-own-password") == 429


def test_the_switch_needs_the_csrf_token(computer: Computer) -> None:
    fields = {"switch": "on", "password": "my-own-password"}
    assert computer.browser.post("/settings/phone", data=fields).status_code == 403
    assert not computer.access.on


def test_nothing_is_saved_or_logged(
    computer: Computer, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    computer.switch(switch="on", password="my-own-password")
    with phone_at(computer.url) as client:
        assert sign_in(client, "my-own-password") == 303
        assert sign_in(client, "a-wrong-password") == 403
    computer.switch()
    assert "my-own-password" not in caplog.text
    assert "a-wrong-password" not in caplog.text
    for path in config.data_dir().rglob("*"):
        assert not path.is_file() or b"my-own-password" not in path.read_bytes()
    # The next start knows nothing of it.
    again = Computer(tmp_path, computer.settings.port)
    assert not again.access.on
    assert "my-own-password" not in again.page()


def test_it_ends_with_icedepot(computer: Computer) -> None:
    with computer.browser:  # the server's start and end
        computer.switch(switch="on", password="my-own-password")
        assert not refused(computer.url)
    assert refused(computer.url)


def test_twenty_devices_at_most(computer: Computer) -> None:
    computer.access.turn_on("my-own-password")
    first, _ = computer.access.sign_in("my-own-password", LOOPBACK)
    assert first
    for _ in range(20):
        last, _ = computer.access.sign_in("my-own-password", LOOPBACK)
    assert last
    assert computer.access.knows(last)
    assert not computer.access.knows(first)
    assert len(computer.access.view().devices) == 20
    assert computer.access.turn_on("another-one")  # it is on already
    assert computer.access.view().password == "my-own-password"
