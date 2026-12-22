# SPDX-License-Identifier: Apache-2.0
"""The restore pages (specs/restore-requests): the basket, its estimate, requests and status.

Filling the basket and showing it read the local catalog and ``restores.sqlite`` only. A request
and a status check reach S3 with the signed-in IceDepot user. Every form carries the CSRF token.
"""

from __future__ import annotations

import logging
import os
import string
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from icedepot.core import auth, browse, catalog, cost, download, restore, search, status
from icedepot.web import library
from icedepot.web.file import wants_part
from icedepot.web.security import CSRF_FIELD, csrf_ok, csrf_token
from icedepot.web.settings import ServerSettings

OpenCatalog = Callable[[], catalog.Catalog]
OpenStore = Callable[[], restore.Store]
OverviewProvider = Callable[[], status.Overview]
Start = Callable[[Callable[[], None]], None]

SHOWN = 200
_REFUSED = PlainTextResponse("This form expired. Reload the page and try again.\n", 403)


async def _fields(request: Request, token: str) -> dict[str, list[str]] | None:
    """Every posted value by name, or None when the CSRF token is missing or wrong."""
    body = (await request.body()).decode("utf-8", errors="replace")
    fields = parse_qs(body, keep_blank_values=True)
    if not csrf_ok(token, (fields.get(CSRF_FIELD) or [""])[0]):
        return None
    return fields


def _one(fields: dict[str, list[str]], name: str) -> str:
    return (fields.get(name) or [""])[0].strip()


def local_url(text: str, default: str = "/restore") -> str:
    """``text`` when it is a path on this site, else ``default``: never a link to elsewhere."""
    parts = urlsplit(text)
    if parts.scheme or parts.netloc or not text.startswith("/") or text.startswith("//"):
        return default
    if "\\" in text:
        return default
    return text


def with_notice(url: str, added: int) -> str:
    """The page to go back to, with the number of files just added."""
    parts = urlsplit(url)
    kept = [(k, v) for k, v in parse_qs(parts.query).items() if k != "added"]
    query = urlencode([(k, value) for k, values in kept for value in values] + [("added", added)])
    return f"{parts.path}?{query}"


def _days(text: str) -> int:
    try:
        return cost.check_days(int(text or cost.DEFAULT_DAYS))
    except ValueError:
        raise cost.RestoreEstimateError(
            f"Days must be a whole number from {cost.MIN_DAYS} to {cost.MAX_DAYS}."
        ) from None


def _ids(fields: dict[str, list[str]]) -> list[int]:
    found = []
    for text in fields.get("id", []):
        try:
            found.append(int(text))
        except ValueError:
            continue
    return found


def _scope_ids(cat: catalog.Catalog, bucket: str, fields: dict[str, list[str]]) -> list[int]:
    """The files a form asked for: ticked ids, or a whole folder or search."""
    scope = _one(fields, "scope")
    if scope == "folder":
        return restore.folder_ids(cat, bucket, _one(fields, "collection"), _one(fields, "path"))
    if scope == "search":
        values: dict[str, Any] = {name: _one(fields, name) for name in library.FIELDS}
        values["state"] = ""
        values["type"] = [kind for kind in fields.get("type", []) if kind in library.KIND_LABELS]
        return restore.search_ids(cat, bucket, library.make_query(values, 1, {}))
    return _ids(fields)


def start_thread(work: Callable[[], None]) -> None:
    """Run a download in the background; the page shows its progress."""
    threading.Thread(target=work, name="icedepot-download", daemon=True).start()


@dataclass
class DownloadJob:
    """The download a page started: its progress while it runs, then its result or error."""

    basket_id: str
    running: bool = True
    progress: download.Progress = field(default_factory=download.Progress)
    result: download.Result | None = None
    error: str | None = None


