# SPDX-License-Identifier: Apache-2.0
"""The delete page: delete one archived file from the archive (specs/archive-delete).

``GET /delete?id=<object id>`` reads the catalog only and shows what will be deleted and the
early-deletion charge, with a form. ``POST /delete`` deletes only when the form carries the
CSRF token and the word ``delete`` typed in its box, and only exactly the files the page
showed (``web.shown``, ``archive_delete.fingerprint``). The page gets fixed texts only: an
error's own text (keys, AWS details) goes to the server's log, never into a response.
``POST /delete/path`` only takes one other path of the file out of the records
(specs/remove-path): the file stays, so it asks for no typed word and no admin role.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from importlib.metadata import version
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from icedepot.core import (
    archive_delete,
    auth,
    browse,
    catalog,
    cost,
    delete_limit,
    file_icons,
    marker,
    remove_path,
    sync,
)
from icedepot.web import human, shown
from icedepot.web.archive import REFUSED, form_fields
from icedepot.web.file import wants_part
from icedepot.web.security import CSRF_FIELD, csrf_token
from icedepot.web.settings import ServerSettings

log = logging.getLogger(__name__)

Connect = Callable[[], auth.Connection]
OpenCatalog = Callable[[], catalog.Catalog]
AdminClient = Callable[[auth.Connection], Any]

NO_FILE = "This file is not in the catalog as a file of your archive bucket."
NOT_SIGNED_IN = "Not signed in to AWS. Sign in, then try again."
OTHER_BUCKET = "This file is not in the bucket you are signed in to."
CHANGED = (
    "The archive changed since this page was shown. Nothing was deleted. Check the file again."
)
NOT_CONFIRMED = f"Nothing was deleted: type {archive_delete.CONFIRM_WORD} in the box to confirm."
NO_ADMIN = (
    "Nothing was deleted: the IceDepotAdmin role cannot be used now. "
    "The details are in the terminal window where IceDepot runs."
)
BUSY = (
    "Nothing was deleted: an archive run holds the bucket's lock (on this computer or "
    "another one). Try again when it is done."
)
NOT_SYNCED = (
    "Nothing was deleted: the catalog could not be synced with the bucket, so IceDepot does not "
    "know what your other computers changed. "
    "The details are in the terminal window where IceDepot runs."
)
NEWER = (
    "Nothing was deleted: another computer uses a newer IceDepot, and wrote changes that this "
    "one cannot read. Update IceDepot on this computer, then try again."
)
PATH_BUSY = BUSY.replace("deleted", "changed")
NOT_DONE = (
    "Nothing was deleted: the deletion record could not be written. "
    "The details are in the terminal window where IceDepot runs."
)
STOPPED = (
    "The delete stopped before the end: this file may be partly deleted. The catalog now "
    "records it as missing, so it is not listed as safe to delete. "
    "The details are in the terminal window where IceDepot runs."
)
REFUSED_KEPT = (
    "Nothing was deleted: the bucket refused to delete this file, and it is still archived. "
    "The details are in the terminal window where IceDepot runs."
)
RECORDS_KEPT = (
    "This file was deleted from the bucket, but its catalog records could not be removed: "
    "they stay, marked missing. The details are in the terminal window where IceDepot runs."
)
VIDEO_KEPT = (
    "The photo was deleted, but the video of this Live Photo was not, and is still archived as "
    "a file of its own. The details are in the terminal window where IceDepot runs."
)
VIDEO_PARTLY = (
    "The photo was deleted, but the video of this Live Photo may be only partly deleted: the "
    "catalog records it as missing. The details are in the terminal window where IceDepot runs."
)
LEFTOVERS = (
    "Some thumbnails or previews of this file could not be removed and are still in the "
    "bucket. The details are in the terminal window where IceDepot runs."
)
NO_CATALOG = (
    "The catalog cannot be read right now. "
    "The details are in the terminal window where IceDepot runs."
)
PATH_NOT_REMOVED = (
    "The path was not removed. The details are in the terminal window where IceDepot runs."
)
PATH_GONE = "This path is not recorded for this file any more. Nothing was changed."
PATH_WARNINGS = (
    "The path was removed. The catalog snapshot or the bucket's lock had a problem afterwards: "
    "the details are in the terminal window where IceDepot runs."
)
WARNINGS = (
    "Deleted. The catalog snapshot or the bucket's lock had a problem afterwards: "
    "the details are in the terminal window where IceDepot runs."
)


def helped_by_signing_in(problem: str) -> bool:
    return problem == NOT_SIGNED_IN or delete_limit.is_refusal(problem)


def add_delete_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: ServerSettings,
    *,
    connect: Connect = auth.connect,
    admin: AdminClient = auth.admin_client,
    open_catalog: OpenCatalog = catalog.open_read_only,
    open_writable: OpenCatalog = catalog.open_catalog,
) -> None:
    csrf = csrf_token(settings.token)

    def render(request: Request, context: dict[str, Any], code: int = 200) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "_delete.html" if wants_part(request) else "delete.html",
            {
                "part": wants_part(request),
                "version": version("icedepot"),
                "csrf": csrf,
                "csrf_field": CSRF_FIELD,
                "locked": context.get("error") in (BUSY, PATH_BUSY),
                "sign_in": helped_by_signing_in(context.get("error", "")),
                "confirm_word": archive_delete.CONFIRM_WORD,
                **context,
            },
            code,
        )

    def planned(lookup: shown.Lookup) -> dict[str, Any] | None:
        """The plan for one file, or None when it cannot be deleted. Raises CatalogError."""
        with open_catalog() as cat:
            found = lookup(cat)
            if found is None or found.bucket is None:
                return None
            try:
                deletion = archive_delete.plan(cat, found.bucket, [found.key])
            except (archive_delete.DeleteError, cost.PriceError) as error:
                log.warning("Delete page: %s", error)
                return None
            item_shown = next(iter(browse.items(cat, [found.id])), None)
            picture = (item_shown.thumb or item_shown.still) if item_shown else None
        item = deletion.items[0]
        return {
            "stale": sync.staleness_line(found.bucket, when=human.when),
            "file": shown.reference(found),
            "file_id": found.id,
            "seen": archive_delete.fingerprint(deletion),
            "name": found.name,
            "thumb": f"/previews/{found.sha256}/{picture}" if picture else None,
            "type_icon": file_icons.icon_for(found.rel_path),
            "deletion": deletion,
            "item": item,
            "lines": archive_delete.summary_lines(deletion),
            "charge_text": deletion.charge_text(),
            "photos_text": deletion.photos_text(),
        }

    @app.get("/delete", response_class=HTMLResponse)
    def delete_page(request: Request, id: str = "") -> HTMLResponse:
        try:
            context = planned(shown.by_id(id))
        except catalog.CatalogError as error:
            log.warning("Delete page: catalog not read: %s", error)
            return render(request, {"error": NO_CATALOG}, 503)
        if context is None:
            return render(request, {"error": NO_FILE}, 404)
        return render(request, context)

    def remove(
        context: dict[str, Any], lookup: shown.Lookup
    ) -> tuple[archive_delete.Outcome | None, str]:
        """Sign in, take the admin role, sync and delete. The outcome, or None and the text to
        show."""
        connection = connect()
        if connection.state is not auth.SignIn.READY or connection.bucket is None:
            return None, NOT_SIGNED_IN
        deletion: archive_delete.DeletePlan = context["deletion"]
        if deletion.bucket != connection.bucket:
            return None, OTHER_BUCKET
        try:
            admin_s3 = admin(connection)
        except auth.AdminUnavailable as error:
            log.warning("Delete: %s", error)
            return None, error.text if isinstance(error, auth.AdminNeedsMfa) else NO_ADMIN
        s3 = connection.client("s3")
        try:
            synced = sync.sync(s3, deletion.bucket)
            if synced.action is sync.Action.BUSY:
                return None, BUSY
            again = planned(lookup)
            if again is None or again["seen"] != context["seen"]:
                return None, CHANGED
            outcome = archive_delete.run(
                again["deletion"],
                s3=s3,
                admin_s3=admin_s3,
                open_catalog=open_writable,
                confirmed=True,
            )
        except marker.MarkerError as error:
            log.warning("Delete: lock not taken: %s", error)
            return None, BUSY
        except sync.SyncError as error:
            log.warning("Delete: catalog not synced: %s", error)
            return None, NOT_SYNCED
        except archive_delete.Changed:
            return None, CHANGED
        except archive_delete.NotCertain as error:
            log.warning("Delete: %s", error)
            return None, NEWER if isinstance(error, archive_delete.NewerRecords) else NOT_SYNCED
        except archive_delete.DeleteError as error:
            log.warning("Delete: %s", error)
            return None, NOT_DONE
        if outcome.result.failed:
            log.warning("Delete stopped: %s", outcome.result.failed)
        for leftover in outcome.result.leftovers:
            log.warning("Delete: left in the bucket: %s", leftover)
        for warning in outcome.warnings:
            log.warning("Delete: %s", warning)
        if outcome.result.moved and not outcome.result.deleted and not outcome.result.failed:
            return None, CHANGED
        return outcome, ""

    @app.post("/delete", response_class=HTMLResponse)
    async def delete_file(request: Request) -> Response:
        fields = await form_fields(request, settings.token)
        if fields is None:
            return REFUSED
        try:
            context = await run_in_threadpool(planned, shown.by_form(fields))
        except catalog.CatalogError as error:
            log.warning("Delete page: catalog not read: %s", error)
            return render(request, {"error": NO_CATALOG}, 503)
        if context is None:
            return render(request, {"error": CHANGED}, 409)
        # Delete only what the page showed: a sync can have paired the photo with a video since.
        if context["seen"] != fields.get("seen"):
            return render(request, {**context, "error": CHANGED}, 409)
        if (fields.get("confirm") or "").strip() != archive_delete.CONFIRM_WORD:
            return render(request, {**context, "error": NOT_CONFIRMED}, 400)
        lookup = shown.by_form(fields)
        try:
            outcome, problem = await run_in_threadpool(remove, context, lookup)
            if problem == CHANGED:  # show the file as it is now
                context = await run_in_threadpool(planned, lookup) or {}
        except catalog.CatalogError as error:
            log.warning("Delete: catalog: %s", error)
            return render(request, {**context, "error": f"Nothing was deleted. {NO_CATALOG}"}, 503)
        if outcome is None:
            return render(request, {**context, "error": problem}, 409)
        result = outcome.result
        if result.failed and not result.deleted:
            problem = STOPPED if result.partly else REFUSED_KEPT
            return render(request, {**context, "error": problem, "changed": True}, 500)
        # The video of a Live Photo is deleted after its photo, so it can stop the run alone.
        records_kept = result.failed and len(result.deleted) + len(result.not_done) == len(
            context["deletion"].items
        )
        warnings = [RECORDS_KEPT] if records_kept else []
        if result.partly:
            warnings.append(VIDEO_PARTLY)
        elif len(result.deleted) < len(context["deletion"].items):
            warnings.append(VIDEO_KEPT)
        warnings += [LEFTOVERS] if result.leftovers else []
        warnings += [WARNINGS] if outcome.warnings else []
        return render(
            request,
            {
                "name": context["name"],
                "done": True,
                "with_video": len(result.deleted) > 1,
                "removed": archive_delete.things(result.thumbs_removed),
                "warnings": warnings,
                "photos_text": context["deletion"].photos_text(result.gone),
            },
            500 if result.failed else 200,
        )

    def remove_one_path(lookup: shown.Lookup, path: str) -> tuple[str, int, bool]:
        """Remove one path. (text to show or "", status code, whether it was removed)"""
        with open_catalog() as cat:
            found = lookup(cat)
            if found is None or found.bucket is None:
                return PATH_GONE, 409, False
            try:
                removal = remove_path.plan(cat, found.bucket, found.key, path)
            except remove_path.RemovePathError as error:
                log.warning("Remove path: %s", error)
                return PATH_GONE, 409, False
        connection = connect()
        if connection.state is not auth.SignIn.READY or connection.bucket is None:
            return NOT_SIGNED_IN, 409, False
        if removal.bucket != connection.bucket:
            return OTHER_BUCKET, 409, False
        try:
            outcome = remove_path.run(
                removal, s3=connection.client("s3"), open_catalog=open_writable
            )
        except marker.MarkerError as error:
            log.warning("Remove path: lock not taken: %s", error)
            return PATH_BUSY, 409, False
        except (remove_path.RemovePathError, catalog.CatalogError) as error:
            log.warning("Remove path: %s", error)
            return PATH_NOT_REMOVED, 500, False
        for warning in outcome.warnings:
            log.warning("Remove path: %s", warning)
        return PATH_WARNINGS if outcome.warnings else "", 200, True

    @app.post("/delete/path", response_class=HTMLResponse)
    async def remove_path_route(request: Request) -> Response:
        fields = await form_fields(request, settings.token)
        if fields is None:
            return REFUSED
        path = fields.get("path", "")
        try:
            text, code, removed = await run_in_threadpool(
                remove_one_path, shown.by_form(fields), path
            )
            context = await run_in_threadpool(planned, shown.by_form(fields)) or {}
        except catalog.CatalogError as error:
            log.warning("Remove path: catalog not read: %s", error)
            return render(request, {"error": NO_CATALOG}, 503)
        return render(
            request, {**context, "error": text, "path_removed": path if removed else ""}, code
        )
