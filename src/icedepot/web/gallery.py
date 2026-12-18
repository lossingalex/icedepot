# SPDX-License-Identifier: Apache-2.0
"""The gallery page: search and filters over the archive, in a thumbnail grid with a lightbox.

specs/archive-browsing and specs/catalog-search. It only reads the local catalog; thumbnails
and previews come through ``/previews/``. The form is a plain GET form, so it works without
JavaScript and every search has its own address.
"""

from __future__ import annotations

from collections.abc import Callable
from importlib.metadata import version
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from icedepot.core import browse, catalog, search
from icedepot.web import browse as browse_pages

OpenCatalog = Callable[[], catalog.Catalog]

# The form's fields, named like the search command's options and /api/search.
FIELDS = ("q", "from", "to", "min_size", "max_size", "camera", "collection", "sort")
SORT_LABELS = {
    "newest": "Newest first",
    "oldest": "Oldest first",
    "path": "By folder and name",
    "largest": "Largest first",
    "smallest": "Smallest first",
    "best": "Best match",
}
KIND_LABELS = {"photo": "Photos", "video": "Videos", "other": "Other files"}


def _page_number(text: str | None) -> int:
    try:
        return max(1, int(text or "1"))
    except ValueError:
        return 1


def form_values(request: Request) -> dict[str, Any]:
    """The values the page was asked with, to fill the form again."""
    params = request.query_params
    values: dict[str, Any] = {name: params.get(name, "") for name in FIELDS}
    values["type"] = [kind for kind in params.getlist("type") if kind in KIND_LABELS]
    return values


def make_query(values: dict[str, Any], page: int) -> search.Query:
    """A checked search for the form's values and page. Raises search.SearchError."""
    return search.make_query(
        words=values["q"],
        kinds=values["type"],
        date_from=values["from"] or None,
        date_to=values["to"] or None,
        min_size=values["min_size"] or None,
        max_size=values["max_size"] or None,
        camera=values["camera"] or None,
        collection=values["collection"] or None,
        sort=values["sort"] or ("best" if values["q"].strip() else "newest"),
        limit=browse.PAGE_SIZE,
        offset=(page - 1) * browse.PAGE_SIZE,
    )


def _links(values: dict[str, Any], page: int, files: browse.Page) -> dict[str, str]:
    base = [(name, values[name]) for name in FIELDS if values[name]]
    base += [("type", kind) for kind in values["type"]]
    links = {}
    if files.has_previous:
        links["previous"] = "/gallery?" + urlencode([*base, ("page", str(page - 1))])
    if files.has_next:
        links["next"] = "/gallery?" + urlencode([*base, ("page", str(page + 1))])
    return links


def add_gallery_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    open_catalog: OpenCatalog = catalog.open_read_only,
    csrf: str = "",
) -> None:
    @app.get("/gallery", response_class=HTMLResponse)
    def gallery_page(request: Request) -> HTMLResponse:
        values = form_values(request)
        page = _page_number(request.query_params.get("page"))
        context: dict[str, Any] = {
            **browse_pages.restore_context(request, csrf),
            "version": version("icedepot"),
            "values": values,
            "sorts": SORT_LABELS,
            "kinds": KIND_LABELS,
            "collections": [],
            "files": None,
            "error": None,
        }
        code = 200
        try:
            with open_catalog() as cat:
                bucket = cat.last_bucket()
                context["collections"] = [c.name for c in browse.collections(cat, bucket)]
                query = make_query(values, page)
                results = search.search(cat, bucket, query)
                items = browse.items(cat, [hit.id for hit in results.items])
            files = browse.Page(items, results.total, query.offset, query.limit)
            context["files"] = files
            context["links"] = _links(values, page, files)
            scope = [("scope", "search")] + [(name, values[name]) for name in FIELDS]
            context["scope"] = scope + [("type", kind) for kind in values["type"]]
            context["all_label"] = f"Add all {files.total} found to the restore basket"
        except search.SearchError as error:
            context["error"] = str(error)
            code = 400
        except catalog.CatalogError as error:
            context["error"] = browse_pages.catalog_failed(error, "Gallery")
            code = 503
        return templates.TemplateResponse(request, "gallery.html", context, code)
