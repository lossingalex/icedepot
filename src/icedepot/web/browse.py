# SPDX-License-Identifier: Apache-2.0
"""The folder pages (specs/archive-browsing).

They only read the local catalog; thumbnails and previews come through ``/previews/``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from importlib.metadata import version
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from icedepot.core import browse, catalog, places, restore, s3_folders
from icedepot.web import getting_started
from icedepot.web.security import CSRF_FIELD

OpenCatalog = Callable[[], catalog.Catalog]

# The displays of a folder. The one chosen is kept in a cookie of these pages.
THUMBNAILS = "thumbnails"
TREE = "tree"
VIEW_LABELS = {THUMBNAILS: "Thumbnails", TREE: "Tree"}
VIEW_COOKIE = "icedepot_folders"
# The order of the list in the tree display, as browse.Sort writes it.
SORT_COOKIE = "icedepot_sort"
CHOICE_COOKIE_S = 365 * 24 * 3600
COLUMNS = {"name": "Name", "type": "Type", "date": "Date", "size": "Size"}
# The titles closed on a page with folders and files, such as "folders". Set by sections.js.
CLOSED_COOKIE = "icedepot_closed"
S3_LISTED = 10  # S3 folders shown for one folder

log = logging.getLogger(__name__)

NO_CATALOG = (
    "The catalog cannot be read right now. "
    "The details are in the terminal window where IceDepot runs."
)


def catalog_failed(error: catalog.CatalogError, page: str) -> str:
    """The fixed text a page shows when the catalog cannot be read. The error's own text can
    hold a path or a database detail: it goes to the log only."""
    log.warning("%s: the catalog cannot be read: %s", page, error)
    return NO_CATALOG


def page_number(text: str | None) -> int:
    try:
        return max(1, int(text or "1"))
    except ValueError:
        return 1


def _page_links(page: browse.Page, base: dict[str, str], path: str) -> dict[str, str]:
    """Links to the previous and next pages of a grid."""
    number = page.offset // page.limit + 1
    links = {}
    if page.has_previous:
        links["previous"] = f"{path}?{urlencode({**base, 'page': str(number - 1)})}"
    if page.has_next:
        links["next"] = f"{path}?{urlencode({**base, 'page': str(number + 1)})}"
    return links


# What was just done, said once: not part of the address of a page.
NOTICES = ("added", "left_out", "underway", "moved")


def here(request: Request) -> str:
    """This page's local address, to come back to after adding files to the restore basket."""
    query = urlencode([(k, v) for k, v in request.query_params.multi_items() if k not in NOTICES])
    return f"{request.url.path}?{query}" if query else request.url.path


def restore_states(bucket: str | None) -> dict[str, restore.FileState]:
    """The files being restored or ready, by key, from the local restore records. None are
    shown when the records cannot be read: the archive can still be browsed."""
    if bucket is None or not restore.store_path().exists():
        return {}
    try:
        with restore.open_store() as store:
            return restore.file_states(store, bucket, datetime.now(UTC))
    except restore.RestoreError as error:
        log.warning("The restore records cannot be read: %s", error)
        return {}


def restore_context(request: Request, csrf: str) -> dict[str, Any]:
    """What a grid needs to offer the restore basket. Without ``csrf`` it offers nothing."""
    return {
        "csrf": csrf,
        "csrf_field": CSRF_FIELD,
        "back": here(request),
        "added": request.query_params.get("added", "") if csrf else "",
        "left_out": request.query_params.get("left_out", "") if csrf else "",
        "underway": request.query_params.get("underway", "") if csrf else "",
        "scope": None,
        "moved": request.app.state.moves.find(request.query_params.get("moved")) if csrf else None,
    }


def known_view(text: str | None) -> str:
    """The display named ``text``, or thumbnails for anything else."""
    return next((view for view in VIEW_LABELS if view == text), THUMBNAILS)


def keep_choices(request: Request, view: str | None, sort: str | None) -> Response:
    """The same page without ``view`` and ``sort`` in its address, now shown that way."""
    kept = [(k, v) for k, v in request.query_params.multi_items() if k not in ("view", "sort")]
    answer = RedirectResponse(f"/browse?{urlencode(kept)}" if kept else "/browse", 303)
    chosen = []
    if view is not None:
        chosen.append((VIEW_COOKIE, known_view(view)))
    if sort is not None:
        chosen.append((SORT_COOKIE, browse.parse_sort(sort).text))
    for name, value in chosen:
        answer.headers.append(
            "set-cookie",
            f"{name}={value}; Max-Age={CHOICE_COOKIE_S}; HttpOnly; SameSite=Strict; Path=/browse",
        )
    return answer


