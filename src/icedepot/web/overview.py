# SPDX-License-Identifier: Apache-2.0
"""The overview (specs/home-page): ``/``. What the archive holds and costs, what to do next, the
last runs and one line each on the bucket, the catalog and the audit.

Numbers, runs and restores come from the local records, so the page has them without AWS.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates

from icedepot.core import (
    archive,
    archive_job,
    auth,
    browse,
    catalog,
    health,
    report,
    restore,
    totals,
)
from icedepot.web import getting_started, human, look
from icedepot.web.archive import on_this_computer
from icedepot.web.audit import Auditor, AuditView
from icedepot.web.catalog_sync import CatalogSyncer, SyncView
from icedepot.web.review_list import files_text, left_out_text
from icedepot.web.runner import ArchiveRunner, Review
from icedepot.web.security import CSRF_FIELD

log = logging.getLogger(__name__)

OpenCatalog = Callable[[], catalog.Catalog]
MAX_RUNS = 5
MAX_YEARS = 12
BAR_HEIGHT = 100
NOTHING = totals.Totals()


@dataclass(frozen=True)
class Todo:
    """One thing that waits for the person. ``kind`` is the look of its chip."""

    kind: str
    label: str
    text: str
    href: str


@dataclass(frozen=True)
class Run:
    """An archive run or a restore request, for the list of last runs."""

    icon: str
    title: str
    detail: str
    when: str
    href: str


@dataclass(frozen=True)
class YearBar:
    label: str
    files: int
    height: int  # in percent of the highest bar, never zero
    href: str


@dataclass(frozen=True)
class Line:
    """One line on the archive's health. ``kind`` is ok, warning, problem or unknown."""

    kind: str
    text: str


def year_bars(years: tuple[totals.Year, ...]) -> list[YearBar]:
    """The files per year as bars; the oldest years are one bar when there are many."""
    if not years:
        return []
    shown = list(years)
    bars: list[tuple[str, int, dict[str, str]]] = []
    if len(shown) > MAX_YEARS:
        split = len(shown) - MAX_YEARS + 1
        early, shown = shown[:split], shown[split:]
        until = early[-1].year
        count = sum(year.files for year in early)
        bars.append((f"to {until}", count, {"to": f"{until:04d}-12-31"}))
    for year in shown:
        first, last = f"{year.year:04d}-01-01", f"{year.year:04d}-12-31"
        bars.append((str(year.year), year.files, {"from": first, "to": last}))
    top = max(count for _, count, _ in bars)
    return [
        YearBar(
            label, count, max(2, round(count * BAR_HEIGHT / top)), f"/library?{urlencode(dates)}"
        )
        for label, count, dates in bars
    ]


@dataclass(frozen=True)
class Restores:
    """What the local restore records say about a bucket."""

    todo: tuple[Todo, ...] = ()
    runs: tuple[Run, ...] = ()


def restores(store: restore.Store, bucket: str, now: datetime) -> Restores:
    ready, restoring = 0, 0
    ends: list[str] = []
    ready_in: list[str] = []
    restoring_in: list[str] = []
    runs: list[Run] = []
    for basket in store.requested(bucket):
        page = f"/restore/{basket.id}"
        found = restore.standing(basket, store.downloads(basket.id), now)
        ready += found.ready
        restoring += found.restoring
        if found.ready:
            ready_in.append(page)
            ends += [found.ends] if found.ends else []
        if found.restoring:
            restoring_in.append(page)
        if len(runs) < MAX_RUNS:
            name = restore.basket_name(basket)
            runs.append(Run("download", name, "Restore", basket.requested_at or "", page))
    todo: list[Todo] = []
    if ready:
        until = f", until {human.day(min(ends))}" if ends else ""
        text = f"{files_text(ready)} to download{until}"
        todo.append(Todo("ready", "Ready", text, _only(ready_in)))
    if restoring:
        text = f"{files_text(restoring)} on the way back"
        todo.append(Todo("restoring", "Restoring", text, _only(restoring_in)))
    open_id = store.open_id(bucket)
    basket_now = store.basket(open_id) if open_id else None
    basket_files = basket_now.files if basket_now else 0
    if basket_files:
        text = f"{files_text(basket_files)} not requested yet"
        todo.append(Todo("archived", "In the basket", text, "/restore"))
    return Restores(tuple(todo), tuple(runs))


def _only(pages: list[str]) -> str:
    """The page of the one request, or the list when there are several."""
    return pages[0] if len(pages) == 1 else "/restore"


