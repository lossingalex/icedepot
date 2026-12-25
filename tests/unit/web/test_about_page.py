# SPDX-License-Identifier: Apache-2.0
"""The About page and the ways to it: specs/about-page."""

from __future__ import annotations

import re
import tomllib
from importlib.metadata import version
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from icedepot.core import auth, status
from icedepot.core.readme import PROJECT_URL
from icedepot.web.settings import TOKEN_COOKIE
from tests import fakes
from tests.unit.web.test_shell import browser, words

ROOT = Path(__file__).parents[3]


def no_aws() -> status.Overview:
    raise AssertionError("The About page asked AWS")


def test_the_notice_follows_the_license() -> None:
    text = words(browser(no_aws).get("/about").text)
    assert "at your own risk" in text
    assert (
        "IceDepot is made with care, and we do our best to test it with the time and equipment we "
        "have. We try it by hand mainly on a Mac. On Windows and Linux we rely on automated "
        "tests, so some problems may slip through. Please try it with a few files first."
    ) in text
    assert "It comes without a warranty of any kind." in text
    assert (
        "IceDepot comes as is, under the Apache 2.0 license. We are not responsible if something "
        "goes wrong. That includes lost or damaged files, a wrong click, and costs on your AWS "
        "bill."
    ) in text
    assert "sections 7 and 8 of the Apache License 2.0" in text
    assert "the license is what counts" in text
    assert "Keep another copy of what you cannot replace" in text
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "7. Disclaimer of Warranty." in license_text
    assert "8. Limitation of Liability." in license_text


def test_feedback_version_and_no_affiliation() -> None:
    html = browser(no_aws).get("/about").text
    text = words(html)
    for path, label in (
        ("/blob/main/CHANGELOG.md", "what changed"),
        ("/blob/main/LICENSE", "Apache License 2.0"),
        ("", "lossingalex/icedepot"),
        ("/blob/main/NOTICE", "Fonts, icons and packages"),
    ):
        link = rf'<dd>[^<]*<a href="{re.escape(PROJECT_URL + path)}"[^>]*>{re.escape(label)}</a>'
        assert re.search(link, html), label
    assert f'href="{PROJECT_URL}/issues/new/choose"' in html
    assert f'href="{PROJECT_URL}/security/advisories/new"' in html
    assert "everyone can read what you write there" in text
    assert version("icedepot") in text
    assert "Pre-alpha: not ready for real data yet" in text
    assert "not affiliated with or endorsed by Amazon Web Services" in text


def test_links_lead_to_the_project_and_open_in_a_new_tab() -> None:
    html = browser(no_aws).get("/about").text
    links = re.findall(r'<a [^>]*href="https?://[^>]*>', html)
    assert links
    for link in links:
        assert f'href="{PROJECT_URL}' in link
        assert 'target="_blank" rel="noopener noreferrer"' in link
    # Files of the repository that the page links to exist.
    for name in re.findall(rf'{re.escape(PROJECT_URL)}/blob/main/([^"]+)"', html):
        assert (ROOT / name.partition("#")[0]).is_file(), name
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["urls"]["Source"] == PROJECT_URL
    # Nothing of the page comes from another site.
    assert re.search(r'(?:src|action)="https?://', html) is None


def test_the_menu_of_every_page_leads_to_it(authed: TestClient) -> None:
    link = f">About IceDepot {version('icedepot')}</a>"
    assert f'<a href="/about"{link}' in authed.get("/library").text
    assert f'<a href="/about" aria-current="page"{link}' in authed.get("/about").text


@pytest.mark.parametrize("state", [auth.SignIn.READY, auth.SignIn.SETUP_MISSING])
def test_the_overview_says_it_when_nothing_is_archived(state: auth.SignIn) -> None:
    client = browser(fakes.overview(state))
    html = client.get("/").text
    assert "Getting started" in html
    content = html[html.index('<main id="content"') :]
    assert "without warranty" in content
    assert '<a href="/about">About IceDepot</a>' in content


def test_the_page_needs_the_session() -> None:
    client = browser(no_aws)
    client.cookies.delete(TOKEN_COOKIE)
    assert client.get("/about").status_code == 403
