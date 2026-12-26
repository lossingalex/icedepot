# SPDX-License-Identifier: Apache-2.0
"""The restore pages (specs/restore-requests): the basket, its estimate, requests and status.

Filling the basket and showing it read the local catalog and ``restores.sqlite`` only. A request
and a status check reach S3 with the signed-in IceDepot user. Every form carries the CSRF token.
"""

from __future__ import annotations

import hashlib
import logging
import os
import string
import sys
import threading
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from icedepot.core import (
    auth,
    browse,
    catalog,
    cost,
    download,
    moves,
    restore,
    reveal,
    search,
    status,
)
from icedepot.web import getting_started, library
from icedepot.web import shown as shown_file
from icedepot.web.archive import SHOW_LABELS
from icedepot.web.file import wants_part
from icedepot.web.review_list import percent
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


# What the address says of the files of the last "Add to restore basket" (``_added.html``).
COUNTS = ("added", "left_out", "underway")


def with_notice(url: str, done: restore.Added) -> str:
    """The page to go back to, with the number of files just added, and of the others."""
    parts = urlsplit(url)
    kept = [(k, v) for k, v in parse_qs(parts.query).items() if k not in COUNTS]
    pairs = [(k, value) for k, values in kept for value in values] + [("added", str(done.added))]
    others = (("left_out", done.left_out), ("underway", done.underway))
    pairs += [(name, str(count)) for name, count in others if count]
    return f"{parts.path}?{urlencode(pairs)}"


def _days(text: str) -> int:
    try:
        return cost.check_days(int(text or cost.DEFAULT_DAYS))
    except ValueError:
        raise cost.RestoreEstimateError(
            f"Days must be a whole number from {cost.MIN_DAYS} to {cost.MAX_DAYS}."
        ) from None


def _ticked_ids(
    cat: catalog.Catalog, bucket: str, fields: dict[str, list[str]]
) -> tuple[list[int], list[int]]:
    """The ticked files that are still recorded as the page showed them (``web.shown``), and the
    files in the ticked folders."""
    ids: list[int] = []
    for text in fields.get("folder", []):
        collection, path = moves.parse(text)
        ids += restore.folder_ids(cat, bucket, collection, path)
    found = (shown_file.find(cat, text, bucket) for text in fields.get(shown_file.FILE_FIELD, []))
    return [file.id for file in found if file is not None], ids


def _scope_ids(
    cat: catalog.Catalog, bucket: str, fields: dict[str, list[str]]
) -> tuple[list[int], list[int]]:
    """The files a form asked for: those ticked one by one, and those of whole folders or of a
    search."""
    scope = _one(fields, "scope")
    if scope == "folder":
        # As they are: the name of a folder can start or end with a space.
        collection, path = (fields.get(name, [""])[0] for name in ("collection", "path"))
        return [], restore.folder_ids(cat, bucket, collection, path)
    if scope == "search":
        values: dict[str, Any] = {name: _one(fields, name) for name in library.FIELDS}
        values["state"] = ""
        values["type"] = [kind for kind in fields.get("type", []) if kind in library.KIND_LABELS]
        return [], restore.search_ids(cat, bucket, library.make_query(values, 1, {}))
    return _ticked_ids(cat, bucket, fields)


