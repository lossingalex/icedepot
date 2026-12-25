# SPDX-License-Identifier: Apache-2.0
"""The health page: ``/health``. The sign-in, the bucket checks, the catalog sync and the audit in
one place (specs/bucket-health, specs/aws-sign-in, specs/catalog-sync, specs/integrity-audit).
"""

from __future__ import annotations

from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from icedepot.core import auth, status
from icedepot.web import archive, look
from icedepot.web.audit import Auditor
from icedepot.web.catalog_sync import CatalogSyncer, SyncView
from icedepot.web.look import look_answer
from icedepot.web.security import CSRF_FIELD, csrf_token
from icedepot.web.settings import ServerSettings


def add_health_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: ServerSettings,
    overview: Callable[[], status.Overview],
    *,
    aws: look.Look,
    syncer: CatalogSyncer,
    auditor: Auditor,
) -> None:
    csrf = csrf_token(settings.token)

    def parts(seen: look.Seen, sync: SyncView) -> dict[str, object]:
        return {
            "overview": seen.overview,
            "mfa": seen.mfa,
            "audit": auditor.view(),
            "csrf": csrf,
            "csrf_field": CSRF_FIELD,
        }

    @app.get("/health/aws", response_class=HTMLResponse)
    def fill_in(request: Request, mark: str = "") -> Response:
        """The parts of the health page that wait for AWS, for a page that shows ``mark``."""
        return look_answer(
            request,
            templates,
            aws,
            syncer,
            "_health_aws.html",
            mark,
            lambda seen, sync: {**parts(seen, sync), "first": mark.startswith("0")},
        )

    @app.get("/health", response_class=HTMLResponse)
    def health_page(request: Request, wait: str = "", check: str = "") -> HTMLResponse:
        seen = aws.result(bool(check)) if wait else aws.open(bool(check))
        connection = seen.connection
        if connection is not None:
            syncer.start_when_old(connection)
        sync = syncer.view()
        return templates.TemplateResponse(
            request,
            "health.html",
            {
                **parts(seen, sync),
                "seen": seen,
                "connection": connection,
                "sync": sync,
                "busy": request.query_params.get("busy") == "1",
            },
        )

    @app.get("/health/live", response_class=HTMLResponse)
    def live() -> HTMLResponse:
        """Asked every 2 seconds by a page that waits for a sync or an audit. Empty while one
        runs; then it tells the page to load again. No AWS call."""
        running = syncer.view().running or auditor.view().running
        return HTMLResponse("", headers={} if running else {"HX-Refresh": "true"})

    @app.get("/audit")
    def audit_page() -> RedirectResponse:
        """The address the audit had before the health page."""
        return RedirectResponse("/health#audit", status_code=303)

    @app.post("/audit")
    async def audit_now(request: Request) -> Response:
        fields = await archive.form_fields(request, settings.token)
        if fields is None:
            return archive.REFUSED
        current = await run_in_threadpool(overview)
        started = auditor.start(current.connection, fields.get("check_objects") == "on")
        ready = current.connection.state is auth.SignIn.READY
        target = "/health#audit" if started or not ready else "/health?busy=1#audit"
        return RedirectResponse(target, status_code=303)

    @app.post("/catalog/sync")
    async def sync_now(request: Request) -> Response:
        if await archive.form_fields(request, settings.token) is None:
            return archive.REFUSED
        current = await run_in_threadpool(overview)
        syncer.start(current.connection)
        return RedirectResponse("/health#catalog", status_code=303)
