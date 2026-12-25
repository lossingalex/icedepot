# SPDX-License-Identifier: Apache-2.0
"""The library: every archived file by month, with search and filters (specs/archive-browsing).

It only reads the local catalog and the local restore records; thumbnails and previews come
through ``/previews/``. The search is a plain GET form and every filter is a link, so it works
without JavaScript and every search has its own address.
"""

from __future__ import annotations

import calendar
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import groupby
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from icedepot.core import browse, catalog, restore, search
from icedepot.web import browse as browse_pages

OpenCatalog = Callable[[], catalog.Catalog]

PATH = "/library"
# The form's fields, named like the search command's options and /api/search.
FIELDS = ("q", "from", "to", "min_size", "max_size", "camera", "collection", "sort")
MORE_FIELDS = ("from", "to", "min_size", "max_size", "camera", "collection")
SORT_LABELS = {
    "newest": "Newest first",
    "oldest": "Oldest first",
    "path": "By folder and name",
    "largest": "Largest first",
    "smallest": "Smallest first",
    "best": "Best match",
}
BY_DATE = ("newest", "oldest")
KIND_LABELS = {"photo": "Photos", "video": "Videos", "other": "Other files"}
# The `state` filter: files with a restored copy, or with one on its way.
STATE_LABELS = {restore.READY: "Ready", restore.REQUESTED: "Restoring"}
STATE_NAMES = {"ready": restore.READY, "restoring": restore.REQUESTED}
MONTH_NAMES = tuple(calendar.month_name)  # January is 1
NO_DATE = "No date"


@dataclass(frozen=True)
class Group:
    """The files of one month on this page. ``total`` counts the month's other pages too."""

    key: str
    title: str
    items: list[browse.Item]
    total: int


@dataclass(frozen=True)
class Chip:
    label: str
    count: int
    url: str
    on: bool


def month_title(key: str) -> str:
    """``July 2019`` from ``2019-07``."""
    try:
        year, month = browse.parse_month(key)
    except browse.BrowseError:
        return NO_DATE
    return f"{MONTH_NAMES[month]} {year}"


def month_range(key: str) -> tuple[str, str]:
    """The first and last day of a month written YYYY-MM."""
    year, month = browse.parse_month(key)
    last = calendar.monthrange(year, month)[1]
    return f"{key}-01", f"{key}-{last:02d}"


def form_values(request: Request) -> dict[str, Any]:
    """The values the page was asked with, to fill the form again."""
    params = request.query_params
    values: dict[str, Any] = {name: params.get(name, "") for name in FIELDS}
    values["type"] = [kind for kind in params.getlist("type") if kind in KIND_LABELS]
    values["state"] = params.get("state", "") if params.get("state") in STATE_NAMES else ""
    return values


def make_query(
    values: dict[str, Any], page: int, states: dict[str, restore.FileState]
) -> search.Query:
    """A checked search for the form's values and page. Raises search.SearchError."""
    query = search.make_query(
        words=values["q"],
        kinds=values["type"],
        date_from=values["from"] or None,
        date_to=values["to"] or None,
        min_size=values["min_size"] or None,
        max_size=values["max_size"] or None,
        camera=values["camera"] or None,
        folder=values["collection"] or None,
        sort=values["sort"] or ("best" if values["q"].strip() else "newest"),
        limit=browse.PAGE_SIZE,
        offset=(page - 1) * browse.PAGE_SIZE,
    )
    wanted = STATE_NAMES.get(values["state"])
    if wanted is None:
        return query
    return replace(
        query, keys=frozenset(key for key, state in states.items() if state.state == wanted)
    )


def address(values: dict[str, Any], *, page: int = 1, mark: str = "", **changes: Any) -> str:
    """The library's address for these values, with ``changes`` made to them."""
    wanted = {**values, **changes}
    pairs = [(name, wanted[name]) for name in FIELDS if wanted[name]]
    pairs += [("type", kind) for kind in wanted["type"]]
    if wanted["state"]:
        pairs.append(("state", wanted["state"]))
    if page > 1:
        pairs.append(("page", str(page)))
    return PATH + (f"?{urlencode(pairs)}" if pairs else "") + (f"#{mark}" if mark else "")


def groups(items: list[browse.Item], months: list[tuple[str, int]]) -> list[Group]:
    """The page's items under their months, in the order they come."""
    totals = dict(months)
    return [
        Group(key, month_title(key), list(found), totals.get(key, 0))
        for key, found in groupby(items, key=lambda item: item.taken[:7])
    ]


