# Proposal

## Why

Every form on the local web page (Sync now, Choose in Finder, See what will be archived, and the rest) fails in a real browser with "Cross-origin request refused." The pages are served with `Referrer-Policy: no-referrer`. Under that policy browsers send `Origin: null` on a form POST, even to the same page's own origin (Fetch standard, "serialize a request origin"). The Origin check then refuses the request, because `null` is not `http://127.0.0.1:<port>` or `http://localhost:<port>`. The unit tests did not catch it: the test client sends no Origin header unless a test sets one.

Checked in Chromium: a form POST from a page with `no-referrer` sends `Origin: null`; with `same-origin` it sends `http://127.0.0.1:<port>`.

## What Changes

- The security headers send `Referrer-Policy: same-origin` instead of `no-referrer`. Same-origin requests then carry the page's real origin, so the Origin check passes. Requests to any other origin (links to AWS or the docs) still carry no Referer, and the launch token never reaches a URL that could leak (it is removed by the first redirect).
- The Origin check stays strict: `Origin: null` is still refused, now named in the spec, so a sandboxed frame or a page with an opaque origin cannot post to the server. The cookie (SameSite=Strict) and the CSRF token stay as they are.

## Capabilities

### Modified Capabilities

- `local-web-server`: the Referrer-Policy value; `Origin: null` named as refused; a same-origin form POST named as accepted.

## Impact

- `src/icedepot/web/security.py` (one header value), `tests/unit/web/test_security.py`.
- No new dependency. Safety rules unchanged.
