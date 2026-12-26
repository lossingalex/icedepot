# SPDX-License-Identifier: Apache-2.0
"""The FastAPI app for the local web interface."""

import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from icedepot.core import (
    archive_job,
    auth,
    aws_login,
    catalog,
    cost,
    health,
    phone,
    reveal,
    search,
    status,
)
from icedepot.core import restore as restore_core
from icedepot.web import (
    archive,
    browse,
    delete,
    delete_places,
    file,
    human,
    library,
    look,
    move,
    previews,
    restore,
    share,
    shell,
    shown,
)
from icedepot.web.about import add_about_routes
from icedepot.web.audit import Auditor
from icedepot.web.catalog_sync import CatalogSyncer
from icedepot.web.delete_limit import add_delete_limit_routes
from icedepot.web.getting_started import add_first_steps_route
from icedepot.web.guide import USER_NAME_CHANGED, ask
from icedepot.web.health import add_health_routes
from icedepot.web.lock import LockWatch, add_lock_routes
from icedepot.web.overview import add_overview_routes
from icedepot.web.phone import create_phone_app
from icedepot.web.security import SecurityMiddleware, csrf_token
from icedepot.web.settings import ServerSettings
from icedepot.web.settings_page import add_settings_routes
from icedepot.web.setup import add_setup_routes
from icedepot.web.sign_in import SignInDesk, add_sign_in_routes
from icedepot.web.sign_out import SignOutDesk, add_sign_out_routes
from icedepot.web.wifi import WifiAccess, add_wifi_routes

HERE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=HERE / "templates", context_processors=[shell.context])
templates.env.globals.update(
    SignIn=auth.SignIn,
    Status=health.Status,
    basket_files=restore_core.MAX_FILES,
    name_changed_link=USER_NAME_CHANGED,
    NO_RIGHTS=auth.NO_RIGHTS,
)
templates.env.filters.update(
    size=archive_job.format_size, money=cost.format_money, gb=restore_core.gigabytes
)


def _plural(count: int, word: str, many: str = "") -> str:
    return f"{count:,} {word if count == 1 else many or word + 's'}"


def _grouped(value: int) -> str:
    return f"{value:,}"


def _icon(name: str, extra: str = "") -> Markup:
    """An icon of the vendored sprite. It only decorates: the text next to it says the same."""
    return Markup(
        '<svg class="icon {}" aria-hidden="true"><use href="/static/icons.svg#{}"></use></svg>'
    ).format(extra, name)


