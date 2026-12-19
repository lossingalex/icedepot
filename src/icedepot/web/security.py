# SPDX-License-Identifier: Apache-2.0
"""Hardening for the local web server (docs/SPEC.md section 10.2).

One pure ASGI middleware, outermost, so it also covers static files and error responses:
1. Host check against DNS rebinding.
2. Launch token: swapped once for an HttpOnly, SameSite=Strict cookie; required afterwards.
3. Origin check on state-changing requests. No CORS headers are ever sent.
   (Forms also carry a CSRF token, checked by each POST route: see ``csrf_ok``.)
4. Security headers on every response.
"""

import hashlib
import hmac
import secrets
from http.cookies import SimpleCookie
from urllib.parse import parse_qs

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from icedepot.web.settings import TOKEN_COOKIE, ServerSettings

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)

SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"content-security-policy", CONTENT_SECURITY_POLICY.encode()),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"same-origin"),
    (b"x-frame-options", b"DENY"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"cross-origin-resource-policy", b"same-origin"),
    (b"cache-control", b"no-store"),
)

FORBIDDEN_TEXT = (
    "This IceDepot session is not open in this browser tab.\n"
    "Open the link printed by `icedepot` in the terminal.\n"
)


CSRF_FIELD = "csrf"
_CSRF_LABEL = b"icedepot-csrf-v1"


def csrf_token(token: str) -> str:
    """The CSRF token for forms, derived from this run's launch token (HMAC-SHA256)."""
    return hmac.new(token.encode(), _CSRF_LABEL, hashlib.sha256).hexdigest()


def _same(given: str, token: str) -> bool:
    """``given`` is ``token``, compared in constant time. Compared as bytes: a text with
    characters outside ASCII (any value a browser may send) is then just a wrong token."""
    return secrets.compare_digest(given.encode("utf-8", "replace"), token.encode("utf-8"))


def csrf_ok(token: str, given: str) -> bool:
    """True when ``given`` is this run's CSRF token."""
    return bool(given) and secrets.compare_digest(given.encode(), csrf_token(token).encode())


class SecurityMiddleware:
    def __init__(self, app: ASGIApp, settings: ServerSettings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = _headers(scope)
        if headers.get("host") not in self.settings.allowed_hosts:
            await _plain(send, 400, "Bad Host header.\n")
            return

        method = scope["method"]
        if scope["path"] == "/" and method == "GET":
            url_token = parse_qs(scope.get("query_string", b"").decode()).get("token", [""])[0]
            if url_token:
                if _same(url_token, self.settings.token):
                    await _launch_redirect(send, self.settings.token)
                else:
                    await _plain(send, 403, FORBIDDEN_TEXT)
                return

        cookie_token = _cookie(headers.get("cookie", ""), TOKEN_COOKIE)
        if not cookie_token or not _same(cookie_token, self.settings.token):
            await _plain(send, 403, FORBIDDEN_TEXT)
            return

        if method not in SAFE_METHODS:
            origin = headers.get("origin")
            if origin is not None and origin not in self.settings.allowed_origins:
                await _plain(send, 403, "Cross-origin request refused.\n")
                return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = _secure(message.get("headers", []))
            await send(message)

        await self.app(scope, receive, send_with_headers)


def _headers(scope: Scope) -> dict[str, str]:
    return {
        name.decode("latin-1").lower(): value.decode("latin-1") for name, value in scope["headers"]
    }


def _cookie(header: str, name: str) -> str | None:
    cookie: SimpleCookie = SimpleCookie()
    try:
        cookie.load(header)
    except Exception:
        return None
    morsel = cookie.get(name)
    return morsel.value if morsel else None


def _secure(headers: list[tuple[bytes, bytes]]) -> list[tuple[bytes, bytes]]:
    names = {name for name, _ in SECURITY_HEADERS}
    kept = [
        (n, v)
        for n, v in headers
        if n.lower() not in names and not n.lower().startswith(b"access-control-")
    ]
    return kept + list(SECURITY_HEADERS)


async def _plain(send: Send, status: int, text: str) -> None:
    body = text.encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": _secure(
                [
                    (b"content-type", b"text/plain; charset=utf-8"),
                    (b"content-length", str(len(body)).encode()),
                ]
            ),
        }
    )
    await send({"type": "http.response.body", "body": body})


async def _launch_redirect(send: Send, token: str) -> None:
    cookie = f"{TOKEN_COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/"
    await send(
        {
            "type": "http.response.start",
            "status": 303,
            "headers": _secure(
                [(b"location", b"/"), (b"set-cookie", cookie.encode()), (b"content-length", b"0")]
            ),
        }
    )
    await send({"type": "http.response.body", "body": b""})