def read_restores(bucket: str, now: datetime) -> Restores:
    if not restore.store_path().exists():
        return Restores()
    try:
        with restore.open_store() as store:
            return restores(store, bucket, now)
    except restore.RestoreError as error:
        log.warning("Overview: the restore records cannot be read: %s", error)
        return Restores()


def reviewed(reviews: list[Review]) -> list[Todo]:
    """The folders that wait for the person's answer before they are uploaded."""
    states = [(one, one.job.view()) for one in reviews if not one.agreed]
    waiting = [
        one
        for one, state in states
        if state.phase is archive_job.Phase.PLANNED and not state.nothing_read
    ]
    if not waiting:
        return []
    if len(waiting) == 1:
        name = waiting[0].request.folder.name or str(waiting[0].request.folder)
        return [Todo("archived", "Reviewed", f"{name} waits for your answer", "/archive")]
    return [
        Todo("archived", "Reviewed", f"{len(waiting)} folders wait for your answer", "/archive")
    ]


def held_up(reviews: list[Review], paused_by: str) -> list[Todo]:
    """Uploads that wait for the person, and folders that could not be archived."""
    if paused_by:
        return [Todo("failed", "Uploads wait", paused_by, "/archive")]
    found = []
    for one in reviews:
        state = one.job.view()
        name = one.request.folder.name or str(one.request.folder)
        planned = state.phase is archive_job.Phase.PLANNED
        if one.agreed:
            continue
        if planned and state.nothing_read:
            text = f"{name} could not be read"
        elif state.phase is archive_job.Phase.FAILED:
            text = f"{name} {'was not uploaded' if state.can_upload else 'could not be read'}"
        elif state.phase is archive_job.Phase.DONE and state.not_archived:
            text = f"{left_out_text(state, state.not_archived)} of {name} not archived"
        elif state.phase is archive_job.Phase.STOPPED and state.result is not None:
            text = f"The upload of {name} was stopped. Go on"
            found.append(Todo("restoring", "Not finished", text, f"/archive/run?id={one.id}"))
            continue
        else:
            continue
        found.append(Todo("failed", "Try again", text, f"/archive/run?id={one.id}"))
    return found


def clean_up(review: Review) -> list[Todo]:
    """A folder whose upload finished since the server started, still here. Its page says which
    files are safe to delete: it looks again, and what was safe then may not be now."""
    state = review.job.view()
    found: report.Report | None = state.report
    done = state.phase is archive_job.Phase.DONE and not state.not_archived
    if not done or found is None or not found.safe or not on_this_computer(str(state.folder)):
        return []
    name = state.folder.name or state.folder
    text = f"{name}: finished {human.when(found.checked)}. See what is safe to delete now"
    return [Todo("archived", "Clean up", text, f"/archive/run?id={review.id}")]


def unfinished(batches: list[catalog.Batch]) -> list[Todo]:
    """Uploads that ended without their last step, for folders still on this computer.

    A run of a few chosen files records only their folder, so the link does not offer that
    folder: it could hold much more than the person chose.
    """
    sources = {batch.source: batch.collection for batch in batches}
    return [
        Todo(
            "restoring",
            "Not finished",
            f"The upload of {collection} ended early. To go on, archive the same folder or "
            f"files again, from {source}",
            "/archive",
        )
        for source, collection in sources.items()
        if on_this_computer(source)
    ]


def run_text(batch: catalog.Batch) -> str:
    """What an archive run did: the files archived, those that were not, and whether it was
    stopped."""
    failed, stopped = archive.not_done(batch.report)
    if batch.files:
        text = f"{files_text(batch.files)}, {archive_job.format_size(batch.bytes)}"
    else:
        text = "Nothing archived" if failed or stopped else "Nothing new"
    if failed:
        text += f", {files_text(failed)} not archived"
    return f"{text}, stopped before the end" if stopped else text


def batch_runs(batches: list[catalog.Batch]) -> list[Run]:
    return [
        Run(
            "upload",
            batch.collection,
            run_text(batch),
            batch.started_at,
            "/library?" + urlencode({"collection": batch.collection}),
        )
        for batch in batches
    ]


def bucket_line(seen: look.Seen) -> Line:
    current = seen.overview
    if seen.error and seen.step < look.CHECKED:
        return Line("problem", "The bucket could not be checked")
    if current is None or (seen.signed_in and seen.step < look.CHECKED):
        return Line("waiting", LATE if seen.late else "Checking the bucket…")
    if current.connection.state is not auth.SignIn.READY:
        return Line("unknown", "The bucket is checked when you are signed in")
    total = len(current.results)
    good = sum(1 for result in current.results if result.status is health.Status.OK)
    if any(result.status is health.Status.PROBLEM for result in current.results):
        return Line("problem", f"{good} of {total} bucket checks pass")
    return Line("ok" if good == total else "warning", f"{good} of {total} bucket checks pass")


