# SPDX-License-Identifier: Apache-2.0
"""Deleting folders and ticked files in the Folders page and the library (specs/archive-delete).

``GET /delete/folder`` (a folder) and ``POST /delete/files`` (what is ticked) show what leaves the
archive and what stays in other folders, and change nothing. ``POST /delete/run`` deletes, when
the form carries the CSRF token, the plan that was shown (``PlacePlan.fingerprint``) and, when a
file leaves the archive, the word ``delete``. The delete then runs as the server's one run (see
``ArchiveRunner.run_other``), so it never overlaps an upload, a sync or an audit.
``GET /delete/run`` shows its progress and its result, and ``POST /delete/stop`` stops it.

The pages get fixed texts only: an error's own text goes to the server's log.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from icedepot.core import (
    archive_delete,
    auth,
    browse,
    catalog,
    cost,
    marker,
    moves,
    place_delete,
    places,
    sync,
)
from icedepot.web import shown
from icedepot.web.archive import REFUSED, form_lists
from icedepot.web.delete import (
    BUSY,
    LEFTOVERS,
    NEWER,
    NO_ADMIN,
    NO_CATALOG,
    NOT_CONFIRMED,
    NOT_SIGNED_IN,
    NOT_SYNCED,
    AdminClient,
)
from icedepot.web.file import wants_part
from icedepot.web.move import Chosen, chosen, folder_url
from icedepot.web.restore import local_url
from icedepot.web.runner import ArchiveRunner
from icedepot.web.security import CSRF_FIELD, csrf_token
from icedepot.web.settings import ServerSettings
from icedepot.web.shell import RunPill

Connect = Callable[[], auth.Connection]
OpenCatalog = Callable[[], catalog.Catalog]

FIRST = 10  # names shown at once
LISTED = 500  # and when the person asks for more

_DETAILS = "The details are in the terminal window where IceDepot runs."
NOTHING = "No archived file is there any more."
NO_PRICES = f"What the delete costs could not be worked out. {_DETAILS}"
OTHER_BUCKET = "These files are not in the bucket you are signed in to. Nothing was deleted."
CHANGED = "The archive changed since this page was shown. Nothing was deleted. Look at it again."
BUSY_HERE = (
    "Nothing was deleted: IceDepot is busy with an upload, a catalog sync, an audit or another "
    "delete. Try again when it is done."
)
NOT_STARTED = (
    "Nothing was deleted: a check of the files failed, or the record of the delete could not be "
    f"written. {_DETAILS}"
)
STOPPED = "Stopped. Nothing was deleted."
UNEXPECTED = (
    "The delete stopped on an unexpected error. What was deleted until then is recorded. "
    f"{_DETAILS}"
)
REFUSED_FILE = (
    "The delete stopped before the end: a file could not be deleted. The files that are left "
    f"still show in Folders. Delete them again to go on. {_DETAILS}"
)
PARTLY = (
    "For some files IceDepot does not know whether they were deleted. The catalog records them "
    "as missing, so they are not listed as safe to delete. The next catalog sync looks again, and "
    "shows those that are still there."
)
NOT_MOVED = (
    "The files that stay in the archive could not be taken out of what you deleted, so they still "
    f"show there. Delete them again to go on. {_DETAILS}"
)

AFTERWARDS = (
    "The delete is done, but an empty folder, the catalog snapshot or the bucket's lock had a "
    f"problem afterwards. {_DETAILS}"
)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class RunView:
    """The last delete of this server run, for its page."""

    name: str  # what is deleted, such as a folder's name or "2 folders"
    wanted: place_delete.PlacePlan
    back: str  # the page to go to afterwards
    again: str = ""  # the page of the plan, when a link can show it again
    running: bool = True
    deleting: bool = False  # past the checks
    done: int = 0
    stopping: bool = False
    problem: str = ""  # nothing was deleted, and why
    outcome: place_delete.Outcome | None = None

    @property
    def total(self) -> int:
        return len(self.wanted.leaving.items)

    @property
    def percent(self) -> int:
        return self.done * 100 // self.total if self.total else 0


class Deleter:
    """Deletes folders and ticked files in the background, one at a time."""

    def __init__(
        self, runner: ArchiveRunner, open_writable: OpenCatalog = catalog.open_catalog
    ) -> None:
        self._runner = runner
        self._open = open_writable
        self._guard = threading.Lock()
        self._view: RunView | None = None

    def view(self) -> RunView | None:
        with self._guard:
            return self._view

    def _set(self, **values: Any) -> None:
        with self._guard:
            if self._view is not None:
                self._view = replace(self._view, **values)

    def start(self, view: RunView, connection: auth.Connection, admin_s3: Any) -> bool:
        """Start the delete. False when an upload, a sync, an audit or a delete is under way."""
        with self._guard:
            before = self._view
            if before is not None and before.running:
                return False
            self._view = view
        if self._runner.run_other(lambda: self._work(view.wanted, connection, admin_s3)):
            return True
        with self._guard:
            self._view = before
        return False

    def stop(self) -> None:
        """Stop after the files under way."""
        with self._guard:
            if self._view is not None and self._view.running:
                self._view = replace(self._view, stopping=True)

    def _stopped(self) -> bool:
        found = self.view()
        return self._runner.closing or (found is not None and found.stopping)

    def _progress(self, deletes: bool, done: int, _total: int) -> None:
        self._set(deleting=deletes, done=done if deletes else 0)

    def _work(
        self, wanted: place_delete.PlacePlan, connection: auth.Connection, admin_s3: Any
    ) -> None:
        outcome, problem = None, ""
        try:
            outcome, problem = self._delete(wanted, connection.client("s3"), admin_s3)
        except Exception:  # never leave the delete looking alive
            log.exception("Delete: unexpected error")
            problem = UNEXPECTED
        self._set(running=False, outcome=outcome, problem=problem)

    def _delete(
        self, wanted: place_delete.PlacePlan, s3: Any, admin_s3: Any
    ) -> tuple[place_delete.Outcome | None, str]:
        """Sync, then delete exactly what was shown. The outcome, or None and why not."""
        try:
            synced = sync.sync(s3, wanted.bucket)
            if synced.action is sync.Action.BUSY:
                return None, BUSY
            outcome = place_delete.run(
                wanted,
                s3=s3,
                admin_s3=admin_s3,
                open_catalog=self._open,
                confirmed=True,
                progress=self._progress,
                stopped=self._stopped,
            )
        except sync.SyncError as error:
            log.warning("Delete: catalog not synced: %s", error)
            return None, NOT_SYNCED
        except marker.MarkerError as error:
            log.warning("Delete: lock not taken: %s", error)
            return None, BUSY
        except archive_delete.Changed:
            return None, CHANGED
        except archive_delete.NotCertain as error:
            log.warning("Delete: %s", error)
            return None, NEWER if isinstance(error, archive_delete.NewerRecords) else NOT_SYNCED
        except archive_delete.Stopped:
            return None, STOPPED
        except (archive_delete.DeleteError, cost.PriceError) as error:
            log.warning("Delete: %s", error)
            return None, NOT_STARTED
        except catalog.CatalogError as error:
            log.warning("Delete: catalog: %s", error)
            return None, f"Nothing was deleted. {NO_CATALOG}"
        self._log(outcome)
        return outcome, ""

    @staticmethod
    def _log(outcome: place_delete.Outcome) -> None:
        if outcome.result is not None:
            if outcome.result.failed:
                log.warning("Delete stopped: %s", outcome.result.failed)
            for leftover in outcome.result.leftovers:
                log.warning("Delete: left in the bucket: %s", leftover)
        if outcome.not_moved:
            log.warning("Delete: files not taken out of the folder: %s", outcome.not_moved)
        for warning in outcome.warnings:
            log.warning("Delete: %s", warning)

    def pill(self) -> RunPill | None:
        """The delete under way, for the sidebar of every page."""
        found = self.view()
        if found is None or not found.running:
            return None
        if not found.deleting:
            return RunPill("Deleting", "Checking the files", href="/delete/run")
        detail = f"{found.done:,} of {found.total:,} files"
        return RunPill("Deleting", detail, found.percent, href="/delete/run")


def warnings_of(outcome: place_delete.Outcome) -> list[str]:
    """What went wrong during a delete, in the fixed texts of the pages."""
    result = outcome.result
    found = []
    if result is not None and result.failed:
        found.append(REFUSED_FILE)
        if result.partly:
            found.append(PARTLY)
    if outcome.not_moved:
        found.append(NOT_MOVED)
    if result is not None and result.leftovers:
        found.append(LEFTOVERS)
    if outcome.warnings:
        found.append(AFTERWARDS)
    return found


def _one(fields: dict[str, list[str]], name: str) -> str:
    return (fields.get(name) or [""])[0]


def _parent(place: moves.Place) -> moves.Place:
    return moves.parse(places.join(*place).rpartition("/")[0])


def one_folder(what: Chosen | place_delete.PlacePlan) -> moves.Place | None:
    """The folder, when it is the only thing chosen."""
    return what.folders[0] if len(what.folders) == 1 and not what.keys else None


def add_delete_place_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: ServerSettings,
    deleter: Deleter,
    *,
    connect: Connect = auth.connect,
    admin: AdminClient = auth.admin_client,
    open_catalog: OpenCatalog = catalog.open_read_only,
) -> None:
    csrf = csrf_token(settings.token)
    base = {"csrf": csrf, "csrf_field": CSRF_FIELD, "confirm_word": archive_delete.CONFIRM_WORD}
    page_base = {**base, "first": FIRST, "listed": LISTED}

    def signs(problem: str) -> dict[str, bool]:
        return {
            "locked": problem == BUSY,
            "sign_in": problem in (NOT_SIGNED_IN, auth.ADMIN_NEEDS_MFA),
        }

    def page(request: Request, context: dict[str, Any], code: int = 200) -> HTMLResponse:
        problem = context.get("error", "")
        return templates.TemplateResponse(
            request, "delete_places.html", {**page_base, **signs(problem), **context}, code
        )

    def planned(fields: dict[str, list[str]]) -> tuple[dict[str, Any], int]:
        """What the page shows for folders and ticked files, and its status code."""
        back = local_url(_one(fields, "back"), "/browse")
        context: dict[str, Any] = {"back": back, "wanted": None}
        what = Chosen((), ())
        try:
            with open_catalog() as cat:
                bucket = cat.last_bucket() or ""
                what = chosen(cat, bucket, fields)
                wanted = place_delete.plan(cat, bucket, folders=what.folders, keys=what.keys)
                first = cat.object_by_key(what.keys[0], bucket) if what.keys else None
        except (moves.MoveError, archive_delete.NotFound) as error:
            log.info("Delete page: %s", error)
            empty = only_empty(what)
            return (
                ({**context, "empty": empty}, 200)
                if empty
                else ({**context, "error": NOTHING}, 404)
            )
        except (archive_delete.DeleteError, cost.PriceError) as error:
            log.warning("Delete page: %s", error)
            return {**context, "error": NO_PRICES}, 500
        except catalog.CatalogError as error:
            log.warning("Delete page: catalog not read: %s", error)
            return {**context, "error": NO_CATALOG}, 503
        folder = one_folder(what)
        if folder is not None:
            name = places.join(*folder).rpartition("/")[2]
        elif not what.folders and len(what.keys) == 1 and first is not None:
            name = first.name
        else:
            name = what.text
        return {
            **context,
            "wanted": wanted,
            "name": name,
            "folder": places.join(*folder) if folder is not None else "",
            "folders": [places.join(*one) for one in what.folders],
            "empty": [places.join(*one) for one in wanted.empty],
            "files": fields.get(shown.FILE_FIELD, []),
            "leaving": place_delete.leaving_lines(wanted),
            "staying": place_delete.staying_lines(wanted),
            "afterwards": afterwards(back, folder, first),
        }, 200

    def only_empty(what: Chosen) -> list[str]:
        """The folders chosen, when no file is in any of them and nothing else was chosen: they
        are removed without a delete (``web.move``). None when it is not so."""
        if what.keys:
            return []
        try:
            with open_catalog() as cat:
                moves.plan_remove(cat, cat.last_bucket() or "", *what.folders)
        except (moves.MoveError, catalog.CatalogError) as error:
            log.info("Delete page: %s", error)
            return []
        return [places.join(*one) for one in what.folders]

    def afterwards(
        back: str, folder: moves.Place | None, first: catalog.ArchivedObject | None
    ) -> str:
        """The page to go to after the delete: the folder above, or where the files were ticked."""
        if folder is not None:
            return folder_url(_parent(folder))
        if urlsplit(back).path in ("/browse", "/library") or first is None:
            return back
        return folder_url(_parent(first.place))  # the page of the file itself can be gone

    def still_there(url: str) -> str:
        """``url``, or the nearest folder above it that still has a file."""
        parts = urlsplit(url)
        query = parse_qs(parts.query)
        place = (_one(query, "collection"), browse.clean_path(_one(query, "path")))
        if parts.path != "/browse" or not place[0]:
            return url
        start = place
        try:
            with open_catalog() as cat:
                while place[0]:
                    try:
                        browse.folder(cat, cat.last_bucket(), *place, limit=1)
                    except browse.BrowseError:
                        place = _parent(place)
                    else:
                        return url if place == start else folder_url(place)
        except catalog.CatalogError as error:
            log.warning("Delete page: catalog not read: %s", error)
        return "/browse"

    @app.get("/delete/folder", response_class=HTMLResponse)
    def folder_plan(
        request: Request, collection: str = "", path: str = "", back: str = ""
    ) -> HTMLResponse:
        """What deleting a folder does. Changes nothing."""
        place = (collection, browse.clean_path(path))
        fields = {"folder": [places.join(*place)], "back": [back or folder_url(place)]}
        return page(request, *planned(fields))

    @app.post("/delete/files", response_class=HTMLResponse)
    async def files_plan(request: Request) -> Response:
        """What deleting the ticked files and folders does. Changes nothing."""
        fields = await form_lists(request, settings.token)
        if fields is None:
            return REFUSED
        return page(request, *await run_in_threadpool(planned, fields))

    def start(context: dict[str, Any]) -> str:
        """Sign in, take the admin role when a file leaves, and start. A problem, or ""."""
        wanted: place_delete.PlacePlan = context["wanted"]
        connection = connect()
        if connection.state is not auth.SignIn.READY or connection.bucket is None:
            return NOT_SIGNED_IN
        if connection.bucket != wanted.bucket:
            return OTHER_BUCKET
        admin_s3 = None
        if wanted.leaving.items:
            try:
                admin_s3 = admin(connection)
            except auth.AdminUnavailable as error:
                log.warning("Delete: %s", error)
                known = str(error) == auth.ADMIN_NEEDS_MFA
                return auth.ADMIN_NEEDS_MFA if known else NO_ADMIN
        place = one_folder(wanted)
        again = folder_url(place).replace("/browse", "/delete/folder", 1) if place else ""
        view = RunView(context["name"], wanted, context["afterwards"], again)
        return "" if deleter.start(view, connection, admin_s3) else BUSY_HERE

    @app.post("/delete/run", response_class=HTMLResponse)
    async def delete_places(request: Request) -> Response:
        fields = await form_lists(request, settings.token)
        if fields is None:
            return REFUSED
        context, code = await run_in_threadpool(planned, fields)
        wanted: place_delete.PlacePlan | None = context["wanted"]
        if wanted is None:
            return page(request, context, code)
        if wanted.fingerprint != _one(fields, "seen"):
            return page(request, {**context, "error": CHANGED}, 409)
        word = _one(fields, "confirm").strip()
        if wanted.leaving.items and word != archive_delete.CONFIRM_WORD:
            return page(request, {**context, "error": NOT_CONFIRMED}, 400)
        problem = await run_in_threadpool(start, context)
        if problem:
            return page(request, {**context, "error": problem}, 409)
        return RedirectResponse("/delete/run", 303)

    @app.get("/delete/run", response_class=HTMLResponse)
    def progress_page(request: Request) -> Response:
        view = deleter.view()
        if view is None:
            return RedirectResponse("/browse", 303)
        part = wants_part(request)
        context: dict[str, Any] = {**base, **signs(view.problem), "run": view, "part": part}
        if not view.running:
            context["back"] = still_there(view.back)
            context["warnings"] = warnings_of(view.outcome) if view.outcome else []
        name = "_delete_run.html" if part else "delete_run.html"
        return templates.TemplateResponse(request, name, context)

    @app.post("/delete/stop")
    async def stop(request: Request) -> Response:
        if await form_lists(request, settings.token) is None:
            return REFUSED
        deleter.stop()
        return RedirectResponse("/delete/run", 303)
