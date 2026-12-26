# SPDX-License-Identifier: Apache-2.0
"""The app a phone reaches over Wi-Fi (specs/phone-access): send photos and videos, archive them,
and look at the archive.

It is an app of its own, not the computer's pages behind a filter: what is not a route here does
not exist for a phone. ``web.wifi`` runs it while the switch in Settings is on. Its pages show no
local path, bucket or account, and errors are told in fixed words.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from icedepot.core import (
    archive_job,
    awake,
    browse,
    catalog,
    destination,
    media,
    phone,
    plan,
    search,
    sync,
)
from icedepot.web import archive, folder_field, human, library, previews
from icedepot.web import browse as browse_pages
from icedepot.web.review_list import into_of, progress
from icedepot.web.runner import ArchiveRunner, Review
from icedepot.web.security import (
    CSRF_FIELD,
    SAFE_METHODS,
    STATIC_PREFIX,
    cookie_of,
    csrf_ok,
    csrf_token,
    plain_answer,
    request_headers,
    with_security,
)

log = logging.getLogger(__name__)

SIGN_IN = "/sign-in"
SESSION_COOKIE = "icedepot_phone"
CSRF_HEADER = "x-icedepot-csrf"
# A form of these pages is far smaller. Only a photo may be larger, and is never held in memory.
MOST_FORM_BYTES = 16_384
A_PHOTO = "/file"
# A phone that leaves the Wi-Fi says nothing. After this time without a byte, the file is cut.
SILENT_SECONDS = 60.0
WRITE_BYTES = 2**20  # what is written to the disk in one go
SHOWN_SENDINGS = 5
MOST_SENDINGS = 100
KINDS = [media.PHOTO, media.VIDEO]

WRONG = "That is not the password. It is in Settings, in IceDepot on your computer."
WAIT = "Too many wrong passwords. Wait half a minute, then try again."
REFUSED = {"error": "This page is too old. Open it again."}
PHONE_FOLDER = "Phone"  # where the photos go when no other folder is typed
BAD_FOLDER = (
    "This folder cannot be used. Put / between folders. A name is at most 255 bytes long, holds no "
    "invisible character, and is not . or .. alone."
)
REASONS = {why: why.value for why in phone.Refusal}


class Access(Protocol):
    """What the app asks the switch (``web.wifi.WifiAccess``)."""

    @property
    def hosts(self) -> frozenset[str]: ...

    def sign_in(self, given: str, address: str) -> tuple[str | None, bool]: ...

    def knows(self, session: str) -> bool: ...


class PhoneGate:
    """The outermost layer: who may come in. Everything but the sign-in page and the vendored
    files needs a session."""

    def __init__(self, app: ASGIApp, access: Access) -> None:
        self.app = app
        self.access = access

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return  # no websocket here, and the server sends no lifespan events
        headers = request_headers(scope)
        client = scope.get("client")
        # Loopback is this computer itself, which has the real pages anyway.
        if not client or not (phone.is_home_address(client[0]) or client[0] == "127.0.0.1"):
            await plain_answer(send, 403, "Only for the home network.\n")
            return
        hosts = self.access.hosts
        if headers.get("host", "").lower() not in hosts:
            await plain_answer(send, 400, "Bad Host header.\n")
            return
        if "transfer-encoding" in headers:  # browsers always give the length, which is checked
            await plain_answer(send, 411, "Give the length.\n")
            return
        path, method = scope["path"], scope["method"]
        if method not in SAFE_METHODS:
            origin = headers.get("origin")
            if origin is not None and origin.lower() not in {f"http://{host}" for host in hosts}:
                await plain_answer(send, 403, "Cross-origin request refused.\n")
                return
            length = headers.get("content-length", "")
            small = length.isdigit() and len(length) < 9 and int(length) <= MOST_FORM_BYTES
            if not small and not path.endswith(A_PHOTO):
                await plain_answer(send, 413, "Too large.\n")
                return
        session = cookie_of(headers.get("cookie", ""), SESSION_COOKIE) or ""
        known = self.access.knows(session)
        if not known and path != SIGN_IN and not path.startswith(STATIC_PREFIX):
            if "text/html" in headers.get("accept", ""):  # a page or a form, not a script
                await _to_sign_in(send)
            else:
                await plain_answer(send, 401, "Sign in first.\n")
            return
        scope.setdefault("state", {})["session"] = session if known else ""

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = with_security(
                    message.get("headers", []), path, message["status"]
                )
            await send(message)

        await self.app(scope, receive, send_with_headers)


async def _to_sign_in(send: Send) -> None:
    headers = [(b"location", SIGN_IN.encode()), (b"content-length", b"0")]
    await send(
        {"type": "http.response.start", "status": 303, "headers": with_security(headers)},
    )
    await send({"type": "http.response.body", "body": b""})


@dataclass
class Sent:
    """One sending and, once its files are there, its number in the computer's list."""

    sending: phone.Sending
    review: int | None = None
    unsent: int = 0  # files the person chose, and went on without
    guard: threading.Lock = field(default_factory=threading.Lock)


