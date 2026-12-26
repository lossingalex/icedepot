# SPDX-License-Identifier: Apache-2.0
"""Moving files and folders in the Folders page and the library (specs/move-files).

``GET /move`` (a folder, or one file) and ``POST /move`` (what is ticked) show where they can go
and change nothing. ``POST /move/run`` moves them: from that page, or from a file or a folder
dropped on another folder. ``POST /move/undo`` takes the last move back. A move writes one
record in the bucket and changes the catalog. ``POST /move/new`` makes an empty folder and
``POST /move/remove`` removes empty ones, in the same way, and both can be undone too. The files in
Deep Archive are not touched, and nothing on this computer is. The pages get fixed texts only: an
error's own text goes to the server's log.
"""

from __future__ import annotations

import logging
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import version
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from icedepot.core import auth, browse, catalog, moves, places
from icedepot.web import shown
from icedepot.web.archive import REFUSED, form_lists
from icedepot.web.browse import NOTICES
from icedepot.web.delete import NO_CATALOG, NOT_SIGNED_IN
from icedepot.web.restore import local_url
from icedepot.web.security import CSRF_FIELD, csrf_token
from icedepot.web.settings import ServerSettings

Connect = Callable[[], auth.Connection]
OpenCatalog = Callable[[], catalog.Catalog]

LISTED = 5
MOVED, MADE, REMOVED = "moved", "made", "removed"
MOVED_FIELD = "moved"
OTHER_BUCKET = "These files are not in the bucket you are signed in to. Nothing was moved."
UNDO_GONE = "This move cannot be undone any more. Choose the files and move them again."

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class LastMove:
    """The last move done on the pages, to say what it did and to undo it."""

    id: str
    plan: moves.MovePlan
    target: moves.Place | None  # None: back where the files were archived from
    undone: bool = False
    did: str = MOVED  # or MADE, REMOVED: then ``target`` is that folder

    @property
    def folder(self) -> str:
        return places.join(*self.target) if self.target else ""

    @property
    def url(self) -> str:
        return folder_url(self.target) if self.target else ""


