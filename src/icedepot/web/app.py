# SPDX-License-Identifier: Apache-2.0
"""The FastAPI app for the local web interface."""

import sys
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from icedepot import setup_guide
from icedepot.core import archive_job, auth, cost, health, status
from icedepot.web import archive, browse, previews
from icedepot.web.catalog_sync import CatalogSyncer
from icedepot.web.security import CSRF_FIELD, SecurityMiddleware, csrf_token
from icedepot.web.settings import ServerSettings

HERE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.globals.update(SignIn=auth.SignIn, Status=health.Status)
templates.env.filters.update(size=archive_job.format_size, money=cost.format_money)


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


templates.env.filters["plural"] = _plural

OverviewProvider = Callable[[], status.Overview]


def app_version() -> str:
    return version("icedepot")


def create_app(
    settings: ServerSettings,
    overview: OverviewProvider = status.overview,
    *,
    runner: archive.ArchiveRunner | None = None,
    system: str = sys.platform,
    pick_folder: archive.FolderPicker = archive.pick_with_finder,
    preview_source: previews.PreviewSource | None = None,
    syncer: CatalogSyncer | None = None,
) -> FastAPI:
    """Build the app for one run of the server. No global state: tests make their own.

    `overview` reaches AWS; tests pass a fake. Routes are plain functions, so FastAPI runs the
    AWS calls in its thread pool and the server stays responsive. Archive work runs in its
    own worker thread (`runner`); tests pass one that runs it at once. `preview_source`
    reaches the catalog, the preview cache and, on a cache miss, AWS; tests pass their own.
    """
    app = FastAPI(title="IceDepot", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    runner = runner or archive.ArchiveRunner(overview)
    syncer = syncer or CatalogSyncer(runner)
    csrf = csrf_token(settings.token)

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> HTMLResponse:
        current = overview()
        if current.connection.state is auth.SignIn.READY:
            syncer.start_once(current.connection)
        return templates.TemplateResponse(
            request,
            "home.html",
            {
                "version": app_version(),
                "overview": current,
                "sign_in_steps": setup_guide.sign_in_steps(),
                "sync": syncer.view(),
                "csrf": csrf,
                "csrf_field": CSRF_FIELD,
            },
        )

    @app.post("/catalog/sync")
    async def sync_now(request: Request) -> Response:
        if await archive.form_fields(request, settings.token) is None:
            return archive.REFUSED
        current = await run_in_threadpool(overview)
        syncer.start(current.connection)
        return RedirectResponse("/", status_code=303)

    @app.get("/setup", response_class=HTMLResponse)
    def setup(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "setup.html",
            {
                "version": app_version(),
                "steps": setup_guide.steps(),
                "template_name": setup_guide.TEMPLATE_NAME,
            },
        )

    @app.get(f"/setup/{setup_guide.TEMPLATE_NAME}")
    def setup_template() -> Response:
        return Response(
            setup_guide.template_bytes(),
            media_type="application/yaml",
            headers={"content-disposition": f'attachment; filename="{setup_guide.TEMPLATE_NAME}"'},
        )

    archive.add_archive_routes(
        app,
        templates,
        settings,
        runner,
        system=system,
        pick_folder=pick_folder,
    )

    source = preview_source or previews.PreviewSource()
    previews.add_preview_routes(app, source)
    browse.add_browse_routes(app, templates, source.open_catalog)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": app_version()}

    app.add_middleware(SecurityMiddleware, settings=settings)
    return app
