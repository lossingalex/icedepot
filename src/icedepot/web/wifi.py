# SPDX-License-Identifier: Apache-2.0
"""The access of a phone over Wi-Fi: its switch in Settings and its server (specs/phone-access).

The phone gets a small app of its own (``web.phone``), in a server of its own that listens on one
address of the home network. That server exists only while the switch is on. The server of the
computer's own pages stays on loopback. The switch, the password and the devices that signed in
are kept in memory only.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import secrets
import socket
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import h11
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp
from uvicorn.protocols.http.h11_impl import H11Protocol

from icedepot.core import phone
from icedepot.web import archive
from icedepot.web.phone import A_PHOTO
from icedepot.web.settings import ServerSettings

log = logging.getLogger(__name__)

START_SECONDS = 10.0
STOP_SECONDS = 2  # how long a page or a photo on its way may take when the switch goes off
MOST_AT_ONCE = 40  # connections: a phone needs about six
REQUEST_SECONDS = 10.0  # for a request to come whole, but for a photo
REST_SECONDS = 60.0  # for the rest of a photo that was refused
MOST_DEVICES = 20

NOT_AT_HOME = (
    "This computer is not on a home network now, so a phone cannot reach it. Connect it to your "
    "Wi-Fi or router, then try again."
)
NOT_OPENED = (
    "IceDepot could not listen on that address. Another program may use the same port. The "
    "details are in the terminal window where IceDepot runs."
)
GUESSED = (
    "Somebody sent {count} wrong passwords, so IceDepot turned the access off. Turn it on again "
    "only if you know who that was. The password above is a new one."
)


@dataclass(frozen=True)
class Device:
    """A device that signed in, and since when."""

    address: str
    since: datetime


@dataclass(frozen=True)
class View:
    """What Settings shows about the access."""

    on: bool
    password: str
    addresses: tuple[str, ...]  # of this computer, to choose from
    address: str  # the one that is used
    links: tuple[str, ...] = ()  # what to open on the phone
    devices: tuple[Device, ...] = ()
    wrong: int = 0
    problem: str = ""

    @property
    def moved(self) -> bool:
        """Whether the computer has another address now than the one it listens on."""
        return self.on and self.address not in self.addresses


def _listen(address: str, port: int) -> socket.socket:
    """Listen on ``address`` only. Raises OSError, also for what would mean every address."""
    try:
        one = ipaddress.IPv4Address(address)
    except ValueError:
        raise OSError("not an address") from None
    if one.is_unspecified:
        raise OSError("not one address")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((str(one), port))
        sock.listen(128)
    except OSError:
        sock.close()
        raise
    return sock


class _Connection(H11Protocol):
    """A connection of the phone's server. Anybody on the Wi-Fi can open one without a password,
    and the computer has a limited number for all of IceDepot. So one too many is closed at once,
    and one that asks for nothing is closed soon."""

    _timer: asyncio.TimerHandle | None = None

    def connection_made(self, transport: asyncio.Transport) -> None:  # type: ignore[override]
        super().connection_made(transport)
        if len(self.connections) > MOST_AT_ONCE:
            transport.abort()
        else:
            self._expect(REQUEST_SECONDS)

    def connection_lost(self, exc: Exception | None) -> None:
        self._forget()
        super().connection_lost(exc)

    def on_response_complete(self) -> None:
        # The browser sends the rest of a photo that was refused before it reads the answer.
        rest = self.conn.their_state is h11.SEND_BODY
        self._expect(REST_SECONDS if rest else REQUEST_SECONDS)
        super().on_response_complete()

    def _forget(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _expect(self, seconds: float) -> None:
        self._forget()
        self._timer = self.loop.call_later(seconds, self._too_slow)

    def _too_slow(self) -> None:
        answering = self.cycle is not None and not self.cycle.response_complete
        if answering and self.scope["path"].endswith(A_PHOTO):
            return  # ``web.phone`` cuts a photo that stops coming
        if self.conn.their_state in (h11.IDLE, h11.SEND_BODY):
            self.transport.abort()


class _Running:
    """The phone's server, in a thread of its own."""

    def __init__(self, app: ASGIApp, sock: socket.socket) -> None:
        self._sock = sock
        self._server = uvicorn.Server(
            uvicorn.Config(
                app,
                log_config=None,
                access_log=False,
                server_header=False,
                date_header=False,
                lifespan="off",
                proxy_headers=False,  # the address of a visitor is never taken from a header
                http=_Connection,
                backlog=MOST_AT_ONCE,  # what waits is accepted in one go, before it is counted
                timeout_graceful_shutdown=STOP_SECONDS,
            )
        )
        self._thread = threading.Thread(
            target=self._server.run, args=([sock],), name="icedepot-phone", daemon=True
        )

    def start(self) -> bool:
        self._thread.start()
        until = time.monotonic() + START_SECONDS
        while not self._server.started and self._thread.is_alive() and time.monotonic() < until:
            time.sleep(0.02)
        if not self._server.started:
            self.stop()
        return self._server.started

    def stop(self, wait: bool = True) -> None:
        self._server.should_exit = True
        if wait:
            self._thread.join(STOP_SECONDS + 5)
            self._sock.close()


