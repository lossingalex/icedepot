# SPDX-License-Identifier: Apache-2.0
"""Folder view and timeline pages (specs/archive-browsing).

They only read the local catalog; thumbnails and previews come through ``/previews/``.
"""

from __future__ import annotations

from collections.abc import Callable
from importlib.metadata import version
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from icedepot.core import browse, catalog

OpenCatalog = Callable[[], catalog.Catalog]

MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def _page_number(text: str | None) -> int:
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


def month_name(item: browse.Month) -> str:
    return f"{MONTH_NAMES[item.month - 1]} {item.year}"


def add_browse_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    open_catalog: OpenCatalog = catalog.open_read_only,
) -> None:
    def render(request: Request, name: str, context: dict[str, Any], code: int = 200) -> Any:
        return templates.TemplateResponse(
            request, name, {"version": version("icedepot"), **context}, code
        )

    @app.get("/browse", response_class=HTMLResponse)
    def folders_page(
        request: Request, collection: str = "", path: str = "", page: str = "1"
    ) -> HTMLResponse:
        offset = (_page_number(page) - 1) * browse.PAGE_SIZE
        try:
            with open_catalog() as cat:
                bucket = cat.last_bucket()
                if not collection:
                    found = browse.collections(cat, bucket)
                    return render(request, "folders.html", {"collections": found, "view": None})
                view = browse.folder(cat, bucket, collection, path, offset=offset)
        except browse.NotFound as error:
            return render(request, "folders.html", {"error": str(error), "view": None}, 404)
        except catalog.CatalogError as error:
            return render(request, "folders.html", {"error": str(error), "view": None}, 503)
        base = {"collection": collection, "path": view.path}
        return render(
            request,
            "folders.html",
            {"view": view, "links": _page_links(view.files, base, "/browse")},
        )

    @app.get("/timeline", response_class=HTMLResponse)
    def timeline_page(request: Request, month: str = "", page: str = "1") -> HTMLResponse:
        offset = (_page_number(page) - 1) * browse.PAGE_SIZE
        try:
            with open_catalog() as cat:
                bucket = cat.last_bucket()
                if not month:
                    months = browse.timeline(cat, bucket)
                    years: dict[int, list[tuple[browse.Month, str]]] = {}
                    for item in months:
                        years.setdefault(item.year, []).append((item, month_name(item)))
                    return render(request, "timeline.html", {"years": years, "files": None})
                year, number = browse.parse_month(month)
                files = browse.month(cat, bucket, year, number, offset=offset)
        except browse.BrowseError as error:
            return render(request, "timeline.html", {"error": str(error), "files": None}, 400)
        except catalog.CatalogError as error:
            return render(request, "timeline.html", {"error": str(error), "files": None}, 503)
        title = month_name(browse.Month(year, number, files.total))
        return render(
            request,
            "timeline.html",
            {
                "files": files,
                "title": title,
                "links": _page_links(files, {"month": month.strip()}, "/timeline"),
            },
        )