def years(values: dict[str, Any], sort: str, months: list[tuple[str, int]]) -> list[dict[str, str]]:
    """Links to where each year starts, on whichever page that is. Newest year first."""
    found: dict[str, dict[str, str]] = {}
    before = 0
    for key, count in months if sort == "newest" else reversed(months):
        year = key[:4]
        if key and year not in found:
            page = before // browse.PAGE_SIZE + 1
            found[year] = {"year": year, "url": address(values, page=page, mark=f"y{year}")}
        before += count
    ordered = [found[year] for year in sorted(found, reverse=True)]
    return ordered if len(ordered) > 1 else []


def chips(
    values: dict[str, Any], outline: search.Outline, states: dict[str, restore.FileState]
) -> list[Chip]:
    """One tap filters: all files, each type that is there, and files being restored or ready."""
    total = sum(outline.kinds.values())
    plain = not values["type"] and not values["state"]
    found = [Chip("All", total, address(values, type=[], state=""), plain)]
    for kind, label in KIND_LABELS.items():
        on = kind in values["type"]
        if outline.kinds[kind] or on:
            url = address(values, type=[] if on else [kind])
            found.append(Chip(label, outline.kinds[kind], url, on))
    for name, state in STATE_NAMES.items():
        on = values["state"] == name
        count = sum(1 for one in states.values() if one.state == state)
        if count or on:
            url = address(values, state="" if on else name)
            found.append(Chip(STATE_LABELS[state], count, url, on))
    return found


def add_library_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    open_catalog: OpenCatalog = catalog.open_read_only,
    csrf: str = "",
) -> None:
    @app.get(PATH, response_class=HTMLResponse)
    def library_page(request: Request) -> HTMLResponse:
        values = form_values(request)
        page = browse_pages.page_number(request.query_params.get("page"))
        context: dict[str, Any] = {
            **browse_pages.restore_context(request, csrf),
            "values": values,
            "more": any(values[name] for name in MORE_FIELDS),
            "sorts": SORT_LABELS,
            "folders": [],
            "files": None,
            "error": None,
        }
        code = 200
        try:
            with open_catalog() as cat:
                bucket = cat.last_bucket()
                top = [c.name for c in browse.collections(cat, bucket) if c.files]
                chosen = values["collection"].strip("/")  # it can also be one further down
                context["folders"] = top + ([chosen] if chosen and chosen not in top else [])
                states = browse_pages.restore_states(bucket)
                query = make_query(values, page, states)
                results = search.search(cat, bucket, query)
                outline = search.outline(cat, bucket, query)
                items = browse.items(cat, [hit.id for hit in results.items])
            files = browse.Page(items, results.total, query.offset, query.limit)
            by_date = query.sort in BY_DATE
            context["files"] = files
            context["states"] = states
            context["size"] = outline.size
            context["chips"] = chips(values, outline, states)
            context["groups"] = groups(items, outline.months) if by_date else None
            context["years"] = years(values, query.sort, outline.months) if by_date else []
            context["links"] = {
                **({"previous": address(values, page=page - 1)} if files.has_previous else {}),
                **({"next": address(values, page=page + 1)} if files.has_next else {}),
            }
            # Not for the whole library, nor for files whose restore was already asked for.
            narrowed = values["q"] or values["type"] or context["more"]
            if narrowed and not values["state"] and files.total <= restore.MAX_FILES:
                scope = [("scope", "search")] + [(name, values[name]) for name in FIELDS]
                context["scope"] = scope + [("type", kind) for kind in values["type"]]
            context["all_label"] = f"Add all {files.total} to the restore basket"
        except search.SearchError as error:
            context["error"] = str(error)
            code = 400
        except catalog.CatalogError as error:
            context["error"] = browse_pages.catalog_failed(error, "Library")
            code = 503
        return templates.TemplateResponse(request, "library.html", context, code)

    # The pages the library took over: bookmarks and links still work.

    @app.get("/gallery")
    def old_gallery(request: Request) -> RedirectResponse:
        query = request.url.query
        return RedirectResponse(f"{PATH}?{query}" if query else PATH, 301)

    @app.get("/timeline")
    def old_timeline(month: str = "") -> RedirectResponse:
        try:
            first, last = month_range(month.strip())
        except browse.BrowseError:
            return RedirectResponse(PATH, 301)
        query = urlencode([("from", first), ("to", last), ("sort", "oldest")])
        return RedirectResponse(f"{PATH}?{query}", 301)