class WifiAccess:
    """The switch. ``make_app`` builds the phone's app for it."""

    def __init__(
        self,
        port: int,
        make_app: Callable[[WifiAccess], ASGIApp],
        *,
        addresses: Callable[[], list[str]] = phone.home_addresses,
        mac_name: Callable[[], str] = phone.mac_name,
        new_guesses: Callable[[], phone.Guesses] = phone.Guesses,
    ) -> None:
        self.port = port
        self._make_app = make_app
        self._find_addresses = addresses
        self._find_mac_name = mac_name
        self._new_guesses = new_guesses
        self._switching = threading.Lock()  # one switch at a time; never held by the phone's app
        self._guard = threading.Lock()  # for what follows, and never held while waiting
        self._password = phone.suggested_password()
        self._running: _Running | None = None
        self._address = ""
        self._names: tuple[str, ...] = ()
        self._guesses = new_guesses()
        self._devices: dict[str, Device] = {}
        self._problem = ""

    @property
    def on(self) -> bool:
        return self._running is not None

    @property
    def hosts(self) -> frozenset[str]:
        """The Host headers the phone's app answers to."""
        return frozenset(f"{name}:{self.port}" for name in self._names)

    def view(self) -> View:
        addresses = tuple(self._find_addresses())
        with self._guard:
            return View(
                on=self.on,
                password=self._password,
                addresses=addresses,
                address=self._address,
                links=tuple(f"http://{name}:{self.port}" for name in self._names),
                devices=tuple(self._devices.values()),
                wrong=self._guesses.wrong,
                problem=self._problem,
            )

    def turn_on(self, password: str, address: str = "") -> bool:
        """Open the access. False when it stays off; the view then says why."""
        with self._switching:
            if self.on:
                return True
            problem = self._open(password, address)
            with self._guard:
                self._problem = problem
            return not problem

    def _open(self, password: str, address: str) -> str:
        """Why it could not be opened, or ""."""
        with self._guard:
            self._password = password.strip()[: phone.PASSWORD_LENGTHS.stop]
        try:
            checked = phone.checked_password(password)
        except phone.PasswordError as error:
            return str(error)
        found = self._find_addresses()
        if not found:
            return NOT_AT_HOME
        chosen = next((one for one in found if one == address), found[0])
        names = (chosen, name) if (name := self._find_mac_name()) else (chosen,)
        with self._guard:
            self._password = checked
            self._address = chosen
            self._names = names
            self._devices = {}
            self._guesses = self._new_guesses()
        try:
            running = _Running(self._make_app(self), _listen(chosen, self.port))
        except OSError as error:
            log.warning("Phone access: cannot listen on port %s (error %s)", self.port, error.errno)
            return NOT_OPENED
        with self._guard:
            self._running = running
        if running.start():
            return ""
        with self._guard:
            self._running = None
        return NOT_OPENED

    def turn_off(self) -> None:
        with self._switching:
            running = self._forget()
            with self._guard:
                self._problem = ""
            if running is not None:
                running.stop()

    def _forget(self) -> _Running | None:
        """Every sign-in ends at once, before the server has stopped."""
        with self._guard:
            running, self._running = self._running, None
            self._devices = {}
            self._names = ()
            return running

    def sign_in(self, given: str, address: str) -> tuple[str | None, bool]:
        """A new session for the device at ``address``, or None. Then whether the person must
        wait before the next try. Too many wrong passwords turn the access off."""
        guesses = self._guesses
        right = guesses.check(given, self._password)
        if right:
            with self._guard:
                if self._running is None:
                    return None, True
                session = secrets.token_urlsafe(32)
                while len(self._devices) >= MOST_DEVICES:
                    del self._devices[next(iter(self._devices))]
                self._devices[session] = Device(address, datetime.now(UTC))
                return session, False
        if guesses.too_many:
            running = self._forget()
            if running is not None:
                with self._guard:
                    self._problem = GUESSED.format(count=guesses.wrong)
                    self._password = phone.suggested_password()
                log.warning("Phone access: turned off after %s wrong passwords", guesses.wrong)
                running.stop(wait=False)  # this is a request to that very server
        return None, right is None

    def knows(self, session: str) -> bool:
        """Whether ``session`` is the sign-in of a device."""
        with self._guard:
            return self._running is not None and session in self._devices


def add_wifi_routes(app: FastAPI, settings: ServerSettings, access: WifiAccess) -> None:
    """The switch. Settings shows it (``web.settings_page``)."""

    @app.post("/settings/phone")
    async def switch(request: Request) -> Response:
        fields = await archive.form_fields(request, settings.token)
        if fields is None:
            return archive.REFUSED
        if fields.get("switch") == "on":
            await run_in_threadpool(
                access.turn_on, fields.get("password", ""), fields.get("address", "")
            )
        else:
            await run_in_threadpool(access.turn_off)
        return RedirectResponse("/settings#phone", status_code=303)
