# SPDX-License-Identifier: Apache-2.0
"""The setup page (specs/aws-setup-stack): ``/setup``. The setup steps as four phases, with what
IceDepot found by itself and what the person marked as done.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from icedepot import setup_guide
from icedepot.core import config, status
from icedepot.web import archive
from icedepot.web.guide import UPDATE_SETUP
from icedepot.web.look import MfaCheck
from icedepot.web.security import CSRF_FIELD, csrf_token
from icedepot.web.settings import ServerSettings

log = logging.getLogger(__name__)


def marked() -> tuple[str, ...]:
    """The phases the person marked as done; none when the settings cannot be read."""
    try:
        return config.load().setup_done
    except config.ConfigError as error:
        log.warning("Setup page: the settings cannot be read: %s", error)
        return ()


def mark(key: str, done: bool) -> None:
    """Keep or forget that a phase is done. Raises config.ConfigError or OSError."""

    def marked_now(now: config.Settings) -> config.Settings:
        kept = [name for name in now.setup_done if name != key and name in setup_guide.PHASE_KEYS]
        return replace(now, setup_done=tuple([*kept, key] if done else kept))

    config.change(marked_now)


def add_setup_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: ServerSettings,
    overview: Callable[[], status.Overview],
    mfa_on: MfaCheck,
) -> None:
    csrf = csrf_token(settings.token)

    @app.get("/setup", response_class=HTMLResponse)
    def setup(request: Request) -> HTMLResponse:
        connection = overview().connection
        phases = setup_guide.phases(connection.state, mfa_on(connection), marked())
        return templates.TemplateResponse(
            request,
            "setup.html",
            {
                "connection": connection,
                "phases": phases,
                "finished": all(phase.done for phase in phases),
                "keys": setup_guide,
                "template_name": setup_guide.TEMPLATE_NAME,
                "update_link": UPDATE_SETUP,
                "not_saved": request.query_params.get("not_saved") == "1",
                "csrf": csrf,
                "csrf_field": CSRF_FIELD,
            },
        )

    @app.post("/setup/mark")
    async def mark_phase(request: Request) -> Response:
        fields = await archive.form_fields(request, settings.token)
        if fields is None:
            return archive.REFUSED
        key = fields.get("phase", "")
        if key not in setup_guide.PHASE_KEYS or key == setup_guide.SIGN_IN:
            return PlainTextResponse("IceDepot has no such setup step to mark.\n", 400)
        try:
            mark(key, fields.get("done") == "1")
        except (config.ConfigError, OSError) as error:
            log.warning("Setup page: the settings cannot be saved: %s", error)
            return RedirectResponse("/setup?not_saved=1", status_code=303)
        return RedirectResponse("/setup", status_code=303)

    @app.get(f"/setup/{setup_guide.TEMPLATE_NAME}")
    def setup_template() -> Response:
        return Response(
            setup_guide.template_bytes(),
            media_type="application/yaml",
            headers={"content-disposition": f'attachment; filename="{setup_guide.TEMPLATE_NAME}"'},
        )
