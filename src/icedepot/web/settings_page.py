# SPDX-License-Identifier: Apache-2.0
"""The Settings page (specs/settings-page): ``/settings``. The room the previews saved on this
computer may take, the files to leave out of the archive (specs/leave-out-rules), and the access
of a phone over Wi-Fi (specs/phone-access), which is kept in memory only. Reads and writes this
computer's own files only: no AWS call.

(``web/settings.py`` holds something else: the port and the token of one run of the server.)
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from icedepot.core import config, phone, preview_cache, rules, scanner, sizes
from icedepot.web import archive
from icedepot.web.security import CSRF_FIELD, csrf_token
from icedepot.web.settings import ServerSettings
from icedepot.web.wifi import View

log = logging.getLogger(__name__)

NOT_SAVED = (
    "The IceDepot settings cannot be read or written, so nothing was changed. "
    "The details are in the terminal window where IceDepot runs."
)
# How long Save waits for room to be made before it answers. The rest goes on meanwhile.
WAIT_SECONDS = 3.0


def as_written(found: rules.Rules) -> dict[str, object]:
    """The rules as the form shows them."""
    return {
        "names": "\n".join(found.names),
        "types": found.types,
        "smaller_than": "" if found.smaller_than is None else sizes.exact(found.smaller_than),
        "larger_than": "" if found.larger_than is None else sizes.exact(found.larger_than),
    }


def add_settings_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: ServerSettings,
    keeper: preview_cache.Keeper,
    phone_access: Callable[[], View],
) -> None:
    """``phone_access`` gives the state of the access over Wi-Fi, which has its own routes
    (``web.wifi``)."""
    csrf = csrf_token(settings.token)

    def page(
        request: Request,
        problem: str = "",
        typed: str = "",
        code: int = 200,
        written: dict[str, object] | None = None,
        rules_problem: str = "",
    ) -> HTMLResponse:
        """The page. ``typed`` is a refused limit; ``written`` are refused rules, as they were
        written, and ``rules_problem`` says why."""
        saved = None
        try:
            saved = config.load()
        except (config.ConfigError, OSError) as error:
            log.warning("Settings page: the settings cannot be read: %s", error)
            problem, code = NOT_SAVED, 500
        limit = None if saved is None else saved.preview_limit
        done = request.query_params.get("saved")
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
                "saved": done in ("1", "more"),
                "rules_saved": done == "rules",
                "more": done == "more",
                "range": config,
                "rules": written
                or as_written(rules.NO_RULES if saved is None else saved.leave_out),
                "rules_problem": rules_problem,
                "types": rules.TYPES,
                "always": scanner.DEFAULT_IGNORE,
                "phone": phone_access(),
                "password_lengths": phone.PASSWORD_LENGTHS,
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

    def save_rules(request: Request, lists: dict[str, list[str]]) -> Response:
        names, types = lists.get("names", [""])[0], lists.get("type", [])
        smaller, larger = (lists.get(name, [""])[0] for name in ("smaller_than", "larger_than"))
        written: dict[str, object] = {
            "names": names,
            "types": types,
            "smaller_than": smaller,
            "larger_than": larger,
        }
        try:
            chosen = rules.checked(names.splitlines(), types, smaller, larger)
        except rules.RuleError as error:
            return page(request, code=400, written=written, rules_problem=str(error))
        try:
            config.save(replace(config.load(), leave_out=chosen))
        except (config.ConfigError, OSError) as error:
            log.warning("Settings page: the settings cannot be saved: %s", error)
            return page(request, code=500, written=written, rules_problem=NOT_SAVED)
        return RedirectResponse("/settings?saved=rules", status_code=303)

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

    @app.post("/settings/leave-out")
    async def save_leave_out(request: Request) -> Response:
        lists = await archive.form_lists(request, settings.token)
        if lists is None:
            return archive.REFUSED
        return await run_in_threadpool(save_rules, request, lists)