class DownloadRunner:
    """One download at a time, started from a basket page."""

    def __init__(self, start: Start | None = None) -> None:
        self._start = start
        self._guard = threading.Lock()
        self.job: DownloadJob | None = None

    def busy(self) -> bool:
        with self._guard:
            return self.job is not None and self.job.running

    def job_for(self, basket_id: str) -> DownloadJob | None:
        with self._guard:
            job = self.job
        return job if job is not None and job.basket_id == basket_id else None

    def run(self, basket_id: str, work: Callable[[DownloadJob], download.Result | str]) -> bool:
        """Start ``work`` unless a download runs already. ``work`` returns a problem as text."""
        with self._guard:
            if self.job is not None and self.job.running:
                return False
            job = DownloadJob(basket_id)
            self.job = job

        def guarded() -> None:
            try:
                outcome = work(job)
            except (restore.RestoreError, download.DownloadError) as problem:
                outcome = shown(problem, "The download could not run")
            except Exception:
                outcome = "The download stopped on an unexpected error. Try again."
            if isinstance(outcome, str):
                job.error = outcome
            else:
                job.result = outcome
            job.running = False

        (self._start or start_thread)(guarded)
        return True


log = logging.getLogger(__name__)

DETAILS = "The details are in the terminal window where IceDepot runs."


def shown(problem: Exception, failed: str) -> str:
    """IceDepot's own message for the user, or a fixed text when the error holds a
    system's text (restore file, catalog). That text goes to the log only."""
    own = (restore.RestoreError, download.DownloadError, cost.RestoreEstimateError)
    if isinstance(problem, own) and not isinstance(problem, restore.StoreError):
        return str(problem)
    log.warning("%s: %s", failed, problem)
    return f"{failed}. {DETAILS}"


ADD_REFUSED = "That folder or search cannot be added. Check it and try again.\n"
ADD_FAILED = f"The restore basket could not be changed. {DETAILS}\n"


OUTSIDE_ROOTS = (
    "Choose a folder in your home folder or on another drive. To download somewhere"
    " else, use `icedepot restore download --to FOLDER` in a terminal."
)


def download_roots() -> tuple[str, ...]:
    """Where the web page may write downloads: the home folder and other drives
    (external disks on macOS and Linux, drives other than the system drive on
    Windows). Each root ends with the path separator."""
    home = os.path.realpath(os.path.expanduser("~"))
    roots = [home.rstrip(os.sep) + os.sep]
    if sys.platform == "darwin":
        roots.append("/Volumes/")
    elif os.name == "nt":
        system = os.environ.get("SYSTEMDRIVE", "C:").upper()
        roots += [f"{letter}:\\" for letter in string.ascii_uppercase if f"{letter}:" != system]
    else:
        roots += ["/media/", "/mnt/", "/run/media/"]
    return tuple(roots)


