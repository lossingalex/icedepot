# SPDX-License-Identifier: Apache-2.0
"""The share page: a time-limited link to a restored file or its preview (specs/share-links).

``GET /share?id=<object id>`` shows the choices, ``POST /share`` makes the link for the file
the page showed (``web.shown``) and shows it once. The link is never stored or logged. The page
gets fixed texts only: an error's own text (keys, AWS details) goes to the server's log, never
into a response.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from importlib.metadata import version
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from icedepot.core import auth, catalog, previews, restore, share
from icedepot.web import shown
from icedepot.web.archive import REFUSED, form_fields
from icedepot.web.browse import restore_states
from icedepot.web.file import wants_part
from icedepot.web.security import CSRF_FIELD, csrf_token
from icedepot.web.settings import ServerSettings

log = logging.getLogger(__name__)

Connect = Callable[[], auth.Connection]
OpenCatalog = Callable[[], catalog.Catalog]

NO_FILE = "This file is not in the catalog as an archived file."
CHANGED = "The archive changed since this page was shown. No link was made. Check the file again."
NOT_SIGNED_IN = "Not signed in to AWS. Sign in, then try again."
NOT_ARCHIVED = "This file is not in the bucket you are signed in to."
NO_PREVIEW = "This file has no preview to share."
NOT_RESTORED = (
    "This file is in Deep Archive. Restore it first, then make the link, "
    "or share its preview instead."
)
STILL_RESTORING = "This file is still being restored. Make the link once its restore is done."
NOT_MADE = "AWS did not make the link. The details are in the terminal window where IceDepot runs."
NO_CATALOG = (
    "The catalog cannot be read right now. "
    "The details are in the terminal window where IceDepot runs."
)
WRONG_HOURS = f"Choose {share.MIN_HOURS} to {share.MAX_HOURS} hours."


def _hours(text: str | None) -> int | None:
    try:
        hours = int(text or "")
    except ValueError:
        return None
    return hours if share.MIN_HOURS <= hours <= share.MAX_HOURS else None


def add_share_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: ServerSettings,
    *,
    connect: Connect = auth.connect,
    open_catalog: OpenCatalog = catalog.open_read_only,
) -> None:
    csrf = csrf_token(settings.token)

    def render(request: Request, context: dict[str, Any], code: int = 200) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "_share.html" if wants_part(request) else "share.html",
            {
                "part": wants_part(request),
                "version": version("icedepot"),
                "sign_in": context.get("error") == NOT_SIGNED_IN,
                "csrf": csrf,
                "csrf_field": CSRF_FIELD,
                "hour_choices": range(share.MIN_HOURS, share.MAX_HOURS + 1),
                "chosen_hours": share.DEFAULT_HOURS,
                "cost_text": share.COST_TEXT,
                **context,
            },
            code,
        )

    def describe(lookup: shown.Lookup) -> dict[str, Any] | None:
        """The file to share: key, name and whether it has a preview. Raises CatalogError."""
        with open_catalog() as cat:
            found = lookup(cat)
            if found is None or found.status != catalog.STATUS_VERIFIED:
                return None
            state = restore_states(found.bucket).get(found.key)
            return {
                "file": shown.reference(found),
                "bucket": found.bucket,
                "key": found.key,
                "name": found.rel_path.rsplit("/", 1)[-1],
                "has_preview": previews.best_variant(cat, found.id) is not None,
                "ready": state is not None and state.state == restore.READY,
            }

    @app.get("/share", response_class=HTMLResponse)
    def share_page(request: Request, id: str = "") -> HTMLResponse:
        try:
            item = describe(shown.by_id(id))
        except catalog.CatalogError as error:
            log.warning("Share page: catalog not read: %s", error)
            return render(request, {"item": None, "error": NO_CATALOG}, 503)
        if item is None:
            return render(request, {"item": None, "error": NO_FILE}, 404)
        # What can be shared at once comes first: the original only when its copy is ready.
        return render(request, {"item": item, "preview": item["has_preview"] and not item["ready"]})

    def make(item: dict[str, Any], hours: int, preview: bool) -> tuple[share.ShareLink | None, str]:
        """The link, or None and the fixed text to show."""
        connection = connect()
        if connection.bucket is not None and connection.bucket != item["bucket"]:
            return None, NOT_ARCHIVED  # the same key there can be another file
        try:
            with open_catalog() as cat:
                return share.make_link(
                    cat, connection, item["key"], hours=hours, preview=preview
                ), ""
        except share.NotSignedIn:
            return None, NOT_SIGNED_IN
        except share.StillRestoring:
            return None, STILL_RESTORING
        except share.NotRestored:
            return None, NOT_RESTORED
        except share.NoPreview:
            return None, NO_PREVIEW
        except share.NotArchived as error:
            log.warning("Share %s: %s", item["key"], error)
            return None, NOT_ARCHIVED
        except share.ShareError as error:
            log.warning("Share %s: link not made: %s", item["key"], error)
            return None, NOT_MADE
        except catalog.CatalogError as error:
            log.warning("Share %s: catalog not read: %s", item["key"], error)
            return None, NO_CATALOG

    @app.post("/share", response_class=HTMLResponse)
    async def make_share(request: Request) -> Response:
        fields = await form_fields(request, settings.token)
        if fields is None:
            return REFUSED
        try:
            item = await run_in_threadpool(describe, shown.by_form(fields))
        except catalog.CatalogError as error:
            log.warning("Share page: catalog not read: %s", error)
            return render(request, {"item": None, "error": NO_CATALOG}, 503)
        if item is None:
            return render(request, {"item": None, "error": CHANGED}, 409)
        preview = fields.get("what") == "preview"
        hours = _hours(fields.get("hours"))
        context: dict[str, Any] = {"item": item, "preview": preview}
        if hours is None:
            return render(request, {**context, "error": WRONG_HOURS}, 400)
        context["chosen_hours"] = hours
        link, problem = await run_in_threadpool(make, item, hours, preview)
        if link is None:
            return render(request, {**context, "error": problem}, 409)
        return render(
            request,
            {
                **context,
                "link": link,
                "shortened_text": share.shortened_text(link),
            },
        )
