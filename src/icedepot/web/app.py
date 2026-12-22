# SPDX-License-Identifier: Apache-2.0
"""The FastAPI app for the local web interface."""

import sys
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from icedepot import setup_guide
from icedepot.core import archive_job, auth, catalog, cost, health, reveal, search, status
from icedepot.core import restore as restore_core
from icedepot.web import (
    archive,
    browse,
    delete,
    file,
    human,
    library,
    previews,
    restore,
    share,
    shell,
)
from icedepot.web.audit import Auditor, add_audit_routes
from icedepot.web.catalog_sync import CatalogSyncer
from icedepot.web.security import CSRF_FIELD, SecurityMiddleware, csrf_token
from icedepot.web.settings import ServerSettings

HERE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=HERE / "templates", context_processors=[shell.context])
templates.env.globals.update(SignIn=auth.SignIn, Status=health.Status)
templates.env.filters.update(
    size=archive_job.format_size, money=cost.format_money, gb=restore_core.gigabytes
)


def _plural(count: int, word: str, many: str = "") -> str:
    return f"{count:,} {word if count == 1 else many or word + 's'}"


def _icon(name: str, extra: str = "") -> Markup:
    """An icon of the vendored sprite. It only decorates: the text next to it says the same."""
    return Markup(
        '<svg class="icon {}" aria-hidden="true"><use href="/static/icons.svg#{}"></use></svg>'
    ).format(extra, name)


templates.env.filters.update(
    plural=_plural, day=human.day, moment=human.moment, ago=human.ago, taken=human.taken
)
templates.env.globals.update(icon=_icon)

OverviewProvider = shell.OverviewProvider


def app_version() -> str:
    return version("icedepot")


def _number(params: Any, name: str) -> int | None:
    text = params.get(name)
    if text is None or text == "":
        return None
    try:
        return int(text)
    except ValueError:
        raise search.SearchError(f"{name} must be a whole number, not {text!r}.") from None


def find(request: Request) -> tuple[dict[str, object], int]:
    """The search results for the page's query parameters, and the HTTP status."""
    params = request.query_params
    try:
        query = search.make_query(
            words=params.get("q", ""),
            kinds=params.getlist("type"),
            date_from=params.get("from"),
            date_to=params.get("to"),
            min_size=params.get("min_size"),
            max_size=params.get("max_size"),
            camera=params.get("camera"),
            collection=params.get("collection"),
            statuses=params.getlist("status"),
            sort=params.get("sort"),
            limit=_number(params, "limit"),
            offset=_number(params, "offset"),
        )
        with catalog.open_read_only() as archive_catalog:
            bucket = params.get("bucket") or archive_catalog.last_bucket()
            results = search.search(archive_catalog, bucket, query)
    except search.SearchError as error:
        return {"error": str(error)}, 400
    except catalog.CatalogError as error:
        return {"error": browse.catalog_failed(error, "Search")}, 500
    return results.as_dict(), 200


def create_app(
    settings: ServerSettings,
    overview: OverviewProvider = status.overview,
    *,
    runner: archive.ArchiveRunner | None = None,
    system: str = sys.platform,
    pick_folder: archive.FolderPicker | None = None,
    pick_files: archive.FilesPicker | None = None,
    preview_source: previews.PreviewSource | None = None,
    syncer: CatalogSyncer | None = None,
    connect: Callable[[], auth.Connection] = auth.connect,
    admin_client: delete.AdminClient = auth.admin_client,
    auditor: Auditor | None = None,
    show_folder: reveal.Run = reveal.show,
) -> FastAPI:
    """Build the app for one run of the server. No global state: tests make their own.

    `overview` reaches AWS; tests pass a fake. Routes are plain functions, so FastAPI runs the
    AWS calls in its thread pool and the server stays responsive. Archive work runs in its
    own worker thread (`runner`); tests pass one that runs it at once. `preview_source`
    reaches the catalog, the preview cache and, on a cache miss, AWS; tests pass their own.
    `connect` signs in for share links and deletes; tests pass one backed by moto.
    `admin_client` gives the IceDepotAdmin S3 client for deletes; tests pass their own.
    `auditor` runs the integrity audit as the server's one run; tests pass one with their
    own audit function. `show_folder` opens a folder in the system's file manager.
    """
    app = FastAPI(title="IceDepot", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    overview = last_overview = shell.LastOverview(overview)
    runner = runner or archive.ArchiveRunner(overview)
    syncer = syncer or CatalogSyncer(runner)
    auditor = auditor or Auditor(runner)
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

    @app.get("/api/search")
    def search_api(request: Request) -> JSONResponse:
        """Search the local catalog (specs/catalog-search). Only reads; no AWS call."""
        return JSONResponse(*find(request))

    source = preview_source or previews.PreviewSource()
    archive_runner = runner
    app.state.shell = shell.Shell(last_overview, lambda: archive_runner.job, source.open_catalog)
    archive.add_archive_routes(
        app,
        templates,
        settings,
        runner,
        system=system,
        pick_folder=pick_folder,
        pick_files=pick_files,
        open_catalog=source.open_catalog,
        show_folder=show_folder,
    )
    previews.add_preview_routes(app, source)
    browse.add_browse_routes(app, templates, source.open_catalog, csrf)
    file.add_file_routes(app, templates, source.open_catalog, csrf)
    library.add_library_routes(app, templates, source.open_catalog, csrf)
    restore.add_restore_routes(
        app,
        templates,
        settings,
        overview,
        source.open_catalog,
        system=system,
        show_folder=show_folder,
    )
    share.add_share_routes(
        app, templates, settings, connect=connect, open_catalog=source.open_catalog
    )
    delete.add_delete_routes(
        app,
        templates,
        settings,
        connect=connect,
        admin=admin_client,
        open_catalog=source.open_catalog,
    )

    add_audit_routes(app, templates, settings, overview, auditor, app_version)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": app_version()}

    @app.exception_handler(404)
    def not_found(request: Request, error: HTTPException) -> Response:
        """The page for an address IceDepot does not have. Routes with their own 404 send it
        themselves, so only unknown addresses come here."""
        if "text/html" not in request.headers.get("accept", ""):
            return JSONResponse({"detail": error.detail}, 404)
        return templates.TemplateResponse(request, "not_found.html", {}, status_code=404)

    app.add_middleware(SecurityMiddleware, settings=settings)
    return app
