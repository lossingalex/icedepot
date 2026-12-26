# SPDX-License-Identifier: Apache-2.0
"""The help of the pages and the first steps of a new user: specs/in-app-help."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from icedepot.core import catalog
from icedepot.core.auth import SignIn
from icedepot.core.readme import PROJECT_URL
from icedepot.web import getting_started, guide
from icedepot.web.app import create_app
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes
from tests.browse_fixtures import sample
from tests.unit.web.conftest import PORT
from tests.unit.web.test_shell import PAGES, STATIC, words

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def files() -> None:
    with catalog.open_catalog() as cat:
        sample(cat)


# --- the panel ------------------------------------------------------------------------------


def panel(html: str) -> str:
    (found,) = re.findall(r'<aside class="help".*?</aside>', html, re.DOTALL)
    return str(found)


@pytest.mark.parametrize("path", (*PAGES, "/no-such-page"))
def test_every_page_has_its_help_without_a_script(
    authed: TestClient, files: None, path: str
) -> None:
    html = authed.get(path, headers={"Accept": "text/html"}).text
    # The browser itself opens and closes the panel: also with the keyboard, and without scripts.
    assert html.count('popovertarget="help"') == 2  # the Help button and the panel's own Close
    help_text = panel(html)
    assert ' id="help" popover role="dialog" aria-labelledby="help-title"' in help_text
    assert 'popovertargetaction="hide" autofocus' in help_text
    assert "<script" not in help_text
    topic = guide.topic_of(path.partition("?")[0])
    assert f'<h2 id="help-title">{topic.title}</h2>' in help_text
    assert f'<a class="button secondary" href="{topic.link}" target="_blank" ' in help_text
    # The menu leads to the whole guide.
    assert f'href="{guide.GUIDE_URL}/README.md" target="_blank" rel="noopener noreferrer"' in html
    ids = re.findall(r'\sid="([^"]+)"', html)
    assert len(ids) == len(set(ids))
    # Each explained word has its explanation on the page, once.
    asked = re.findall(r'popovertarget="(word-[^"]+)"', html)
    assert all(ids.count(word) == 1 for word in asked)


@pytest.mark.parametrize(
    ("path", "topic"),
    [
        ("/", "overview"),
        ("/about", "overview"),
        ("/libraryx", "overview"),
        ("/library", "library"),
        ("/browse", "folders"),
        ("/move/new", "folders"),
        ("/archive", "archive"),
        ("/archive/browse", "archive"),
        ("/archive/run", "run"),
        ("/archive/running", "archive"),
        ("/restore/20261201T100000Z-abcdef", "restore"),
        ("/delete/path", "delete"),
        ("/sign-in/run", "sign-in"),
        ("/settings", "settings"),
    ],
)
def test_topic_of(path: str, topic: str) -> None:
    assert guide.topic_of(path) is guide.TOPICS[topic]


def anchors(page: Path) -> set[str]:
    """The addresses GitHub gives to the headings of a page."""
    titles = re.findall(r"^#+ (.+)$", page.read_text(encoding="utf-8"), re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-") for title in titles}


@pytest.mark.parametrize("name", guide.TOPICS)
def test_the_guide_has_what_the_help_leads_to(name: str) -> None:
    topic = guide.TOPICS[name]
    assert topic.link.startswith(f"{PROJECT_URL}/blob/main/docs/guide/")
    page, _, anchor = topic.page.partition("#")
    assert anchor in anchors(ROOT / "docs" / "guide" / page)


@pytest.mark.parametrize("link", [guide.UPDATE_SETUP, guide.USER_NAME_CHANGED])
def test_the_guide_has_the_steps_of_an_update(link: str) -> None:
    page, _, anchor = link.removeprefix(f"{guide.GUIDE_URL}/").partition("#")
    assert anchor in anchors(ROOT / "docs" / "guide" / page)


@pytest.mark.parametrize("name", guide.TOPICS)
def test_help_is_short_and_has_a_picture(name: str) -> None:
    topic = guide.TOPICS[name]
    assert len(topic.steps) == len(topic.way) == 3
    sprite = (STATIC / "icons.svg").read_text(encoding="utf-8")
    assert all(f'<symbol id="{icon}"' in sprite for icon, _ in topic.way)
    text = " ".join((topic.lede, *topic.steps, *topic.notes))
    assert len(re.sub(r"<[^>]+>", "", text).split()) <= 90


def test_an_explained_word() -> None:
    html = guide.ask("bucket")
    assert '<button type="button" class="ask" popovertarget="word-bucket"' in html
    assert 'aria-label="What is Bucket?"' in html
    assert '<span class="tip" id="word-bucket" popover><strong>Bucket</strong>' in html


# --- the first steps ------------------------------------------------------------------------


def browser(state: SignIn = SignIn.READY) -> TestClient:
    settings = ServerSettings(port=PORT)
    client = TestClient(
        create_app(settings, overview=fakes.overview(state, fakes.all_ok())),
        base_url=f"http://127.0.0.1:{PORT}",
    )
    client.cookies.set(TOKEN_COOKIE, settings.token)
    client.csrf = csrf_token(settings.token)  # type: ignore[attr-defined]
    return client


def done(client: TestClient) -> str:
    found = re.findall(r"Getting started (\d of \d) done", words(client.get("/").text))
    return found[0] if found else ""


def test_the_first_steps_tick_themselves_off() -> None:
    client = browser()
    assert done(client) == "1 of 4"  # signed in, with a bucket
    assert "Take a few photos to try it." in client.get("/").text
    # Looking at empty pages is not a step.
    client.get("/browse")
    client.get("/restore")
    assert done(client) == "1 of 4"
    with catalog.open_catalog() as cat:
        sample(cat)
    assert done(client) == "2 of 4"
    client.get("/browse")
    assert done(client) == "3 of 4"
    client.get("/restore")
    # All done: the list is gone, and the numbers of the archive are there.
    text = words(client.get("/").text)
    assert "Getting started" not in text and "In Deep Archive" in text


def test_the_first_step_when_nothing_is_set_up() -> None:
    client = browser(SignIn.SETUP_MISSING)
    html = client.get("/").text
    assert done(client) == "0 of 4"
    assert '<a class="button" href="/setup">' in html
    assert html.count('<li class="now">') == 1


def test_hide_the_first_steps() -> None:
    client = browser()
    refused = client.post("/first-steps/hide", data={"csrf": "wrong"}, follow_redirects=False)
    assert refused.status_code == 403
    assert done(client) == "1 of 4"
    form = {"csrf": client.csrf}  # type: ignore[attr-defined]
    answer = client.post("/first-steps/hide", data=form, follow_redirects=False)
    assert answer.status_code == 303 and answer.headers["location"] == "/"
    kept = answer.headers["set-cookie"].lower()
    assert "httponly" in kept and "samesite=strict" in kept
    text = words(client.get("/").text)
    assert "Getting started" not in text
    assert "Nothing archived yet" in text and "Archive a folder" in text


def test_a_strange_cookie_changes_nothing() -> None:
    client = browser()
    client.cookies.set(getting_started.COOKIE, "x.<b>.folders..")
    assert done(client) == "1 of 4"
    assert "<b>" not in client.get("/").text
    client.get("/restore")
    assert client.cookies.get(getting_started.COOKIE, domain="127.0.0.1") != "x.<b>.folders.."


# --- shorter texts keep the warnings where the person decides ---------------------------------


def test_warnings_stay_on_the_pages(authed: TestClient, files: None) -> None:
    def said(path: str) -> str:
        return words(authed.get(path).text)  # without the help and the explained words

    assert "tells you which files are safe to delete" in said("/")
    assert "This cannot be undone" in said("/delete?id=1")
    assert "Anyone with the link" in said("/share?id=1")
    assert "Your files in Deep Archive don" in said("/browse")