def _place(request: Request) -> list[tuple[str, str]]:
    return [(k, v) for k, v in request.query_params.items() if k in ("collection", "path")]


def sort_links(request: Request, sort: browse.Sort) -> list[dict[str, Any]]:
    """The titles of the columns of the list: each sorts by it, from the first page."""
    return [
        {
            "by": by,
            "label": label,
            "url": f"/browse?{urlencode([*_place(request), ('sort', sort.chosen(by).text)])}",
            "on": by == sort.by,
        }
        for by, label in COLUMNS.items()
    ]


def view_links(request: Request) -> list[dict[str, Any]]:
    """The switch between the displays: this folder in each of them, from its first page."""
    shown = known_view(request.cookies.get(VIEW_COOKIE))
    return [
        {
            "label": label,
            "url": f"/browse?{urlencode([*_place(request), ('view', view)])}",
            "on": view == shown,
        }
        for view, label in VIEW_LABELS.items()
    ]


def add_browse_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    open_catalog: OpenCatalog = catalog.open_read_only,
    csrf: str = "",
) -> None:
    def render(request: Request, name: str, context: dict[str, Any], code: int = 200) -> Any:
        base = {"version": version("icedepot"), **restore_context(request, csrf)}
        return templates.TemplateResponse(request, name, {**base, **context}, code)

    @app.get("/browse", response_class=HTMLResponse)
    def folders_page(
        request: Request,
        collection: str = "",
        path: str = "",
        page: str = "1",
        view: str | None = None,
        sort: str | None = None,
    ) -> Response:
        if view is not None or sort is not None:
            return keep_choices(request, view, sort)
        offset = (page_number(page) - 1) * browse.PAGE_SIZE
        as_tree = known_view(request.cookies.get(VIEW_COOKIE)) == TREE
        order = browse.BY_NAME
        context: dict[str, Any] = {
            "view": None,
            "tree": None,
            "views": view_links(request),
            "place": "",
        }
        if as_tree:
            order = browse.parse_sort(request.cookies.get(SORT_COOKIE))
            context |= {"sort": order, "columns": sort_links(request, order)}
        try:
            with open_catalog() as cat:
                bucket = cat.last_bucket()
                if collection:
                    found = browse.folder(cat, bucket, collection, path, offset=offset, sort=order)
                    context["view"] = found
                    context["states"] = restore_states(bucket)
                    if bucket and found.total:
                        at = (collection, found.path)
                        context["in_s3"] = s3_folders.find(cat, bucket, at, S3_LISTED)
                else:
                    context["collections"] = browse.collections(cat, bucket, order)
                if as_tree:
                    context["tree"] = browse.tree(cat, bucket, collection, path)
        except browse.NotFound as error:
            return render(request, "folders.html", {"error": str(error), "view": None}, 404)
        except catalog.CatalogError as error:
            text = catalog_failed(error, "Folder view")
            return render(request, "folders.html", {"error": text, "view": None}, 503)
        if collection:
            place = {"collection": collection, "path": found.path}
            context["place"] = places.join(collection, found.path)
            context["links"] = _page_links(found.files, place, "/browse")
            if found.folders and found.files.total:
                context["closed"] = request.cookies.get(CLOSED_COOKIE, "").split(".")
            if found.total:
                context["scope"] = [("scope", "folder"), *place.items()]
                label = f"Add the whole folder ({found.total:,}) to the restore basket"
                context["all_label"] = label
        answer: Response = render(request, "folders.html", context)
        getting_started.looked_at(request, answer, getting_started.FOLDERS, open_catalog)
        return answer

    @app.get("/browse/tree", response_class=HTMLResponse)
    def tree_branch(
        request: Request, collection: str = "", path: str = "", pick: str = ""
    ) -> Response:
        """The folders of one branch of the tree, for its arrow: links, or with ``pick`` the
        choices of a form (specs/move-files)."""
        try:
            with open_catalog() as cat:
                found = browse.branches(cat, cat.last_bucket(), collection, path)
        except catalog.CatalogError as error:
            text = catalog_failed(error, "Folder tree")
            return render(request, "_folder_tree.html", {"error": text, "branches": []}, 503)
        return render(request, "_folder_tree.html", {"branches": found, "pick": bool(pick)})