def add_restore_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: ServerSettings,
    overview: OverviewProvider,
    open_catalog: OpenCatalog = catalog.open_read_only,
    open_store: OpenStore = restore.open_store,
    runner: DownloadRunner | None = None,
) -> None:
    csrf = csrf_token(settings.token)
    downloads = runner or DownloadRunner()

    def render(request: Request, name: str, context: dict[str, Any], code: int = 200) -> Any:
        base = {
            "version": version("icedepot"),
            "csrf": csrf,
            "csrf_field": CSRF_FIELD,
            "tiers": cost.TIERS,
            "min_days": cost.MIN_DAYS,
            "max_days": cost.MAX_DAYS,
        }
        return templates.TemplateResponse(request, name, {**base, **context}, code)

    def to(url: str) -> RedirectResponse:
        return RedirectResponse(url, status_code=303)

    def basket_page(request: Request, error: str | None = None, code: int = 200) -> Any:
        params = request.query_params
        try:
            days = _days(params.get("days", ""))
        except cost.RestoreEstimateError as problem:
            days, error, code = cost.DEFAULT_DAYS, str(problem), 400
        context: dict[str, Any] = {
            "basket": None,
            "bucket": None,
            "requested": [],
            "estimates": [],
            "days": days,
            "error": error,
            "added": params.get("added"),
            "shown": SHOWN,
            "free_left": None,
            "free_total": cost.free_download_bytes(),
        }
        try:
            with open_catalog() as cat:
                bucket = cat.last_bucket()
            context["bucket"] = bucket
            if bucket is not None:
                with open_store() as store:
                    basket = store.open_basket(bucket)
                    context["basket"] = basket
                    context["requested"] = store.requested(bucket)
                    left = restore.free_left(store, datetime.now(UTC))
                context["free_left"] = left
                region = catalog.bucket_region(bucket)
                context["estimates"] = [
                    found
                    for tier in cost.TIERS
                    if (found := restore.estimate(basket, region, tier, days, left)) is not None
                ]
        except (catalog.CatalogError, restore.RestoreError) as problem:
            context["error"] = shown(problem, "The restore basket could not be read")
            code = 503
        return render(request, "restore.html", context, code)

    @app.get("/restore", response_class=HTMLResponse)
    def restore_page(request: Request) -> Any:
        return basket_page(request)

    @app.post("/restore/add")
    async def add(request: Request) -> Response:
        fields = await _fields(request, settings.token)
        if fields is None:
            return _REFUSED
        back = local_url(_one(fields, "back"))

        def work() -> int | None:
            with open_catalog() as cat, open_store() as store:
                bucket = cat.last_bucket()
                if bucket is None:
                    return None
                return store.add(cat, bucket, _scope_ids(cat, bucket, fields)).added

        # Fixed words only: an error's text can hold a path or a database detail.
        try:
            added = await run_in_threadpool(work)
        except (browse.BrowseError, search.SearchError) as problem:
            log.info("Not added to the restore basket: %s", problem)
            return PlainTextResponse(ADD_REFUSED, 400)
        except (restore.RestoreError, catalog.CatalogError) as problem:
            log.warning("The restore basket could not be changed: %s", problem)
            return PlainTextResponse(ADD_FAILED, 503)
        if added is None:
            return PlainTextResponse("Nothing is archived yet.\n", 400)
        if wants_part(request):
            return render(request, "_in_basket.html", {})
        return to(with_notice(back, added))

    @app.post("/restore/remove")
    async def remove(request: Request) -> Response:
        fields = await _fields(request, settings.token)
        if fields is None:
            return _REFUSED

        def work() -> None:
            with open_catalog() as cat, open_store() as store:
                bucket = cat.last_bucket()
                if bucket is not None:
                    store.remove(bucket, fields.get("key", []))

        try:
            await run_in_threadpool(work)
        except (restore.RestoreError, catalog.CatalogError) as problem:
            log.warning("The restore basket could not be changed: %s", problem)
            return PlainTextResponse(ADD_FAILED, 503)
        return to("/restore")

    @app.post("/restore/clear")
    async def clear(request: Request) -> Response:
        if await _fields(request, settings.token) is None:
            return _REFUSED

        def work() -> None:
            with open_catalog() as cat, open_store() as store:
                bucket = cat.last_bucket()
                if bucket is not None:
                    store.clear(bucket)

        try:
            await run_in_threadpool(work)
        except (restore.RestoreError, catalog.CatalogError) as problem:
            log.warning("The restore basket could not be changed: %s", problem)
            return PlainTextResponse(ADD_FAILED, 503)
        return to("/restore")

    def signed_in() -> tuple[auth.Connection | None, str | None]:
        connection = overview().connection
        if connection.state is not auth.SignIn.READY or connection.bucket is None:
            return None, "Sign in first: see the home page."
        return connection, None

    @app.post("/restore/request")
    async def request_basket(request: Request) -> Response:
        fields = await _fields(request, settings.token)
        if fields is None:
            return _REFUSED
        if _one(fields, "confirm") != "yes":
            return basket_page(request, "Tick the box to confirm the cost first.", 400)

        def work() -> restore.Requested | str:
            connection, problem = signed_in()
            if connection is None:
                return problem or "Not signed in."
            tier = cost.check_tier(_one(fields, "tier") or cost.BULK)
            days = _days(_one(fields, "days"))
            with open_store() as store:
                return restore.request(
                    store,
                    connection.client("s3"),
                    str(connection.bucket),
                    tier=tier,
                    days=days,
                    free_only=_one(fields, "free_only") == "yes",
                )

        try:
            result = await run_in_threadpool(work)
        except (restore.RestoreError, cost.RestoreEstimateError) as problem:
            message = shown(problem, "The restore could not be requested")
            code = 503 if isinstance(problem, restore.StoreError) else 400
            return basket_page(request, message, code)
        if isinstance(result, str):
            return basket_page(request, result, 409)
        if result.moved:
            return to("/restore/" + result.basket.id + "?" + urlencode({"moved": result.moved}))
        return to("/restore/" + result.basket.id)

    @app.get("/restore/{basket_id}", response_class=HTMLResponse)
    def basket_status(request: Request, basket_id: str) -> Any:
        if not restore.valid_basket_id(basket_id):
            return render(request, "restore_basket.html", {"error": "No such basket."}, 404)
        try:
            with open_store() as store:
                basket = store.basket(basket_id)
                records = store.downloads(basket_id)
                left = restore.free_left(store, datetime.now(UTC))
        except restore.RestoreError as problem:
            error = shown(problem, "The restore basket could not be read")
            return render(request, "restore_basket.html", {"error": error}, 503)
        if basket is None or basket.requested_at is None:
            return render(request, "restore_basket.html", {"error": "No such basket."}, 404)
        return render(
            request,
            "restore_basket.html",
            {
                "basket": basket,
                "counts": basket.counts(),
                "shown": SHOWN,
                "error": request.query_params.get("problem"),
                "moved": request.query_params.get("moved"),
                "downloads": records,
                "job": downloads.job_for(basket_id),
                "folder": str(download.default_folder(basket_id)),
                "free_left": left,
            },
        )

    @app.post("/restore/{basket_id}/check")
    async def check(request: Request, basket_id: str) -> Response:
        if await _fields(request, settings.token) is None:
            return _REFUSED
        if not restore.valid_basket_id(basket_id):
            return PlainTextResponse("No such basket.\n", 404)

        def work() -> str | None:
            connection, problem = signed_in()
            if connection is None:
                return problem
            with open_store() as store:
                found = store.basket(basket_id)
                if found is None or found.bucket != connection.bucket:
                    return "This basket is not in the bucket you are signed in to."
                restore.check(store, connection.client("s3"), basket_id)
            return None

        try:
            problem = await run_in_threadpool(work)
        except restore.RestoreError as error:
            problem = shown(error, "The restore status could not be checked")
        suffix = f"?{urlencode({'problem': problem})}" if problem else ""
        return to("/restore/" + basket_id + suffix)

    @app.post("/restore/{basket_id}/download")
    async def start_download(request: Request, basket_id: str) -> Response:
        fields = await _fields(request, settings.token)
        if fields is None:
            return _REFUSED
        if not restore.valid_basket_id(basket_id):
            return PlainTextResponse("No such basket.\n", 404)
        folder = _one(fields, "folder")
        if not folder:
            return to("/restore/" + basket_id + "?" + urlencode({"problem": "Give a folder."}))
        if not os.path.isabs(os.path.expanduser(folder)):
            problem = "Give the full path of the folder, such as /Users/me/Downloads/restore."
            return to("/restore/" + basket_id + "?" + urlencode({"problem": problem}))
        # The page writes only inside the home folder or on another drive: a
        # folder anywhere else needs the terminal (restore download --to).
        checked = os.path.realpath(os.path.expanduser(folder)) + os.sep
        if not checked.startswith(download_roots()):
            return to("/restore/" + basket_id + "?" + urlencode({"problem": OUTSIDE_ROOTS}))
        target = Path(checked)
        free_only = _one(fields, "free_only") == "yes"

        def work(job: DownloadJob) -> download.Result | str:
            connection, problem = signed_in()
            if connection is None:
                return problem or "Not signed in."
            with open_store() as store:
                found = store.basket(basket_id)
                if found is None or found.bucket != connection.bucket:
                    return "This basket is not in the bucket you are signed in to."
                s3 = connection.client("s3")
                restore.check(store, s3, basket_id)

                def told(progress: download.Progress) -> None:
                    job.progress = progress

                return download.download(
                    store, s3, basket_id, target, free_only=free_only, progress=told
                )

        if not downloads.run(basket_id, work):
            problem = "A download is already running. Wait for it to finish."
            return to("/restore/" + basket_id + "?" + urlencode({"problem": problem}))
        return to("/restore/" + basket_id)
