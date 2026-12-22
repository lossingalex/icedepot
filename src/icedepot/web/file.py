# SPDX-License-Identifier: Apache-2.0
"""The page of one archived file (specs/archive-browsing).

``GET /file?id=<object id>`` shows its largest stored preview, what the catalog knows about it
and what can be done with it. The viewer asks for the same address and gets the facts only. It
reads the local catalog and the local restore records, and makes no AWS call.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from importlib.metadata import version
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from icedepot.core import browse, catalog, restore
from icedepot.web import browse as browse_pages

OpenCatalog = Callable[[], catalog.Catalog]

log = logging.getLogger(__name__)

NO_FILE = "This file is not in the archive. It may have been deleted, or the catalog changed."


def wants_part(request: Request) -> bool:
    """Whether a script of a page asks for a part to put in it, instead of a whole page."""
    return request.headers.get("hx-request") == "true"


def object_id(text: str | None) -> int | None:
    try:
        return int(text or "")
    except ValueError:
        return None


def length(seconds: float | None) -> str:
    """The length of a video: ``0:42``, ``12:05`` or ``1:02:03``."""
    if seconds is None:
        return ""
    whole = max(0, round(seconds))
    minutes, rest = divmod(whole, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{rest:02}" if hours else f"{minutes}:{rest:02}"


def in_basket(bucket: str | None, key: str) -> bool:
    """Whether the file waits in the open restore basket. False when it cannot be known."""
    if bucket is None or not restore.store_path().exists():
        return False
    try:
        with restore.open_store() as store:
            open_id = store.open_id(bucket)
            basket = store.basket(open_id) if open_id else None
            return basket is not None and any(item.key == key for item in basket.items)
    except restore.RestoreError as error:
        log.warning("The restore records cannot be read: %s", error)
        return False


def add_file_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    open_catalog: OpenCatalog = catalog.open_read_only,
    csrf: str = "",
) -> None:
    @app.get("/file", response_class=HTMLResponse)
    def file_page(request: Request, id: str = "") -> Any:
        part = wants_part(request)
        name = "_file.html" if part else "file.html"

        def render(context: dict[str, Any], code: int = 200) -> Any:
            base = {
                "version": version("icedepot"),
                **browse_pages.restore_context(request, csrf),
                "part": part,
            }
            return templates.TemplateResponse(request, name, {**base, **context}, code)

        number = object_id(id)
        try:
            with open_catalog() as cat:
                bucket = cat.last_bucket()
                if number is None:
                    raise browse.NotFound(NO_FILE)
                found = browse.details(cat, bucket, number)
        except browse.NotFound:
            return render({"error": NO_FILE, "file": None}, 404)
        except catalog.CatalogError as error:
            text = browse_pages.catalog_failed(error, "File page")
            return render({"error": text, "file": None}, 503)
        key = found.item.key
        return render(
            {
                "file": found,
                "item": found.item,
                "state": browse_pages.restore_states(bucket).get(key),
                "in_basket": in_basket(bucket, key),
                "length": length(found.media.duration_s if found.media else None),
            }
        )
