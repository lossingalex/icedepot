# SPDX-License-Identifier: Apache-2.0
"""One look at AWS for the overview and the health page: who is signed in, then the bucket
checks, then the sign-in's duration and MFA (specs/home-page, specs/bucket-health).

It runs in its own thread, so a page opens at once with what this computer knows, and fills in
the rest as it comes. Both pages and all their tabs share the one look under way.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace

from fastapi import Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates

from icedepot.core import auth, status
from icedepot.web.catalog_sync import CatalogSyncer, SyncView

Steps = Callable[[], Iterator[status.Overview]]
MfaCheck = Callable[[auth.Connection], bool | None]
Start = Callable[[Callable[[], None]], None]
Parts = Callable[["Seen", SyncView], dict[str, object]]

log = logging.getLogger(__name__)

# A finished look is shown again for this long when the sign-in was ready, so a page that loads
# again after a sync does not ask AWS everything once more.
FRESH_SECONDS = 60.0
# After this long, a page says that AWS takes longer than usual.
LATE_SECONDS = 15.0

ASKING, SIGNED, CHECKED, COMPLETE = range(4)


@dataclass(frozen=True)
class Seen:
    """What a look knows so far. ``step`` is ASKING, SIGNED (the sign-in is known), CHECKED (the
    bucket too) or COMPLETE. With an ``error``, nothing more will come."""

    step: int = ASKING
    overview: status.Overview | None = None
    mfa: bool | None = None
    error: str = ""
    late: bool = False

    @property
    def over(self) -> bool:
        return self.step == COMPLETE or bool(self.error)

    @property
    def connection(self) -> auth.Connection | None:
        return self.overview.connection if self.overview is not None else None

    @property
    def signed_in(self) -> bool:
        return self.connection is not None and self.connection.state is auth.SignIn.READY

    @property
    def mark(self) -> str:
        """Changes whenever a page has something new to show."""
        return f"{self.step}{'e' if self.error else ''}{'l' if self.late and not self.over else ''}"


def start_thread(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="icedepot-look", daemon=True).start()


class Look:
    def __init__(
        self,
        steps: Steps,
        mfa_on: MfaCheck,
        keep: Callable[[status.Overview], None],
        *,
        start: Start = start_thread,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._steps = steps
        self._mfa_on = mfa_on
        self._keep = keep
        self._start = start
        self._clock = clock
        self._guard = threading.Lock()
        self._ended = threading.Event()
        self._seen: Seen | None = None
        self._since = 0.0  # when the look started, then when it ended

    def open(self, again: bool = False) -> Seen:
        """What is known now, for a page that opens. Starts a look unless one is under way, or
        one found the sign-in ready less than a minute ago (``again``: look anyway)."""
        with self._guard:
            seen = self._seen
            if seen is not None and not seen.over:
                return self._now(seen)
            fresh = self._clock() - self._since < FRESH_SECONDS
            if seen is not None and fresh and seen.signed_in and not seen.error and not again:
                return seen
            self._seen = Seen()
            self._since = self._clock()
            # Each look has its own event: the end of an older one is not the end of this one.
            ended = self._ended = threading.Event()
        self._start(lambda: self._work(ended))
        return self.now()

    def now(self) -> Seen:
        """What is known now. Never starts a look."""
        with self._guard:
            return self._now(self._seen or Seen(error="IceDepot has not asked AWS yet"))

    def result(self, again: bool = False) -> Seen:
        """The whole answer, waited for: for a page without JavaScript."""
        seen = self.open(again)
        if seen.over:
            return seen
        with self._guard:
            ended = self._ended
        ended.wait()
        return self.now()

    def renew(self) -> Seen:
        """The whole answer of a look that starts now: after a sign-in, one that was already
        under way may say who was signed in before."""
        with self._guard:
            under_way = self._seen is not None and not self._seen.over
            ended = self._ended
        if under_way:
            ended.wait()
        return self.result(again=True)

    def _now(self, seen: Seen) -> Seen:
        late = not seen.over and self._clock() - self._since >= LATE_SECONDS
        return replace(seen, late=late) if late else seen

    def _set(self, seen: Seen) -> None:
        with self._guard:
            self._seen = seen
            if seen.over:
                self._since = self._clock()

    def _work(self, ended: threading.Event) -> None:
        seen = Seen()
        try:
            for step, overview in enumerate(self._steps(), start=SIGNED):
                seen = Seen(min(step, CHECKED), overview)
                self._set(seen)
            if seen.overview is None:
                raise RuntimeError("no answer")
            self._keep(seen.overview)
            mfa = self._mfa_on(seen.overview.connection)
            self._set(Seen(COMPLETE, seen.overview, mfa))
        except Exception as error:  # never leave a page waiting for ever
            log.exception("AWS could not be asked for the overview")
            self._set(replace(seen, error=f"unexpected error ({type(error).__name__})"))
        finally:
            ended.set()


def look_answer(
    request: Request,
    templates: Jinja2Templates,
    aws: Look,
    syncer: CatalogSyncer,
    template: str,
    mark: str,
    parts: Parts,
    *,
    bucket: str | None = None,
) -> Response:
    """What a page that shows ``mark`` gets when it asks for more: the parts that wait for AWS,
    or nothing when nothing is new. ``bucket`` is the bucket whose records the page shows: when
    the sign-in leads to another one, the page is asked for again. Never starts a look."""
    seen = aws.now()
    connection = seen.connection
    if mark == seen.mark:
        return HTMLResponse("", headers={"HX-Reswap": "none"})
    if connection is not None:
        syncer.start_when_old(connection)
        if bucket is not None and seen.signed_in and not seen.error and bucket != connection.bucket:
            return HTMLResponse("", headers={"HX-Refresh": "true"})
    sync = syncer.view()
    context = {"seen": seen, "connection": connection, "sync": sync, "oob": True}
    return templates.TemplateResponse(request, template, {**context, **parts(seen, sync)})
