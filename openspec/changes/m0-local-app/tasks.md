# Tasks

## 1. Dependencies and packaging

- [x] 1.1 Add `fastapi`, `uvicorn`, `jinja2` and `typer` as runtime dependencies and `httpx2` to the dev group with `uv add`, and verify `uv sync --locked` succeeds and the CI license check (pip-licenses on runtime dependencies) passes locally
- [x] 1.2 Add the entry point `icedepot = "icedepot.cli:app"`, project URLs and classifiers to `pyproject.toml`, and verify `uv run icedepot --version` prints the version once the CLI exists (task 3.1)

## 2. Web server and home page

- [x] 2.1 Write `icedepot.web.settings.ServerSettings` and `icedepot.web.app.create_app(settings)`, with `/` (home page) and `/healthz`, and verify with `TestClient` that `/healthz` returns `{"status": "ok", "version": ...}` once authenticated
- [x] 2.2 Write the security middleware (Host check, launch token and cookie, Origin check, security headers) and its tests covering every scenario in `specs/local-web-server/spec.md` (launch redirect, missing or wrong or stale token, bad Host, cross-site POST, no CORS header, headers on 200, 400 and 403 responses), and verify they pass
- [x] 2.3 Write the home page template and the CSS file, and verify with tests that the page shows the name, version, pre-alpha status and never-deletes statement, contains no `<script>` and no external URL in `src`/`href`, and that the CSS is served
- [x] 2.4 Verify the architecture and SPDX tests still pass (core has no web imports; every new Python file has the SPDX line)

## 3. Command line

- [x] 3.1 Write `icedepot.cli` (Typer app: default command runs `serve`; `serve --no-browser --port`; `--version`; `--help`) with socket-first binding on 127.0.0.1, access log off, and the browser opened after start-up. Verify with `CliRunner` tests for `--version`, `--help`, `--no-browser` and "port in use" (exit status 1, port named in the message), with the server and browser replaced by fakes
- [x] 3.2 Add an integration test that runs the real server on a random port in a thread, opens the launch URL over loopback, follows the redirect with the cookie, and gets the home page; verify it passes and shuts the server down

## 4. Install and docs

- [x] 4.1 Verify `uv build` puts the templates, static files and the `icedepot` console script into the wheel (a test or a scripted check), and that `uvx --from <clone path> icedepot --version` works from a fresh directory
- [x] 4.2 Update the README install section (not released; run from a clone with `uv run icedepot`; install from the repository with `uv tool install <path-or-git-url>`), CONTRIBUTING (how to run the app) and CHANGELOG (Unreleased: the local app), and verify the commands as written
- [x] 4.3 Verify by reading `.github/workflows/` that no workflow publishes a package

## 5. Integration check

- [ ] 5.1 Push, open the pull request, and verify CI is green; in a fresh clone, verify `uv sync --locked`, `uv run poe check`, `openspec validate --all --strict` and a manual `uv run icedepot serve --no-browser` started and fetched with `curl` through the launch URL (cookie jar) return the home page

## Workflow follow-up

- Maintainer reviews the result; then `/openspec-archive-change m0-local-app` on the same branch before merge.
- Batch 2 (CloudFormation, sign-in, bucket health) is a separate change.
