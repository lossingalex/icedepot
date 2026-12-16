# SPDX-License-Identifier: Apache-2.0
"""Fixtures for the web app: an app on a fixed fake port, and a client that talks to it."""

import pytest
from fastapi.testclient import TestClient

from icedepot.web.app import create_app
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes

PORT = 50123


@pytest.fixture
def settings() -> ServerSettings:
    return ServerSettings(port=PORT)


@pytest.fixture
def client(settings: ServerSettings) -> TestClient:
    """A client with no cookie, as a browser that never opened the launch URL."""
    return TestClient(
        create_app(settings, overview=fakes.overview()),
        base_url=f"http://127.0.0.1:{PORT}",
        follow_redirects=False,
    )


@pytest.fixture
def authed(client: TestClient, settings: ServerSettings) -> TestClient:
    """A client that opened the launch URL and so holds the token cookie."""
    client.cookies.set(TOKEN_COOKIE, settings.token)
    return client
