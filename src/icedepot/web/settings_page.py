# SPDX-License-Identifier: Apache-2.0
"""The Settings page (specs/settings-page): ``/settings``. The room the previews saved on this
computer may take. Reads and writes this computer's own files only: no AWS call.

(``web/settings.py`` holds something else: the port and the token of one run of the server.)
"""

from __future__ import annotations

import logging
from dataclasses import replace

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from icedepot.core import config, preview_cache
from icedepot.web import archive
from icedepot.web.security import CSRF_FIELD, csrf_token
from icedepot.web.settings import ServerSettings

log = logging.getLogger(__name__)

NOT_SAVED = (
    "The IceDepot settings cannot be read or written, so nothing was changed. "
    "The details are in the terminal window where IceDepot runs."
)
# How long Save waits for room to be made before it answers. The rest goes on meanwhile.
WAIT_SECONDS = 3.0


def add_settings_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: ServerSettings,
    keeper: preview_cache.Keeper,
) -> None:
    csrf = csrf_token(settings.token)

    def page(request: Request, problem: str = "", typed: str = "", code: int = 200) -> HTMLResponse:
        limit = None
        try:
            limit = config.load().preview_limit
        except (config.ConfigError, OSError) as error:
            log.warning("Settings page: the settings cannot be read: %s", error)
            problem, code = NOT_SAVED, 500
        return templates.TemplateResponse(
            request,
            "settings.html",
            {
                "limit": limit,
                "limit_bytes": (limit or 0) * preview_cache.GB,
                "used": preview_cache.usage(keeper.root),
                "folder": keeper.root,
                "typed": typed,
                "problem": problem,
                "saved": request.query_params.get("saved") in ("1", "more"),
                "more": request.query_params.get("saved") == "more",
                "range": config,
                "csrf": csrf,
                "csrf_field": CSRF_FIELD,
            },
            status_code=code,
        )

    def save(request: Request, typed: str) -> Response:
        try:
            limit = config.validate_preview_limit(typed)
        except config.ConfigError as error:
            return page(request, str(error), typed, 400)
        try:
            chosen = replace(config.load(), preview_limit_gb=limit)
            config.save(chosen)
        except (config.ConfigError, OSError) as error:
            log.warning("Settings page: the settings cannot be saved: %s", error)
            return page(request, NOT_SAVED, typed, 500)
        done = keeper.make_room_soon(preview_cache.limit_bytes(chosen), WAIT_SECONDS)
        return RedirectResponse(f"/settings?saved={'1' if done else 'more'}", status_code=303)

    @app.get("/settings", response_class=HTMLResponse)
    def settings_page(request: Request) -> HTMLResponse:
        return page(request)

    @app.post("/settings/previews")
    async def save_preview_limit(request: Request) -> Response:
        fields = await archive.form_fields(request, settings.token)
        if fields is None:
            return archive.REFUSED
        # In a thread: making room may take a few seconds.
        return await run_in_threadpool(save, request, fields.get("limit", ""))