templates.env.filters.update(
    plural=_plural,
    number=_grouped,
    day=human.day,
    moment=human.moment,
    ago=human.ago,
    taken=human.taken,
    local_day=human.local_day,
    file_reference=shown.reference,
)
templates.env.globals.update(icon=_icon, ask=ask)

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
            folder=params.get("folder") or params.get("collection"),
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
    last_drag: archive.DragReader | None = None,
    preview_source: previews.PreviewSource | None = None,
    syncer: CatalogSyncer | None = None,
    connect: Callable[[], auth.Connection] = auth.connect,
    admin_client: delete.AdminClient = auth.admin_client,
    auditor: Auditor | None = None,
    show_folder: reveal.Run = reveal.show,
    mfa_on: look.MfaCheck = status.mfa_on,
    steps: look.Steps | None = None,
    start_look: look.Start | None = None,
    desk: SignInDesk | None = None,
    find_cli: Callable[[], aws_login.Cli | None] = aws_login.installed,
    home_addresses: Callable[[], list[str]] = phone.home_addresses,
    phone_folder: Callable[[], Path] = phone.pictures_folder,
) -> FastAPI:
    """Build the app for one run of the server. No global state: tests make their own.

    `overview` reaches AWS; tests pass a fake. Routes are plain functions, so FastAPI runs the
    AWS calls in its thread pool and the server stays responsive. Archive work runs in its
    own worker thread (`runner`); tests pass one that runs it at once. `preview_source`
    reaches the catalog, the preview cache and, on a cache miss, AWS; tests pass their own.
    `connect` signs in for share links, deletes and unlocking; tests pass one backed by moto.
    `admin_client` gives the IceDepotAdmin S3 client for deletes; tests pass their own.
    `auditor` runs the integrity audit as the server's one run; tests pass one with their
    own audit function. `show_folder` opens a folder in the system's file manager.
    `mfa_on` asks AWS whether the signed-in user has MFA. `steps` gives the overview step by
    step, for the pages that fill in as AWS answers (by default the steps of `overview`), and
    `start_look` runs that work; tests may run it at once. `desk` signs in with the AWS CLI;
    tests pass one with a stand-in for it. The server stops it when it ends. `find_cli` finds
    the AWS CLI that signs out. `home_addresses` gives this computer's addresses on the home
    network, and `phone_folder` the folder for what a phone sends.
    """

    @asynccontextmanager
    async def until_stopped(app: FastAPI) -> AsyncIterator[None]:
        yield
        await run_in_threadpool(app.state.wifi.turn_off)
        await run_in_threadpool(app.state.desk.close)
        await run_in_threadpool(app.state.sign_out_desk.close)

    app = FastAPI(
        title="IceDepot", docs_url=None, redoc_url=None, openapi_url=None, lifespan=until_stopped
    )
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    if steps is None:
        whole = overview
        steps = status.steps if overview is status.overview else lambda: iter([whole()])
    provider = overview
    overview = last_overview = shell.LastOverview(overview, locks := LockWatch())
    aws = look.Look(steps, mfa_on, last_overview.keep, start=start_look or look.start_thread)
    runner = runner or archive.ArchiveRunner(provider)
    runner.tell(last_overview.keep)
    syncer = syncer or CatalogSyncer(runner)
    auditor = auditor or Auditor(runner)
    csrf = csrf_token(settings.token)

    @app.get("/api/search")
    def search_api(request: Request) -> JSONResponse:
        """Search the local catalog (specs/catalog-search). Only reads; no AWS call."""
        return JSONResponse(*find(request))

    def up_to_date(bucket: str) -> bool:
        """Look at ``bucket``, and sync when something changed. False when that was not possible."""
        last = last_overview.last
        if last is None or last.connection.bucket != bucket:
            return False
        return syncer.refresh(last.connection)

    source = preview_source or previews.PreviewSource()
    app.state.moves = last_moves = move.Moves()
    archive_runner = runner
    deleter = delete_places.Deleter(runner)
    app.state.wifi = wifi = WifiAccess(
        settings.port,
        lambda access: create_phone_app(
            access, templates, HERE / "static", archive_runner, source, folder=phone_folder
        ),
        addresses=home_addresses,
    )
    frame = shell.Shell(
        last_overview,
        lambda: archive_runner.current,
        source.open_catalog,
        locks,
        deleter.pill,
        lambda: wifi.on,
    )
    app.state.shell = frame
    add_overview_routes(
        app,
        templates,
        aws,
        source.open_catalog,
        runner=runner,
        syncer=syncer,
        auditor=auditor,
        synced=frame.synced,
        csrf=csrf,
    )
    add_first_steps_route(app, settings.token)
    add_health_routes(app, templates, settings, overview, aws=aws, syncer=syncer, auditor=auditor)
    add_lock_routes(app, templates, settings, locks, connect=connect)

    def sign_in_changed() -> None:
        """Someone else, or nobody, is signed in now: ask AWS again, and let the previews sign in
        again."""
        source.forget()
        aws.renew()

    desk = desk or SignInDesk(connect)
    desk.on_signed_in(sign_in_changed)
    app.state.desk = desk
    add_sign_in_routes(
        app, templates, settings, desk, aws, lambda: last_overview.last, system=system
    )
    app.state.sign_out_desk = sign_out_desk = SignOutDesk(
        desk, runner, sign_in_changed, stop_delete=deleter.stop, find_cli=find_cli
    )
    downloads = restore.DownloadRunner()
    add_sign_out_routes(
        app, templates, settings, sign_out_desk, desk, runner, aws, downloads.busy, system=system
    )
    add_setup_routes(app, templates, settings, overview, mfa_on)
    archive.add_archive_routes(
        app,
        templates,
        settings,
        runner,
        system=system,
        pick_folder=pick_folder,
        pick_files=pick_files,
        last_drag=last_drag,
        open_catalog=source.open_catalog,
        show_folder=show_folder,
        up_to_date=up_to_date,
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
        runner=downloads,
        system=system,
        show_folder=show_folder,
    )
    share.add_share_routes(
        app, templates, settings, connect=connect, open_catalog=source.open_catalog
    )
    move.add_move_routes(
        app,
        templates,
        settings,
        last_moves,
        connect=connect,
        changed=syncer.after_change,
        open_catalog=source.open_catalog,
    )
    delete.add_delete_routes(
        app,
        templates,
        settings,
        connect=connect,
        admin=admin_client,
        open_catalog=source.open_catalog,
    )
    delete_places.add_delete_place_routes(
        app,
        templates,
        settings,
        deleter,
        connect=connect,
        admin=admin_client,
        open_catalog=source.open_catalog,
    )

    add_settings_routes(app, templates, settings, source.keeper, wifi.view)
    add_delete_limit_routes(app, templates, settings, connect=connect, mfa_on=mfa_on)
    add_wifi_routes(app, settings, wifi)
    add_about_routes(app, templates)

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
