# Design

## Context

See proposal.md (Why). The package currently has empty `cli`, `web`, `core` and `integrations` packages, no entry point, and no runtime dependencies. Section 6 of `docs/SPEC.md` fixes the stack: FastAPI + Uvicorn, Jinja2, HTMX later, Typer for the CLI. Section 10.2 fixes the local-server hardening. CI runs Linux on pull requests and macOS and Windows on `main`, so the code must not depend on the platform beyond opening a browser. The maintainer keeps the project private and installs from the repository.

## Goals / Non-Goals

**Goals:**
- One command starts a hardened local server and opens the home page.
- The security middleware is written once, now, and every later page inherits it.
- Everything is testable without a browser and without the network.

**Non-Goals:**
- No AWS calls, no app data folder, no catalog: nothing yet needs them.
- No JavaScript at all on the first page.

## Decisions

**1. App factory with explicit settings.** `icedepot.web.app.create_app(settings)` builds the FastAPI app from a small frozen `ServerSettings` (port, token). There is no global state, so tests create apps with known tokens and ports. The CLI creates the settings and the app at start.

**2. Bind the socket first, then hand it to Uvicorn.** The CLI opens a socket on `127.0.0.1` (port 0 for random, or the user's port), reads the real port, builds the app with it (the Host and Origin checks need the port), then runs `uvicorn.Server(config).run(sockets=[sock])`. This avoids a race between choosing a port and binding it, and makes "port in use" a clear `OSError` that the CLI turns into a message and exit status 1. The host is not an option, so the server cannot listen elsewhere.

**3. One pure ASGI security middleware, outermost.** In order:
- (a) Host check: 400 unless the host is `127.0.0.1:<port>` or `localhost:<port>`.
- (b) Launch token: a `GET /?token=<t>` with the right token sets the cookie (`icedepot_token`, HttpOnly, SameSite=Strict, Path=/, no Max-Age, so it lasts for the browser session) and redirects with 303 to `/`. Otherwise the cookie must match, or the answer is 403 with a plain text body. Tokens are compared with `secrets.compare_digest`.
- (c) Origin check for non-safe methods.
- (d) Security headers added to every response, including 400 and 403.

A pure ASGI middleware, not FastAPI's `@app.middleware("http")`, also covers static files and error responses and adds no overhead to streaming later. Token: `secrets.token_urlsafe(32)` (256 bits).

**4. The token is never logged.** Uvicorn's access log would print the launch URL with the token. Access logging is off; the CLI prints the launch URL once, to the terminal that started it, which is the point. Safety rule 4 covers AWS secrets; this keeps the same spirit for the session token.

**5. Opening the browser.** After Uvicorn reports it has started, a short daemon thread calls `webbrowser.open(launch_url)`; the thread waits on the server's `started` flag. With `--no-browser` the thread is not created. Tests replace `webbrowser.open`.

**6. Templates and static files inside the package.** `src/icedepot/web/templates/` (Jinja2) and `src/icedepot/web/static/` (one CSS file, written by hand, system font stack). uv_build includes every file under the package directory in the wheel; a test checks the built wheel to make sure. Static files are served by FastAPI's `StaticFiles` behind the same middleware.

**7. Version from package metadata.** `importlib.metadata.version("icedepot")`, so `--version`, the home page and `/healthz` always match `pyproject.toml`.

**8. Tests.**
- FastAPI's `TestClient` (needs `httpx2`, the successor Starlette now asks for; `httpx` gives a deprecation warning) with `base_url="http://127.0.0.1:<port>"` for the middleware and the pages.
- Typer's `CliRunner` for `--version`, `--help` and option parsing, with `uvicorn.Server.run` and `webbrowser.open` replaced by fakes.
- One integration test starts the real server on a random port in a thread and requests the launch URL over loopback, to prove the socket, cookie and redirect work end to end.

**9. Dependencies.** `fastapi`, `uvicorn` (plain, not `[standard]`: no uvloop or httptools needed for one local user, and fewer wheels on Windows), `jinja2`, `typer`. Lower bounds are set to the versions locked today. Each is in section 6 of the spec.

**10. Install from the repository.** Documented commands:
- `uv run icedepot` in a clone;
- `uv tool install /path/to/icedepot` or `uv tool install git+https://github.com/lossingalex/icedepot` (needs Git access to the private repository);
- `uvx --from <same> icedepot` for a one-off run.

## Risks / Trade-offs

- [The browser does not open on a headless or SSH machine] → The URL is always printed, and `--no-browser` exists.
- [A stale tab from an earlier run shows 403] → The 403 page says "Open the link printed by `icedepot` in the terminal", with no IceDepot data.
- [Windows firewall prompts] → Binding to 127.0.0.1 only does not trigger the Windows firewall prompt; CI on Windows runs the integration test after merge.
- [Port 0 behaviour differs by OS] → Binding the socket ourselves and reading `getsockname()` works the same on all three.

## Migration Plan

None: new feature. To roll back, revert the pull request.
