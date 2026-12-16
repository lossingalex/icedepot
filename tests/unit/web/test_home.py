# SPDX-License-Identifier: Apache-2.0
"""The home page and the health endpoint: specs/home-page."""

import re
from importlib.metadata import version

from fastapi.testclient import TestClient


def test_healthz(authed: TestClient) -> None:
    response = authed.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": version("icedepot")}


def test_home_page_content(authed: TestClient) -> None:
    response = authed.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    text = response.text
    assert "<title>IceDepot</title>" in text
    assert version("icedepot") in text
    assert "pre-alpha: not connected to aws yet" in text.lower()
    assert "never deletes, moves or trashes your local files" in text


def test_home_page_has_no_script_and_no_external_url(authed: TestClient) -> None:
    text = authed.get("/").text
    assert "<script" not in text.lower()
    assert re.search(r"\son\w+\s*=", text) is None  # no inline event handlers
    for url in re.findall(r'(?:src|href)\s*=\s*"([^"]*)"', text):
        assert url.startswith("/"), url
        assert not url.startswith("//"), url


def test_css_is_served_and_local_only(authed: TestClient) -> None:
    response = authed.get("/static/icedepot.css")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/css")
    assert "http" not in response.text
    assert "@import" not in response.text