class Moves:
    """Keeps the last move of this server run."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._last: LastMove | None = None

    def keep(
        self,
        plan: moves.MovePlan,
        target: moves.Place | None,
        undone: bool = False,
        did: str = MOVED,
    ) -> LastMove:
        made = LastMove(secrets.token_hex(8), plan, target, undone, did)
        with self._guard:
            self._last = made
        return made

    def find(self, id: str | None) -> LastMove | None:
        with self._guard:
            return self._last if self._last is not None and self._last.id == id else None


def folder_url(place: moves.Place) -> str:
    collection, path = place
    if not collection:
        return "/browse"
    pairs = [("collection", collection)] + ([("path", path)] if path else [])
    return f"/browse?{urlencode(pairs)}"


def still_there(open_catalog: OpenCatalog, url: str) -> str:
    """``url``, or when it is the page of a folder that is gone, the nearest one above it."""
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    asked = (_one(query, "collection"), browse.clean_path(_one(query, "path")))
    if parts.path != "/browse" or not asked[0]:
        return url
    place = asked
    try:
        with open_catalog() as cat:
            while place != moves.TOP:
                try:
                    browse.folder(cat, cat.last_bucket(), *place, limit=1)
                except browse.BrowseError:
                    place = moves.parse(places.join(*place).rpartition("/")[0])
                else:
                    return url if place == asked else folder_url(place)
    except catalog.CatalogError as error:
        log.warning("Catalog not read: %s", error)
    return "/browse"


def with_moved(url: str, id: str) -> str:
    """The page to go back to, saying what was just moved."""
    parts = urlsplit(url)
    query = parse_qs(parts.query, keep_blank_values=True)
    kept = [(k, v) for k, vs in query.items() for v in vs if k not in NOTICES]
    return f"{parts.path}?{urlencode([*kept, (MOVED_FIELD, id)])}"


@dataclass(frozen=True)
class Chosen:
    """What a form or a link asks to move."""

    keys: tuple[str, ...]
    folders: tuple[moves.Place, ...]

    @property
    def text(self) -> str:
        """How many of each, such as "2 folders and 3 files"."""
        parts = [
            f"{count:,} {word if count == 1 else word + 's'}"
            for count, word in ((len(self.folders), "folder"), (len(self.keys), "file"))
            if count
        ]
        return " and ".join(parts)


def chosen(cat: catalog.Catalog, bucket: str, fields: dict[str, list[str]]) -> Chosen:
    """The files and folders of a form. Raises MoveError when a file is not what it was."""
    keys = []
    for text in fields.get(shown.FILE_FIELD, []):
        found = shown.find(cat, text, bucket)
        if found is None or found.bucket != bucket:
            raise moves.MoveError(moves.Why.CHANGED)
        keys.append(found.key)
    folders = tuple(dict.fromkeys(moves.parse(text) for text in fields.get("folder", [])))
    return Chosen(tuple(dict.fromkeys(keys)), folders)


def _one(fields: dict[str, list[str]], name: str) -> str:
    return (fields.get(name) or [""])[0]


def add_move_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: ServerSettings,
    done: Moves,
    *,
    connect: Connect = auth.connect,
    changed: Callable[[auth.Connection], None] = lambda _connection: None,
    open_catalog: OpenCatalog = catalog.open_read_only,
    open_writable: OpenCatalog = catalog.open_catalog,
) -> None:
    csrf = csrf_token(settings.token)

    def page(request: Request, context: dict[str, Any], code: int = 200) -> HTMLResponse:
        base = {"version": version("icedepot"), "csrf": csrf, "csrf_field": CSRF_FIELD}
        return templates.TemplateResponse(request, "move.html", {**base, **context}, code)

    def choices(fields: dict[str, list[str]], problem: str = "") -> tuple[dict[str, Any], int]:
        """What the page shows for these files and folders, and its status code."""
        back = local_url(_one(fields, "back"), "/browse")
        context: dict[str, Any] = {"error": problem, "back": back, "what": None}
        try:
            with open_catalog() as cat:
                bucket = cat.last_bucket() or ""
                what = chosen(cat, bucket, fields)
                home = moves.plan_back(cat, bucket, keys=what.keys, folders=what.folders)
                if not home.files and not home.already and not what.folders:
                    raise moves.MoveError(moves.Why.NOTHING)
                here = _here(cat, what)
                names = [places.join(*one).rpartition("/")[2] for one in what.folders]
                for key in what.keys[:LISTED]:
                    found = cat.object_by_key(key, bucket)
                    names += [found.name] if found else []
                asked = moves.parse(_one(fields, "to"))
                if not problem or asked == moves.TOP or asked in what.folders:
                    asked = here
                tree = browse.tree(cat, bucket, *asked)
                if not _in_tree(tree, places.join(*asked)):
                    asked = here
                    tree = browse.tree(cat, bucket, *here)
        except moves.MoveError as error:
            log.info("Move page: %s", error)
            return {**context, "error": problem or error.why.value}, 400 if not problem else 409
        except catalog.CatalogError as error:
            log.warning("Move page: catalog not read: %s", error)
            return {**context, "error": NO_CATALOG}, 503
        count = len(what.keys) + len(what.folders)
        total = len(home.files) + home.already
        # Of ticked files alone, the videos of their Live Photos count too.
        several = what.text if what.folders else f"{total:,} files"
        return {
            **context,
            "what": what,
            "files": fields.get(shown.FILE_FIELD, []),
            "folders": [places.join(*one) for one in what.folders],
            "title": names[0] if count == 1 else several,
            "names": names[:LISTED],
            "more": max(0, count - LISTED),
            "total": total,
            "moved": len(home.files),
            "tree": tree,
            # The folder they are in, until another one is chosen.
            "to": places.join(*asked),
            "new": _one(fields, "new"),
        }, 200 if not problem else 409

    @app.get("/move", response_class=HTMLResponse)
    def move_page(
        request: Request, id: str = "", collection: str = "", path: str = "", back: str = ""
    ) -> HTMLResponse:
        """Where one file (by the id a link holds) or one folder can go."""
        fields = {"back": [back]} if back else {}
        if collection:
            place = (collection, browse.clean_path(path))
            fields["folder"] = [places.join(*place)]
        elif id:
            try:
                with open_catalog() as cat:
                    found = shown.by_id(id)(cat)
            except catalog.CatalogError as error:
                log.warning("Move page: catalog not read: %s", error)
                return page(request, {"error": NO_CATALOG, "back": "/browse", "what": None}, 503)
            fields[shown.FILE_FIELD] = [shown.reference(found)] if found else []
        return page(request, *choices(fields))

    @app.post("/move", response_class=HTMLResponse)
    async def move_choice(request: Request) -> Response:
        """Where the ticked files and folders can go. Changes nothing."""
        fields = await form_lists(request, settings.token)
        if fields is None:
            return REFUSED
        return page(request, *await run_in_threadpool(choices, fields))

    def signed_in(bucket: str) -> tuple[auth.Connection | None, str]:
        connection = connect()
        if connection.state is not auth.SignIn.READY or connection.bucket is None:
            return None, NOT_SIGNED_IN
        if connection.bucket != bucket:
            return None, OTHER_BUCKET
        return connection, ""

    def back_to(url: str, target: moves.Place | None = None) -> str:
        """``url``, or when its folder is gone the target, else the folder above it."""
        there = still_there(open_catalog, url)
        return folder_url(target) if target is not None and there != url else there

    def move(fields: dict[str, list[str]]) -> str:
        """Do the move a form asks for. The address to go to. Raises MoveError, CatalogError."""
        with open_catalog() as cat:
            bucket = cat.last_bucket() or ""
            what = chosen(cat, bucket, fields)
            target: moves.Place | None = None
            if "home" in fields:
                plan = moves.plan_back(cat, bucket, keys=what.keys, folders=what.folders)
            else:
                if "to" not in fields:
                    raise moves.MoveError(moves.Why.NOT_CHOSEN)
                inside = moves.parse(_one(fields, "to"))  # "/" is the top
                target = moves.folder(cat, bucket, inside, _one(fields, "new"))
                plan = moves.plan(cat, bucket, target, keys=what.keys, folders=what.folders)
        if plan.nothing:
            raise moves.MoveError(moves.Why.THERE_ALREADY)
        carry_out(plan)
        made = done.keep(plan, target)
        return with_moved(back_to(local_url(_one(fields, "back"), "/browse"), target), made.id)

    def carry_out(plan: moves.MovePlan) -> None:
        connection, problem = signed_in(plan.bucket)
        if connection is None:
            raise NotReady(problem)
        moves.run(plan, s3=connection.client("s3"), open_catalog=open_writable)
        changed(connection)

    @app.post("/move/run", response_class=HTMLResponse)
    async def move_files(request: Request) -> Response:
        fields = await form_lists(request, settings.token)
        if fields is None:
            return REFUSED
        problem = NO_CATALOG
        sign_in = False
        try:
            return RedirectResponse(await run_in_threadpool(move, fields), 303)
        except NotReady as error:
            problem, sign_in = error.text, error.text == NOT_SIGNED_IN
        except moves.MoveError as error:
            log.warning("Move: %s", error)
            problem = error.why.value
        except catalog.CatalogError as error:
            log.warning("Move: catalog not read: %s", error)
        context, code = await run_in_threadpool(choices, fields, problem)
        return page(request, {**context, "sign_in": sign_in}, code)

    def undo(fields: dict[str, list[str]]) -> tuple[str, str]:
        """Take the last move back. (the address to go to, a problem or "")"""
        url = local_url(_one(fields, "back"), "/browse")
        last = done.find(_one(fields, "move"))
        if last is None or last.undone:
            return url, UNDO_GONE
        plan = last.plan.back()
        try:
            carry_out(plan)
        except NotReady as error:
            return url, error.text
        except moves.MoveError as error:
            log.warning("Undo a move: %s", error)
            return url, error.why.value
        except catalog.CatalogError as error:
            log.warning("Undo a move: catalog not read: %s", error)
            return url, NO_CATALOG
        made = done.keep(plan, None, undone=True, did=last.did)
        return with_moved(back_to(url), made.id), ""

    @app.post("/move/undo", response_class=HTMLResponse)
    async def undo_move(request: Request) -> Response:
        fields = await form_lists(request, settings.token)
        if fields is None:
            return REFUSED
        url, problem = await run_in_threadpool(undo, fields)
        if problem:
            return page(
                request,
                {"error": problem, "back": url, "sign_in": problem == NOT_SIGNED_IN, "what": None},
                409,
            )
        return RedirectResponse(url, 303)

    def new_folder(fields: dict[str, list[str]]) -> str:
        """Make the folder a form names. The address to go to. Raises MoveError, CatalogError."""
        inside = moves.parse(_one(fields, "in"))
        with open_catalog() as cat:
            bucket = cat.last_bucket() or ""
            plan = moves.plan_new(cat, bucket, inside, _one(fields, "name"))
        carry_out(plan)
        made = done.keep(plan, max(plan.made, key=lambda place: len(places.join(*place))), did=MADE)
        return with_moved(back_to(local_url(_one(fields, "back"), "/browse"), inside), made.id)

    def remove_folder(fields: dict[str, list[str]]) -> str:
        """Remove the empty folders of a form, as ``new_folder`` makes one."""
        folders = [moves.parse(text) for text in fields.get("folder", [])]
        with open_catalog() as cat:
            plan = moves.plan_remove(cat, cat.last_bucket() or "", *folders)
        carry_out(plan)
        # Several are only counted: no single one is the folder that was removed.
        made = done.keep(plan, folders[0] if len(folders) == 1 else None, did=REMOVED)
        return with_moved(back_to(local_url(_one(fields, "back"), "/browse")), made.id)

    async def change(
        request: Request, work: Callable[[dict[str, list[str]]], str], again: bool
    ) -> Response:
        """Do ``work``, or say why not; with ``again``, on a page that asks for the name again."""
        fields = await form_lists(request, settings.token)
        if fields is None:
            return REFUSED
        problem = NO_CATALOG
        try:
            return RedirectResponse(await run_in_threadpool(work, fields), 303)
        except NotReady as error:
            problem = error.text
        except moves.MoveError as error:
            log.warning("Folder: %s", error)
            problem = error.why.value
        except catalog.CatalogError as error:
            log.warning("Folder: catalog not read: %s", error)
        context = {
            "error": problem,
            "sign_in": problem == NOT_SIGNED_IN,
            "back": local_url(_one(fields, "back"), "/browse"),
            "what": None,
            "folder_form": again,
            "inside": places.join(*moves.parse(_one(fields, "in"))),
            "name": _one(fields, "name"),
        }
        return page(request, context, 409)

    @app.post("/move/new", response_class=HTMLResponse)
    async def make_folder(request: Request) -> Response:
        return await change(request, new_folder, again=True)

    @app.post("/move/remove", response_class=HTMLResponse)
    async def remove_empty_folder(request: Request) -> Response:
        return await change(request, remove_folder, again=False)


class NotReady(Exception):
    """The move needs a sign-in. ``text`` is one of the fixed texts of the pages."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.text = text


def _in_tree(branches: tuple[browse.Branch, ...], place: str) -> bool:
    return any(one.place == place or _in_tree(one.folders, place) for one in branches)


def _here(cat: catalog.Catalog, what: Chosen) -> moves.Place:
    """The folder the files are in now, where the tree of the page opens."""
    if what.folders:
        return moves.parse(places.join(*what.folders[0]).rpartition("/")[0])
    found = cat.object_by_key(what.keys[0], cat.last_bucket()) if what.keys else None
    return moves.parse(places.join(*found.place).rpartition("/")[0]) if found else moves.TOP
