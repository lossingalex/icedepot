# SPDX-License-Identifier: Apache-2.0
"""The FastAPI app for the local web interface."""

from importlib.metadata import version
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from icedepot.web.security import SecurityMiddleware
from icedepot.web.settings import ServerSettings

HERE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=HERE / "templates")


def app_version() -> str:
    return version("icedepot")


def create_app(settings: ServerSettings) -> FastAPI:
    """Build the app for one run of the server. No global state: tests make their own."""
    app = FastAPI(title="IceDepot", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request, "home.html", {"version": app_version()})

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": app_version()}

    app.add_middleware(SecurityMiddleware, settings=settings)
    return app
