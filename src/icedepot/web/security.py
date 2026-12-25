# SPDX-License-Identifier: Apache-2.0
"""Hardening for the local web server (docs/SPEC.md section 10.2).

One pure ASGI middleware, outermost, so it also covers static files and error responses:
1. Host check against DNS rebinding.
2. Launch token: swapped once for an HttpOnly, SameSite=Strict cookie; required afterwards.
3. Origin check on state-changing requests. No CORS headers are ever sent.
   (Forms also carry a CSRF token, checked by each POST route: see ``csrf_ok``.)
4. Security headers on every response.

Pages are never stored by the browser. The vendored files may be, but only with a check at each
use (`no-cache`), as they hold nothing private.
"""

import base64
import hashlib
import hmac
import secrets
from http.cookies import SimpleCookie
from urllib.parse import parse_qs

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from icedepot.web.settings import TOKEN_COOKIE, ServerSettings

STATIC_PREFIX = "/static/"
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


# The same for a person in a browser. It has its own style block, since a tab without the token
# gets no other file; that block alone is allowed, by its hash, on this response alone.
_FORBIDDEN_STYLE = """
:root { color-scheme: light dark; --ground: #f3f7f8; --card: #ffffff; --ink: #0b1f24;
  --muted: #536a70; --line: #dce6e9; --well: #e2f5fb; }
@media (prefers-color-scheme: dark) { :root { --ground: #0a1417; --card: #121b1e;
  --ink: #e4eef0; --muted: #9bb0b5; --line: #22343a; --well: #10303a; } }
body { margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 20px;
  box-sizing: border-box; background: var(--ground); color: var(--ink);
  font: 400 16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width: 480px; padding: 28px; border: 1px solid var(--line); border-radius: 14px;
  background: var(--card); }
h1 { font-size: 22px; line-height: 1.25; margin: 0 0 10px; }
p { margin: 0 0 12px; }
code { display: inline-block; padding: 2px 8px; border-radius: 6px; background: var(--well);
  font: 14px/1.6 ui-monospace, Menlo, Consolas, monospace; }
.hint { color: var(--muted); font-size: 14px; margin: 0; }
"""
FORBIDDEN_PAGE = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>IceDepot is not open in this tab</title>
<style>{_FORBIDDEN_STYLE}</style>
</head>
<body>
<main>
<h1>This IceDepot session is not open in this browser tab</h1>
<p>IceDepot starts a new private session each time it runs, so an old tab or bookmark stops
working.</p>
<p>Open the link that <code>icedepot</code> printed in the terminal. If IceDepot runs in the
background, type <code>icedepot service open</code>.</p>
<p class="hint">You can close this tab.</p>
</main>
</body>
</html>
"""
_STYLE_HASH = base64.b64encode(hashlib.sha256(_FORBIDDEN_STYLE.encode()).digest()).decode()
FORBIDDEN_POLICY = f"default-src 'none'; style-src 'sha256-{_STYLE_HASH}'; frame-ancestors 'none'"

CSRF_FIELD = "csrf"
_CSRF_LABEL = b"icedepot-csrf-v1"


def csrf_token(token: str) -> str:
    """The CSRF token for forms, derived from this run's launch token (HMAC-SHA256)."""
    return hmac.new(token.encode(), _CSRF_LABEL, hashlib.sha256).hexdigest()


def same_secret(given: str, token: str) -> bool:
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

        headers = request_headers(scope)
        if headers.get("host") not in self.settings.allowed_hosts:
            await plain_answer(send, 400, "Bad Host header.\n")
            return

        method = scope["method"]
        if scope["path"] == "/" and method == "GET":
            url_token = parse_qs(scope.get("query_string", b"").decode()).get("token", [""])[0]
            if url_token:
                if same_secret(url_token, self.settings.token):
                    await _launch_redirect(send, self.settings.token)
                else:
                    await _forbidden(send, headers)
                return

        cookie_token = cookie_of(headers.get("cookie", ""), TOKEN_COOKIE)
        if not cookie_token or not same_secret(cookie_token, self.settings.token):
            await _forbidden(send, headers)
            return

        if method not in SAFE_METHODS:
            origin = headers.get("origin")
            if origin is not None and origin not in self.settings.allowed_origins:
                await plain_answer(send, 403, "Cross-origin request refused.\n")
                return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = with_security(
                    message.get("headers", []), scope["path"], message["status"]
                )
            await send(message)

        await self.app(scope, receive, send_with_headers)


def request_headers(scope: Scope) -> dict[str, str]:
    return {
        name.decode("latin-1").lower(): value.decode("latin-1") for name, value in scope["headers"]
    }


def cookie_of(header: str, name: str) -> str | None:
    cookie: SimpleCookie = SimpleCookie()
    try:
        cookie.load(header)
    except Exception:
        return None
    morsel = cookie.get(name)
    return morsel.value if morsel else None


def with_security(
    headers: list[tuple[bytes, bytes]], path: str = "", status: int = 200
) -> list[tuple[bytes, bytes]]:
    """The answer's headers with the security headers. Only a static file that was found may be
    kept by the browser: the page for a missing one has the frame of every page."""
    names = {name for name, _ in SECURITY_HEADERS}
    if path.startswith(STATIC_PREFIX) and status in (200, 206, 304):
        extra = [(n, v) for n, v in SECURITY_HEADERS if n != b"cache-control"]
        extra.append((b"cache-control", b"no-cache"))
    else:
        extra = list(SECURITY_HEADERS)
    kept = [
        (n, v)
        for n, v in headers
        if n.lower() not in names and not n.lower().startswith(b"access-control-")
    ]
    return kept + extra


async def _forbidden(send: Send, headers: dict[str, str]) -> None:
    """403 without any IceDepot content: a page for a browser, plain text for anything else."""
    if "text/html" not in headers.get("accept", ""):
        await plain_answer(send, 403, FORBIDDEN_TEXT)
        return
    body = FORBIDDEN_PAGE.encode()
    sent = [
        (name, FORBIDDEN_POLICY.encode() if name == b"content-security-policy" else value)
        for name, value in SECURITY_HEADERS
    ]
    sent.append((b"content-type", b"text/html; charset=utf-8"))
    sent.append((b"content-length", str(len(body)).encode()))
    await send({"type": "http.response.start", "status": 403, "headers": sent})
    await send({"type": "http.response.body", "body": body})


async def plain_answer(send: Send, status: int, text: str) -> None:
    body = text.encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": with_security(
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
            "headers": with_security(
                [(b"location", b"/"), (b"set-cookie", cookie.encode()), (b"content-length", b"0")]
            ),
        }
    )
    await send({"type": "http.response.body", "body": b""})
