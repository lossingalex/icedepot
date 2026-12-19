# Tasks

## 1. Fix

- [x] 1.1 Send `Referrer-Policy: same-origin` on every response
- [x] 1.2 Keep refusing `Origin: null` on state-changing requests

## 2. Tests and docs

- [x] 2.1 Tests: header value, `Origin: null` refused, same-origin form POST with cookie and CSRF token accepted
- [x] 2.2 CHANGELOG
- [x] 2.3 `uv run poe check` and `openspec validate --all --strict` pass
