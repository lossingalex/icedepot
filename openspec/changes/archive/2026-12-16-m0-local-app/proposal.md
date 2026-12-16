# Proposal

## Why

M0's exit criterion includes "`uvx icedepot` serves a page". Today the package has no command and no web server, so there is nothing to run. This change adds the `icedepot` command and a first local page, built with the local-server hardening from section 10.2 of `docs/SPEC.md` from the start, because every later page sits on top of it. It is batch 1 of the rest of M0; the AWS work (CloudFormation, sign-in, bucket health) is batch 2.

The maintainer decided on 2026-12-16 to keep IceDepot private and local for now: nothing is published to PyPI in this change, and the app is tested by installing it from the repository.

## What Changes

- **`icedepot` command** (Typer, entry point `icedepot = icedepot.cli:app`):
  - `icedepot` with no subcommand runs `icedepot serve`;
  - `icedepot serve` starts the local server, opens the browser at the launch URL, and prints that URL;
  - `--no-browser` and `--port` options;
  - `icedepot --version`.
- **Local web server** (FastAPI + Uvicorn + Jinja2), hardened from day one:
  - listens on `127.0.0.1` only, on a random free port by default;
  - a random launch token, passed once in the opening URL, is swapped for an HttpOnly, SameSite=Strict cookie, and any request without it is rejected;
  - Host header check against DNS rebinding, Origin check on state-changing requests, no CORS;
  - strict Content Security Policy and other security headers.
- **First page:** the IceDepot home page shows the name, version, status (pre-alpha, not connected to AWS yet), and the promise that IceDepot never deletes local files. It uses no JavaScript and makes no network calls; its CSS is served by the app itself.
- **Packaging:**
  - templates and static files ship inside the wheel;
  - project URLs and classifiers are added;
  - the app runs from a clone (`uv run icedepot`), and installs from the repository with `uv tool install` or `uvx --from <path-or-git-url> icedepot`;
  - the README and CONTRIBUTING say how.

**Out of scope:**
- Any AWS call, sign-in or bucket check (batch 2).
- Publishing to PyPI, `release.yml`, the `pypi` environment (batch 3, deferred while the repository stays private).
- CSRF tokens: there are no forms yet. The first change that adds a form adds them; this change adds the Origin check they build on.
- HTMX and the gallery library are vendored when the first page needs them.

## Capabilities

### New Capabilities
- `command-line`: the `icedepot` command, its options, version output and exit codes.
- `local-web-server`: how the local server listens, starts, authenticates the browser and protects itself (launch token, cookie, Host and Origin checks, security headers).
- `home-page`: what the first page shows, and that it works without any network access or JavaScript.
- `packaging`: how IceDepot is built and installed while it is not on PyPI (wheel contents, entry point, install from a clone or the repository).

### Modified Capabilities
- `open-source-readiness`: the README install section also explains how to run IceDepot from the repository while it is not released.

## Impact

- New runtime dependencies, each needed for the first page and named in section 6 of the spec:
  - `fastapi`: the web routes;
  - `uvicorn`: the local server;
  - `jinja2`: the page templates;
  - `typer`: the command line.
  
  `httpx2` joins the dev group because FastAPI's test client needs it (Starlette deprecates the older `httpx` for this). All are MIT or BSD licensed, so the CI license check passes.
- New files: `src/icedepot/cli/` (command), `src/icedepot/web/` (app, security middleware, templates, static CSS), tests under `tests/unit/`.
- Changed files: `pyproject.toml` (dependencies, entry point, URLs, classifiers), `uv.lock`, `README.md`, `CONTRIBUTING.md`, `CHANGELOG.md`.
- The core stays free of web imports, and the architecture test keeps checking that.