def fingerprint(basket: restore.Basket) -> str:
    """Tells whether a basket still is the one whose price the page showed."""
    keys = "\n".join(sorted(item.key for item in basket.items))
    return hashlib.sha256(keys.encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Speed:
    """One way to restore the open basket, with its price when IceDepot has the rates."""

    tier: str
    label: str
    ready_by: datetime
    estimate: cost.RestoreEstimate | None


SPEED_LABELS = {cost.BULK: "Cheapest", cost.STANDARD_TIER: "Faster"}


@dataclass(frozen=True)
class FreeMeter:
    """This month's free downloads: used so far and by this basket, in percent of them."""

    used: float
    basket: float

    @property
    def over(self) -> bool:
        return self.used + self.basket > 100


def free_meter(total: int, left: int, size: int) -> FreeMeter:
    if total <= 0:
        return FreeMeter(100, 0)
    return FreeMeter(round(100 * (total - left) / total, 2), round(100 * size / total, 2))


@dataclass(frozen=True)
class Requested:
    """A requested basket for the list of the Restore page."""

    basket: restore.Basket
    name: str
    standing: restore.Standing


def common_folder(records: dict[str, restore.Download]) -> Path | None:
    """The folder that holds every downloaded file of a basket, or None."""
    folders = [os.path.dirname(r.path) for r in records.values() if r.state == restore.VERIFIED]
    if not folders:
        return None
    try:
        return Path(os.path.commonpath(folders))
    except ValueError:  # on two drives
        return None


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
        if job is None or job.basket_id != basket_id:
            return None
        # A copy, so a page shows one moment. `running` first: it is set last, so a job that
        # looks ended has its result, and its records are written.
        running = job.running
        return replace(job, running=running)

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


BASKET_CHANGED = (
    "Nothing was requested: the basket changed after this page was shown. "
    "Check the files and the price below, then request again."
)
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
    system: str = sys.platform,
    show_folder: reveal.Run = reveal.show,
) -> None:
    csrf = csrf_token(settings.token)
    downloads = runner or DownloadRunner()

    def render(request: Request, name: str, context: dict[str, Any], code: int = 200) -> Any:
        base = {
            "version": version("icedepot"),
            "csrf": csrf,
            "csrf_field": CSRF_FIELD,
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
        now = datetime.now(UTC)
        context: dict[str, Any] = {
            "basket": None,
            "gone": 0,
            "bucket": None,
            "requested": [],
            "speeds": [],
            "days": days,
            "error": error,
            "added": params.get("added"),
            "left_out": params.get("left_out"),
            "underway": params.get("underway"),
            "shown": SHOWN,
            "free_left": None,
            "free_total": cost.free_download_bytes(),
            "default_days": cost.DEFAULT_DAYS,
        }
        try:
            with open_catalog() as cat:
                bucket = cat.last_bucket()
                context["bucket"] = bucket
                if bucket is not None:
                    with open_store() as store:
                        context["gone"] = store.tidy(cat, bucket)
                        basket = store.open_basket(bucket)
                        context["requested"] = [
                            Requested(
                                one,
                                restore.basket_name(one),
                                restore.standing(one, store.downloads(one.id), now),
                            )
                            for one in store.requested(bucket)
                        ]
                        left = restore.free_left(store, now)
                    context["basket"] = basket
                    context["seen"] = fingerprint(basket)
                    context["files"] = browse.by_key(
                        cat, bucket, [item.key for item in basket.items[:SHOWN]]
                    )
                    context["free_left"] = left
                    context["meter"] = free_meter(context["free_total"], left, basket.bytes)
                    region = catalog.bucket_region(bucket)
                    context["speeds"] = [
                        Speed(
                            tier,
                            SPEED_LABELS[tier],
                            now + timedelta(hours=cost.TIER_HOURS[tier]),
                            restore.estimate(basket, region, tier, days, left),
                        )
                        for tier in cost.TIERS
                    ]
        except (catalog.CatalogError, restore.RestoreError) as problem:
            context["error"] = shown(problem, "The restore basket could not be read")
            code = 503
        return render(request, "restore.html", context, code)

    @app.get("/restore", response_class=HTMLResponse)
    def restore_page(request: Request) -> Any:
        answer: Response = basket_page(request)
        getting_started.looked_at(request, answer, getting_started.RESTORE, open_catalog)
        return answer

    @app.post("/restore/add")
    async def add(request: Request) -> Response:
        fields = await _fields(request, settings.token)
        if fields is None:
            return _REFUSED
        back = local_url(_one(fields, "back"))

        def work() -> restore.Added | None:
            with open_catalog() as cat, open_store() as store:
                bucket = cat.last_bucket()
                if bucket is None:
                    return None
                files, whole = _scope_ids(cat, bucket, fields)
                return store.add(cat, bucket, files, whole=whole)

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

        def work() -> restore.Requested | str:
            connection, problem = signed_in()
            if connection is None:
                return problem or "Not signed in."
            tier = cost.check_tier(_one(fields, "tier") or cost.BULK)
            days = _days(_one(fields, "days"))
            with open_store() as store:
                with suppress(catalog.CatalogError), open_catalog() as cat:
                    store.tidy(cat, str(connection.bucket))
                # The button named a price: it holds for the files that price was for.
                if fingerprint(store.open_basket(str(connection.bucket))) != _one(fields, "seen"):
                    return BASKET_CHANGED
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
        now = datetime.now(UTC)
        # Before the records: a download that ends in between is then still shown as running,
        # and the page follows it to its end, instead of showing old records for good.
        job = downloads.job_for(basket_id)
        try:
            with open_store() as store:
                basket = store.basket(basket_id)
                records = store.downloads(basket_id)
                left = restore.free_left(store, now)
        except restore.RestoreError as problem:
            error = shown(problem, "The restore basket could not be read")
            return render(request, "restore_basket.html", {"error": error}, 503)
        if basket is None or basket.requested_at is None:
            return render(request, "restore_basket.html", {"error": "No such basket."}, 404)
        items = basket.items[:SHOWN]
        files: dict[str, browse.Item] = {}
        where = restore.standing(basket, records, now)
        there: int | None = None  # how many of the files to ask for again are still archived
        try:
            with open_catalog() as cat:
                files = browse.by_key(cat, basket.bucket, [item.key for item in items])
                there = len(restore.still_archived(cat, basket.bucket, where.again))
        except catalog.CatalogError as problem:
            log.warning("Restore page: no pictures, the catalog cannot be read: %s", problem)
        return render(
            request,
            "restore_basket.html",
            {
                "id": basket_id,
                "basket": basket,
                "name": restore.basket_name(basket),
                "standing": where,
                "there": there,
                "steps": {i.key: restore.item_step(i, records.get(i.key), now) for i in items},
                "items": items,
                "shown": SHOWN,
                "files": files,
                "error": request.query_params.get("problem"),
                "moved": request.query_params.get("moved"),
                "show_failed": request.query_params.get("shown") == "no",
                "downloads": records,
                "folder": str(download.default_folder(basket_id)),
                "free_left": left,
                "show_label": SHOW_LABELS.get(system) if common_folder(records) else None,
                **progress_context(job),
            },
        )

    def progress_context(job: DownloadJob | None) -> dict[str, Any]:
        if job is None:
            return {"job": None, "percent": 0}
        return {"job": job, "percent": percent(job.progress.bytes_done, job.progress.bytes_total)}

    @app.get("/restore/{basket_id}/live", response_class=HTMLResponse)
    def live_part(request: Request, basket_id: str) -> Any:
        """The part of the page that moves during a download; the whole page once it ends."""
        job = downloads.job_for(basket_id)
        if job is None or not job.running:
            return Response(headers={"HX-Refresh": "true"})
        context = {"id": basket_id, **progress_context(job)}
        return render(request, "_restore_live.html", context)

    @app.post("/restore/{basket_id}/again")
    async def again(request: Request, basket_id: str) -> Response:
        """Put the files whose copy ended, or whose restore failed, back in the open basket.
        Nothing is requested: the Restore page shows the price first."""
        if await _fields(request, settings.token) is None:
            return _REFUSED
        if not restore.valid_basket_id(basket_id):
            return PlainTextResponse("No such basket.\n", 404)

        def work() -> restore.Added:
            with open_catalog() as cat, open_store() as store:
                found = store.basket(basket_id)
                if found is None or found.requested_at is None:
                    return restore.Added()
                where = restore.standing(found, store.downloads(basket_id), datetime.now(UTC))
                return store.add_keys(cat, found.bucket, where.again)

        try:
            added = await run_in_threadpool(work)
        except (restore.RestoreError, catalog.CatalogError) as problem:
            log.warning("The restore basket could not be changed: %s", problem)
            return PlainTextResponse(ADD_FAILED, 503)
        return to(with_notice("/restore", added))

    @app.post("/restore/{basket_id}/show-folder")
    async def show_the_folder(request: Request, basket_id: str) -> Response:
        """Show the downloaded files in the system's file manager. The folder comes from the
        download records, never from the browser."""
        if await _fields(request, settings.token) is None:
            return _REFUSED
        if not restore.valid_basket_id(basket_id) or not reveal.available(system):
            return PlainTextResponse("There is no folder to show.\n", 404)

        def work() -> bool:
            with open_store() as store:
                folder = common_folder(store.downloads(basket_id))
            return folder is not None and show_folder(folder, system)

        try:
            worked = await run_in_threadpool(work)
        except restore.RestoreError as problem:
            log.warning("The restore records cannot be read: %s", problem)
            worked = False
        return to(f"/restore/{basket_id}" + ("" if worked else "?shown=no"))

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
