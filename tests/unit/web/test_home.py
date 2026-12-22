# SPDX-License-Identifier: Apache-2.0
"""The home page and the health endpoint: specs/home-page."""

import re
from importlib.metadata import version

import pytest
from fastapi.testclient import TestClient

from icedepot.core import sign_in
from icedepot.core.auth import SignIn
from icedepot.web.app import create_app
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes
from tests.unit.web.conftest import PORT


def page(provider: fakes.OverviewFactory) -> str:
    settings = ServerSettings(port=PORT)
    client = TestClient(
        create_app(settings, overview=provider), base_url=f"http://127.0.0.1:{PORT}"
    )
    client.cookies.set(TOKEN_COOKIE, settings.token)
    response = client.get("/")
    assert response.status_code == 200
    return response.text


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
    assert "pre-alpha: not ready for real data yet." in text.lower()
    assert 'href="/archive"' in text
    assert "you are not signed in to aws" in text.lower()
    assert 'href="/setup"' in text
    assert "never deletes, moves or trashes your local files" in text


def test_home_page_has_no_script_and_no_external_url(authed: TestClient) -> None:
    text = authed.get("/").text
    assert "<script" not in text.lower()
    assert re.search(r"\son\w+\s*=", text) is None  # no inline event handlers
    for url in re.findall(r'(?:src|href)\s*=\s*"([^"]*)"', text):
        assert url.startswith(("/", "#")), url
        assert not url.startswith("//"), url


def test_css_is_served_and_local_only(authed: TestClient) -> None:
    response = authed.get("/static/icedepot.css")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/css")
    assert "http" not in response.text
    assert "@import" not in response.text


def test_ready_shows_account_bucket_and_health() -> None:
    text = page(fakes.overview(SignIn.READY, fakes.all_ok()))
    assert fakes.ACCOUNT in text
    assert f"icedepot-{fakes.ACCOUNT}-{fakes.REGION}" in text
    assert "Public access is blocked" in text
    assert "Your bucket is healthy." in text


def test_problem_shows_advice_and_no_healthy_line() -> None:
    text = page(fakes.overview(SignIn.READY, fakes.one_problem()))
    assert "Turn on all four Block Public Access settings." in text
    assert "Problem" in text
    assert "Your bucket is healthy." not in text


def test_root_user_gets_a_banner() -> None:
    text = page(fakes.overview(SignIn.ROOT, arn=f"arn:aws:iam::{fakes.ACCOUNT}:root"))
    assert "root user" in text
    assert "never uses the root user" in text


def test_setup_missing_links_to_setup() -> None:
    text = page(fakes.overview(SignIn.SETUP_MISSING))
    assert "setup is not done" in text
    assert 'href="/setup"' in text


def test_offline_says_aws_cannot_be_reached() -> None:
    assert "AWS cannot be reached" in page(fakes.overview(SignIn.OFFLINE))


@pytest.mark.parametrize("state", list(SignIn))
def test_no_secret_on_any_page(state: SignIn) -> None:
    text = page(fakes.overview(state, fakes.one_problem()))
    for word in ("testing", "aws_secret_access_key", "SessionToken", "SecretAccessKey"):
        assert word not in text


def test_not_signed_in_shows_the_sign_in_steps() -> None:
    text = page(fakes.overview(SignIn.NOT_SIGNED_IN))
    assert "aws login" in text
    assert "Sign in for IceDepot" in text


def test_home_page_shows_a_90_day_sign_in() -> None:
    text = page(fakes.overview(SignIn.READY, fakes.all_ok(), duration=sign_in.Duration(7_776_000)))
    assert "sign-in lasts up to 90 days." in text
    assert "SignInDays" not in text


def test_home_page_advises_on_a_short_sign_in() -> None:
    text = page(fakes.overview(SignIn.READY, fakes.all_ok(), duration=sign_in.Duration(None)))
    assert "sign-in lasts up to 12 hours (AWS&#39;s default)." in text
    assert "SignInDays 90" in text
    assert "Your bucket is healthy." in text


def test_home_page_without_a_readable_duration() -> None:
    text = page(fakes.overview(SignIn.READY, fakes.all_ok()))
    assert "sign-in lasts" not in text