async def _take(
    request: Request, arriving: phone.Arriving, modified: int, stay_awake: Callable[[], None]
) -> phone.Arrived:
    """Write the body of ``request`` to the disk. Raises PhoneError. Nothing is left of a file
    that does not come whole, also when the phone or the server goes away."""
    buffer = bytearray()
    body = request.stream()
    try:
        while True:
            try:
                async with asyncio.timeout(SILENT_SECONDS):
                    buffer += await anext(body)
            except StopAsyncIteration:
                break
            if len(buffer) >= WRITE_BYTES:
                stay_awake()
                await run_in_threadpool(arriving.write, bytes(buffer))
                buffer.clear()
        await run_in_threadpool(arriving.write, bytes(buffer))
        return await run_in_threadpool(arriving.done, modified)
    except (ClientDisconnect, TimeoutError):
        raise phone.PhoneError(phone.Refusal.NOT_WHOLE) from None
    finally:
        arriving.cut()


def _whole(text: str | None) -> int:
    """A whole number of an address, 0 when it is none."""
    return int(text) if text and text.isascii() and text.isdigit() and len(text) < 16 else 0


def create_phone_app(
    access: Access,
    templates: Jinja2Templates,
    static: Path,
    runner: ArchiveRunner,
    source: previews.PreviewSource,
    *,
    folder: Callable[[], Path] = phone.pictures_folder,
    stay_awake: Callable[[], None] | None = None,
) -> FastAPI:
    """Build the phone's app, new each time the switch goes on."""
    app = FastAPI(title="IceDepot", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=static), name="static")
    stay_awake = stay_awake or awake.WhileUsed()
    all_sent: dict[str, Sent] = {}

    def session(request: Request) -> str:
        return str(request.state.session)

    def page(
        request: Request, name: str, context: dict[str, object] | None = None, code: int = 200
    ) -> HTMLResponse:
        token = session(request)
        base = {"csrf": csrf_token(token) if token else "", "csrf_field": CSRF_FIELD}
        return templates.TemplateResponse(
            request, f"phone/{name}.html", {**base, **(context or {})}, status_code=code
        )

    def from_script(request: Request) -> bool:
        return csrf_ok(session(request), request.headers.get(CSRF_HEADER, ""))

    def missing(request: Request) -> Response:
        return page(request, "missing", code=404)

    # Signing in.

    @app.get(SIGN_IN, response_class=HTMLResponse)
    def sign_in_page(request: Request) -> Response:
        return RedirectResponse("/", 303) if session(request) else page(request, "sign_in")

    @app.post(SIGN_IN)
    async def sign_in(request: Request) -> Response:
        fields = parse_qs((await request.body()).decode("utf-8", "replace"))
        given = fields.get("password", [""])[0]
        address = request.client.host if request.client else ""
        token, wait = await run_in_threadpool(access.sign_in, given, address)
        if token is None:
            code = 429 if wait else 403
            return page(request, "sign_in", {"problem": WAIT if wait else WRONG}, code)
        answer = RedirectResponse("/", 303)
        answer.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="strict", path="/")
        return answer

    # Sending.

    def review_of(sent: Sent) -> Review | None:
        return runner.find(sent.review)

    def folders_there() -> dict[str, int]:
        return folder_field.folders_there(source.open_catalog, map(into_of, runner.reviews()))

    def last_folder() -> str:
        """Where the photos sent last go, for the next ones."""
        found = [review_of(sent) for sent in list(all_sent.values())]
        gone = [into_of(review) for review in found if review is not None]
        return gone[-1] if gone else ""

    def line_for(typed: str, there: dict[str, int]) -> dict[str, object]:
        """What the field says of ``typed``. A phone's photos are in no folder there, so there is
        no name to keep: with nothing typed they go to ``PHONE_FOLDER``."""
        choice = destination.Choice(typed if typed.strip() else PHONE_FOLDER, keep_name=False)
        return folder_field.line(there, choice, None)

    def field_for(typed: str) -> dict[str, object]:
        """The field for the folder of the archive."""
        return {
            "source": "/folders",
            "label": "Save them in this IceDepot folder",
            "typed": typed,
            "line": line_for(typed, folders_there()),
        }

    @app.get("/folders")
    def folders(typed: str = "") -> Response:
        """What the field for a folder of the archive suggests and says, for its script."""
        typed, there = typed[: folder_field.MAX_TYPED], folders_there()
        found = folder_field.answer(there, destination.Choice(typed, keep_name=False), None)
        return JSONResponse({**found, "line": line_for(typed, there)})

    @app.get("/", response_class=HTMLResponse)
    def send_page(request: Request) -> Response:
        rows = [
            {"id": key, "sent": sent, "state": review.job.view() if review else None}
            for key, sent in reversed(list(all_sent.items()))
            if sent.sending.arrived
            for review in [review_of(sent)]
        ]
        iphone = "iPhone" in request.headers.get("user-agent", "")
        return page(
            request,
            "send",
            {
                "rows": rows[:SHOWN_SENDINGS],
                "Phase": archive_job.Phase,
                "field": field_for(last_folder() or ("iPhone" if iphone else PHONE_FOLDER)),
            },
        )

    @app.post("/send")
    def begin(request: Request) -> Response:
        if not from_script(request):
            return JSONResponse(REFUSED, 403)
        if len(all_sent) >= MOST_SENDINGS:  # forget the tries where nothing came
            for key in [key for key, sent in list(all_sent.items()) if not sent.sending.arrived]:
                all_sent.pop(key, None)
        sending = phone.Sending(folder())
        all_sent[sending.id] = Sent(sending)
        return JSONResponse({"id": sending.id})

    @app.post("/send/{number}/file")
    async def take_file(request: Request, number: str) -> Response:
        sent = all_sent.get(number)
        if not from_script(request):
            return JSONResponse(REFUSED, 403)
        if sent is None or sent.review is not None:
            return JSONResponse(REFUSED, 409)
        params = request.query_params
        stay_awake()
        try:
            arriving = await run_in_threadpool(
                sent.sending.receive, params.get("name", ""), _whole(params.get("size"))
            )
            modified = _whole(params.get("modified"))
            arrived = await _take(request, arriving, modified, stay_awake)
        except phone.PhoneError as error:
            return JSONResponse({"error": REASONS[error.why]}, 422)
        if sent.review is not None:  # the computer looks at the others already
            return JSONResponse(REFUSED, 409)
        return JSONResponse({"name": arrived.name})

    @app.post("/send/{number}/done")
    async def all_arrived(request: Request, number: str) -> Response:
        """Everything that will come is there: let the computer read it."""
        fields = await archive.form_fields(request, session(request))
        if fields is None:
            return archive.REFUSED
        sent = all_sent.get(number)
        if sent is None or not sent.sending.arrived:
            return missing(request)
        given = fields.get("into", "")
        try:
            into = destination.clean(given) or PHONE_FOLDER
        except destination.PlanError:
            wrong = {"bad": BAD_FOLDER, "field": field_for(given)}
            return page(request, "sent", {**about(number, sent), **wrong})
        await run_in_threadpool(read, sent, into, _whole(fields.get("unsent")))
        return RedirectResponse(f"/send/{sent.sending.id}", 303)

    def read(sent: Sent, into: str, unsent: int) -> None:
        with sent.guard:  # a second press finds the first
            where = sent.sending.folder
            if sent.review is not None or where is None:
                return
            names = tuple(one.name for one in sent.sending.arrived)
            sent.unsent = unsent
            sent.review = runner.plan(where, into, names=names)

    def last_matched() -> str:
        """When this computer's catalog last matched the archive, in words, "" when unknown."""
        try:
            with source.open_catalog() as cat:
                record = sync.load_records().get(cat.last_bucket() or "")
        except catalog.CatalogError:
            return ""
        return human.when(record.synced_at) if record is not None else ""

    def counted(files: int, found: plan.ArchivePlan) -> dict[str, int]:
        """What the computer found, by kind. The numbers add up to ``files``."""
        action = plan.Action
        counts = {
            "upload": found.count(action.UPLOAD),
            "archived": found.count(action.ALREADY_ARCHIVED)
            + found.count(action.DUPLICATE_OF_ARCHIVE),
            "twice": found.count(action.DUPLICATE_IN_BATCH),
        }
        return {**counts, "unread": max(0, files - sum(counts.values()))}

    def about(number: str, sent: Sent) -> dict[str, object]:
        """What the page of a sending shows."""
        files = sent.sending.arrived
        review = review_of(sent)
        state = review.job.view() if review is not None else None
        found = state.plan if state is not None else None
        going_on = (
            review is not None
            and state is not None
            and (state.running or review.agreed or state.phase is archive_job.Phase.WAITING)
        )
        return {
            "id": number,
            "files": files,
            "size": sum(one.size for one in files),
            "types": phone.types(files),
            "no_place": phone.without_place(files),
            "read": sent.review is not None,
            "review": review,
            "s": state,
            "Phase": archive_job.Phase,
            "unsent": sent.unsent,
            "counts": counted(len(files), found) if found is not None else {},
            "matched": last_matched() if state is not None and not state.synced else "",
            "waits": bool(runner.paused_by),
            "going_on": going_on,
            "percent": (progress(state) or 0) if state is not None else 0,
            "field": field_for(PHONE_FOLDER),
        }

    @app.get("/send/{number}", response_class=HTMLResponse)
    def sent_page(request: Request, number: str) -> Response:
        sent = all_sent.get(number)
        if sent is None:
            return missing(request)
        return page(request, "sent", about(number, sent))

    @app.get("/send/{number}/live", response_class=HTMLResponse)
    def live(request: Request, number: str) -> Response:
        sent = all_sent.get(number)
        if sent is None:
            return Response(headers={"HX-Refresh": "true"})
        return page(request, "_state", about(number, sent))

    @app.post("/send/{number}/archive")
    async def upload(request: Request, number: str) -> Response:
        """Upload what this page showed, or look at the files again after a failure."""
        fields = await archive.form_fields(request, session(request))
        if fields is None:
            return archive.REFUSED
        sent = all_sent.get(number)
        if sent is None or sent.review is None:
            return missing(request)
        if "shown" in fields:
            await run_in_threadpool(runner.upload, sent.review, fields["shown"])
        else:
            await run_in_threadpool(runner.again, sent.review)
        return RedirectResponse(f"/send/{sent.sending.id}", 303)

    # Looking.

    @app.get("/photos", response_class=HTMLResponse)
    def photos(request: Request) -> Response:
        number = browse_pages.page_number(request.query_params.get("page"))
        query = search.make_query(
            kinds=KINDS,
            sort="newest",
            limit=browse.PAGE_SIZE,
            offset=(number - 1) * browse.PAGE_SIZE,
        )
        try:
            with source.open_catalog() as cat:
                bucket = cat.last_bucket()
                found = search.search(cat, bucket, query)
                months = search.outline(cat, bucket, query).months
                items = browse.items(cat, [hit.id for hit in found.items])
        except catalog.CatalogError as error:
            log.warning("Phone access: the catalog cannot be read: %s", error)
            return page(request, "photos", {"failed": True}, 503)
        shown = browse.Page(items, found.total, query.offset, query.limit)
        context = {"files": shown, "groups": library.groups(items, months), "number": number}
        return page(request, "photos", context)

    @app.get("/photo", response_class=HTMLResponse)
    def photo(request: Request, id: str = "") -> Response:
        try:
            with source.open_catalog() as cat:
                found = browse.details(cat, cat.last_bucket(), _whole(id))
        except browse.NotFound:
            return missing(request)
        except catalog.CatalogError as error:
            log.warning("Phone access: the catalog cannot be read: %s", error)
            return page(request, "photos", {"failed": True}, 503)
        if found.item.kind not in KINDS:
            return missing(request)
        return page(request, "photo", {"file": found, "item": found.item})

    previews.add_preview_routes(app, source)

    @app.exception_handler(404)
    def not_found(request: Request, error: HTTPException) -> Response:
        if "text/html" not in request.headers.get("accept", ""):
            return JSONResponse({"detail": "Not Found"}, 404)
        return missing(request)

    app.add_middleware(PhoneGate, access=access)
    return app
