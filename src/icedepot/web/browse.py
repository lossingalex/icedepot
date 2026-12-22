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
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from icedepot.core import browse, catalog, restore
from icedepot.web.security import CSRF_FIELD

OpenCatalog = Callable[[], catalog.Catalog]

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


def here(request: Request) -> str:
    """This page's local address, to come back to after adding files to the restore basket."""
    query = urlencode([(k, v) for k, v in request.query_params.multi_items() if k != "added"])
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
        "scope": None,
    }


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
        request: Request, collection: str = "", path: str = "", page: str = "1"
    ) -> HTMLResponse:
        offset = (page_number(page) - 1) * browse.PAGE_SIZE
        try:
            with open_catalog() as cat:
                bucket = cat.last_bucket()
                if not collection:
                    found = browse.collections(cat, bucket)
                    return render(request, "folders.html", {"collections": found, "view": None})
                view = browse.folder(cat, bucket, collection, path, offset=offset)
                states = restore_states(bucket)
        except browse.NotFound as error:
            return render(request, "folders.html", {"error": str(error), "view": None}, 404)
        except catalog.CatalogError as error:
            text = catalog_failed(error, "Folder view")
            return render(request, "folders.html", {"error": text, "view": None}, 503)
        base = {"collection": collection, "path": view.path}
        return render(
            request,
            "folders.html",
            {
                "view": view,
                "states": states,
                "links": _page_links(view.files, base, "/browse"),
                "scope": [("scope", "folder"), ("collection", collection), ("path", view.path)],
                "all_label": f"Add the whole folder ({view.total}) to the restore basket",
            },
        )
