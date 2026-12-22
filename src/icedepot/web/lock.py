# SPDX-License-Identifier: Apache-2.0
"""The archive lock on the pages: the sign in the menu while another run holds it, and the
``/unlock`` page, which removes a lock left behind (specs/bucket-files, specs/web-design).

The page gets fixed texts only: an error's own text goes to the server's log.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from icedepot.core import auth, marker, status
from icedepot.web.archive import REFUSED, form_fields
from icedepot.web.security import CSRF_FIELD, csrf_token
from icedepot.web.settings import ServerSettings

log = logging.getLogger(__name__)

Connect = Callable[[], auth.Connection]
ReadLock = Callable[[auth.Connection], marker.Lock | None]

# A page that opens later than this after the last read starts a new one, for the next page.
READ_AGAIN_SECONDS = 60.0

NOT_READY = {
    auth.SignIn.OFFLINE: "AWS cannot be reached, so IceDepot cannot see the lock.",
    auth.SignIn.ROOT: "You are signed in as the root user, which IceDepot never uses.",
    auth.SignIn.SETUP_MISSING: "The IceDepot setup is not done in this account yet.",
}
NOT_SIGNED_IN = "Not signed in, so IceDepot cannot see the lock."
NOT_READ = "The lock could not be read. The details are in the terminal window where IceDepot runs."
DAMAGED = (
    "The file that holds the lock, icedepot.json, cannot be read. Run icedepot unlock in a "
    "terminal: it offers to replace the file with a new one."
)
NOT_SURE = "The lock was not removed: tick the box to confirm."
RENEWED = (
    "The lock was not removed: it was renewed since this page was shown, so IceDepot is still "
    "working there."
)
OTHER_LOCK = (
    "The lock was not removed: another run has taken a new one since this page was shown. "
    "This is the lock now."
)
NOT_REMOVED = (
    "The lock was not removed. The details are in the terminal window where IceDepot runs."
)


def start_thread(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="icedepot-lock-sign", daemon=True).start()


class LockWatch:
    """The archive lock as last read, for the sign in the menu. No page waits for it."""

    def __init__(
        self,
        read: ReadLock = status.read_lock,
        *,
        start: Callable[[Callable[[], None]], None] = start_thread,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._read = read
        self._start = start
        self._clock = clock
        self._guard = threading.Lock()
        self._connection: auth.Connection | None = None
        self._lock: marker.Lock | None = None
        self._removed = ""
        self._at = 0.0
        self._reading = False

    def keep(self, found: status.Overview) -> None:
        """What a look at AWS found."""
        with self._guard:
            self._connection = found.connection
        self.saw(found.lock)

    def saw(self, lock: marker.Lock | None) -> None:
        with self._guard:
            # A read that began before a lock was removed may end after it.
            self._lock = None if lock is not None and lock.id == self._removed else lock
            self._at = self._clock()

    def removed(self, lock_id: str) -> None:
        """The person removed this lock. An id is never used again."""
        with self._guard:
            self._removed = lock_id
        self.saw(None)

    def sign(self) -> marker.Lock | None:
        """The lock to show: held by another run and not expired. When the last read is old,
        the bucket is asked again in the background, for the next page."""
        with self._guard:
            lock, connection = self._lock, self._connection
            again = (
                connection is not None
                and connection.state is auth.SignIn.READY
                and not self._reading
                and self._clock() - self._at >= READ_AGAIN_SECONDS
            )
            self._reading = self._reading or again
        if again and connection is not None:
            ready = connection
            self._start(lambda: self._read_again(ready))
        if lock is None or marker.is_ours(lock) or lock.expired(datetime.now(UTC)):
            return None
        return lock

    def _read_again(self, connection: auth.Connection) -> None:
        try:
            self.saw(self._read(connection))
        except Exception:  # only a sign: the pages that need AWS say what is wrong
            log.warning("The archive lock could not be read", exc_info=True)
            with self._guard:
                self._at = self._clock()
        finally:
            with self._guard:
                self._reading = False


@dataclass(frozen=True)
class Standing:
    """What the unlock page shows: a lock, or why there is none to show."""

    lock: marker.Lock | None = None
    problem: str = ""

    @property
    def ours(self) -> bool:
        return self.lock is not None and marker.is_ours(self.lock)

    @property
    def expired(self) -> bool:
        return self.lock is not None and self.lock.expired(datetime.now(UTC))

    @property
    def here(self) -> bool:
        """Whether it was taken on this computer, by another IceDepot than this one."""
        return self.lock is not None and self.lock.device == marker.device_name()


def add_lock_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: ServerSettings,
    locks: LockWatch,
    *,
    connect: Connect = auth.connect,
) -> None:
    csrf = csrf_token(settings.token)

    def render(request: Request, standing: Standing, code: int = 200, **more: Any) -> HTMLResponse:
        context = {"csrf": csrf, "csrf_field": CSRF_FIELD, "standing": standing, **more}
        return templates.TemplateResponse(request, "unlock.html", context, code)

    def signed_in() -> auth.Connection | Standing:
        """The connection, or what the page says without one."""
        connection = connect()
        if connection.state is auth.SignIn.READY and connection.bucket is not None:
            return connection
        problem = NOT_READY.get(connection.state, NOT_SIGNED_IN)
        return Standing(problem=f"{problem} The Health page says what to do.")

    def look(connection: auth.Connection) -> Standing:
        try:
            lock = marker.load(connection.client("s3"), str(connection.bucket)).marker.lock
        except marker.Unreadable as error:
            log.warning("Unlock page: %s", error)
            return Standing(problem=DAMAGED)
        except marker.MarkerError as error:
            log.warning("Unlock page: %s", error)
            return Standing(problem=NOT_READ)
        locks.saw(lock)
        return Standing(lock)

    @app.get("/unlock", response_class=HTMLResponse)
    def unlock_page(request: Request) -> HTMLResponse:
        connection = signed_in()
        if isinstance(connection, Standing):
            return render(request, connection)
        return render(request, look(connection))

    def remove(fields: dict[str, str]) -> tuple[Standing, int, dict[str, Any]]:
        """Remove the lock the page showed. What to show, the status code and the message."""
        connection = signed_in()
        if isinstance(connection, Standing):
            return connection, 409, {}
        if fields.get("sure") != "on":
            return look(connection), 400, {"error": NOT_SURE}
        try:
            marker.remove_lock(
                connection.client("s3"),
                str(connection.bucket),
                fields.get("lock", ""),
                fields.get("expires", ""),
            )
        except marker.LockChanged as error:
            locks.saw(error.lock)
            return Standing(error.lock), 409, {"error": RENEWED if error.renewed else OTHER_LOCK}
        except marker.LockInUse:
            return look(connection), 409, {}
        except marker.MarkerError as error:
            log.warning("Unlock: %s", error)
            return look(connection), 500, {"error": NOT_REMOVED}
        locks.removed(fields.get("lock", ""))
        return Standing(), 200, {"done": True}

    @app.post("/unlock", response_class=HTMLResponse)
    async def unlock(request: Request) -> Response:
        fields = await form_fields(request, settings.token)
        if fields is None:
            return REFUSED
        standing, code, more = await run_in_threadpool(remove, fields)
        return render(request, standing, code, **more)
