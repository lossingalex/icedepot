# SPDX-License-Identifier: Apache-2.0
"""The About page (specs/about-page): ``/about``. The notice on warranty, where to give feedback,
and the version. Only text and links: it needs no answer from AWS, and loads nothing
from GitHub.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from icedepot.core.readme import PROJECT_URL


def add_about_routes(app: FastAPI, templates: Jinja2Templates) -> None:
    @app.get("/about", response_class=HTMLResponse)
    def about(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request, "about.html", {"project": PROJECT_URL})