LATE = "AWS takes longer than usual. Still asking…"


def catalog_line(sync: SyncView, synced: str) -> Line:
    if sync.problem:
        return Line("problem", sync.line)
    if sync.running or sync.line:
        return Line("ok", sync.line)
    return Line("unknown", f"Catalog synced {synced}" if synced else "Catalog not synced yet")


def audit_line(audit: AuditView) -> Line:
    if audit.running:
        return Line("ok", "Auditing the archive…")
    if audit.error:
        return Line("problem", "The last audit could not run")
    if audit.result is None:
        return Line("unknown", "No audit since IceDepot started")
    if audit.result.clean:
        return Line("ok", f"Audit clean, {human.ago(audit.at)}")
    return Line("problem", f"The audit found problems, {human.ago(audit.at)}")


@dataclass(frozen=True)
class Archive:
    """What the local catalog says about the archive."""

    bucket: str | None = None
    totals: totals.Totals = NOTHING
    recent: tuple[browse.Item, ...] = ()
    batches: tuple[catalog.Batch, ...] = ()
    unfinished: tuple[catalog.Batch, ...] = ()
    error: str = ""


def read_archive(open_catalog: OpenCatalog, bucket: str | None) -> Archive:
    try:
        with open_catalog() as cat:
            bucket = bucket or cat.last_bucket()
            if bucket is None:
                return Archive()
            return Archive(
                bucket,
                totals.archive_totals(cat, bucket),
                tuple(totals.recently_archived(cat, bucket)),
                tuple(cat.recent_batches(bucket, MAX_RUNS)),
                tuple(cat.ended_early(bucket)),
            )
    except catalog.CatalogError as error:
        log.warning("Overview: the catalog cannot be read: %s", error)
        return Archive(bucket, error="The local catalog cannot be read right now.")


def add_overview_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    aws: look.Look,
    open_catalog: OpenCatalog,
    *,
    runner: ArchiveRunner,
    syncer: CatalogSyncer,
    auditor: Auditor,
    synced: Callable[[], str],
    csrf: str = "",
) -> None:
    def forms(request: Request, connection: auth.Connection | None, found: Archive) -> Any:
        """The first steps of a new user, with what their form needs."""
        if connection is None:  # AWS did not answer yet: a bucket was found here before
            connected = found.bucket is not None
        else:
            connected = connection.state is auth.SignIn.READY
        first = getting_started.first_steps(request, connected=connected, files=found.totals.files)
        return {"first": first, "csrf": csrf, "csrf_field": CSRF_FIELD}

    def health_lines(seen: look.Seen, sync: SyncView) -> list[Line]:
        return [bucket_line(seen), catalog_line(sync, synced()), audit_line(auditor.view())]

    @app.get("/overview/aws", response_class=HTMLResponse)
    def fill_in(request: Request, mark: str = "", bucket: str = "") -> Response:
        """The parts of the overview that wait for AWS, for a page that shows ``mark``."""
        return look.look_answer(
            request,
            templates,
            aws,
            syncer,
            "_home_aws.html",
            mark,
            lambda seen, sync: {
                "lines": health_lines(seen, sync),
                "shown_bucket": bucket,
                **forms(request, seen.connection, Archive()),
            },
            bucket=bucket,
        )

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request, wait: str = "") -> HTMLResponse:
        seen = aws.result() if wait else aws.open()
        connection = seen.connection
        if connection is not None:
            syncer.start_when_old(connection)
        sync = syncer.view()
        found = read_archive(open_catalog, connection.bucket if connection else None)
        back = read_restores(found.bucket, datetime.now(UTC)) if found.bucket else Restores()
        folders = runner.reviews()
        todo = list(back.todo) + held_up(folders, runner.paused_by) + reviewed(folders)
        for one in folders:
            todo += clean_up(one)
        if not runner.writing:
            todo += unfinished(list(found.unfinished))
        runs = sorted(
            [*batch_runs(list(found.batches)), *back.runs], key=lambda run: run.when, reverse=True
        )
        return templates.TemplateResponse(
            request,
            "home.html",
            {
                "seen": seen,
                "connection": connection,
                "shown_bucket": found.bucket or "",
                "archive": found,
                "totals": found.totals,
                "years": year_bars(found.totals.years),
                "todo": todo,
                "runs": runs[:MAX_RUNS],
                "lines": health_lines(seen, sync),
                "sync": sync,
                **forms(request, connection, found),
                "states": {},
                "captions": False,
            },
        )
