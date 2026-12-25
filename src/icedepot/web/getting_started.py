# SPDX-License-Identifier: Apache-2.0
"""The first steps of a new user, on the overview (specs/in-app-help). The list ticks itself off
and goes away when all is done, or when the person hides it.

Signing in and archiving are seen from the archive itself. What the person looked at is kept in a
cookie of these pages, like their other choices on how the pages look.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response

from icedepot.core import catalog, totals
from icedepot.web import archive

OpenCatalog = Callable[[], catalog.Catalog]

COOKIE = "icedepot_start"
KEPT_SECONDS = 10 * 365 * 24 * 3600
FOLDERS = "folders"
RESTORE = "restore"
HIDDEN = "hidden"
_KNOWN = (FOLDERS, RESTORE, HIDDEN)


@dataclass(frozen=True)
class Step:
    title: str
    text: str
    button: str
    href: str
    icon: str
    done: bool = False


@dataclass(frozen=True)
class FirstSteps:
    steps: tuple[Step, ...]

    @property
    def done(self) -> int:
        return sum(step.done for step in self.steps)

    @property
    def next(self) -> Step | None:
        return next((step for step in self.steps if not step.done), None)


def _kept(request: Request) -> set[str]:
    return set(request.cookies.get(COOKIE, "").split(".")) & set(_KNOWN)


def _keep(request: Request, answer: Response, what: str) -> None:
    kept = _kept(request)
    if what not in kept:
        value = ".".join(one for one in _KNOWN if one in kept or one == what)
        answer.set_cookie(COOKIE, value, max_age=KEPT_SECONDS, httponly=True, samesite="strict")


def looked_at(request: Request, answer: Response, what: str, open_catalog: OpenCatalog) -> None:
    """Remember with ``answer`` that the person saw this page, once the archive has files."""
    if answer.status_code != 200 or what in _kept(request):
        return
    with suppress(catalog.CatalogError), open_catalog() as cat:
        bucket = cat.last_bucket()
        if bucket is not None and totals.archive_totals(cat, bucket).files:
            _keep(request, answer, what)


def first_steps(request: Request, *, connected: bool, files: int) -> FirstSteps | None:
    """The list, or None when it is done or hidden."""
    kept = _kept(request)
    found = FirstSteps(
        (
            Step(
                "Connect to Amazon",
                "Your files go into your own account there, for about $1 to $2 a month per "
                "terabyte in most regions. It takes about 15 minutes, once.",
                "Set up your archive",
                "/setup",
                "shield-check",
                connected or files > 0,
            ),
            Step(
                "Archive a small folder",
                "Take a few photos to try it. You see the price before anything is uploaded.",
                "Archive a folder",
                "/archive",
                "upload",
                files > 0,
            ),
            Step(
                "Look at it in Folders",
                "Your files with their previews, ready to look at and to sort.",
                "Open Folders",
                "/browse",
                "folder",
                files > 0 and FOLDERS in kept,
            ),
            Step(
                "See how to get files back",
                "Good to know before you need it: a restore takes some hours.",
                "Open Restore",
                "/restore",
                "download",
                files > 0 and RESTORE in kept,
            ),
        )
    )
    return None if HIDDEN in kept or found.next is None else found


def add_first_steps_route(app: FastAPI, token: str) -> None:
    @app.post("/first-steps/hide")
    async def hide(request: Request) -> Response:
        if await archive.form_fields(request, token) is None:
            return archive.REFUSED
        answer = RedirectResponse("/", 303)
        _keep(request, answer, HIDDEN)
        return answer
