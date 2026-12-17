# SPDX-License-Identifier: Apache-2.0
"""The gallery page: search form, grid and lightbox (specs/archive-browsing, specs/home-page).

The catalog is a temporary file; no AWS call is made.
"""

from __future__ import annotations

import re
from html import unescape

import pytest
from fastapi.testclient import TestClient

from icedepot.core import catalog, media
from tests.browse_fixtures import BUCKET, add, sample


@pytest.fixture
def shas() -> dict[str, str]:
    with catalog.open_catalog() as cat:
        return sample(cat)


def test_whole_archive_newest_first(authed: TestClient, shas: dict[str, str]) -> None:
    response = authed.get("/gallery")
    assert response.status_code == 200
    text = response.text
    assert "4 files found." in text
    names = re.findall(r'<span class="caption">([^<]+)</span>', text)
    assert names == ["clip.mp4", "notes.txt", "IMG_2.jpg", "IMG_1.jpg"]
    assert '<script src="/static/lightbox.js" defer></script>' in text
    assert f'data-clip="/previews/{shas["clip.mp4"]}/clip480"' in text
    assert '<option value="photos-2019">photos-2019</option>' in text


def test_words_and_type(authed: TestClient, shas: dict[str, str]) -> None:
    text = unescape(authed.get("/gallery?q=samui&type=photo").text)
    assert "2 files found." in text
    assert shas["Koh Samui/IMG_1.jpg"] in text
    assert shas["clip.mp4"] not in text
    assert 'value="samui"' in text
    assert re.search(r'value="photo" checked', text)


def test_filters(authed: TestClient, shas: dict[str, str]) -> None:
    text = authed.get("/gallery?min_size=1.5KB&from=2019-07-10&to=2019-12-31").text
    assert "1 file found." in text
    assert shas["Koh Samui/beach/IMG_2.jpg"] in text
    video = authed.get("/gallery?type=video&collection=photos-2019&sort=oldest").text
    assert "1 file found." in video
    assert '<option value="oldest" selected>' in video


def test_no_match(authed: TestClient, shas: dict[str, str]) -> None:
    text = authed.get("/gallery?q=zanzibar").text
    assert "No archived file matches." in text


def test_wrong_value(authed: TestClient, shas: dict[str, str]) -> None:
    response = authed.get("/gallery?min_size=lots")
    assert response.status_code == 400
    text = unescape(response.text)
    assert "'lots' is not a size" in text
    assert 'name="q"' in text


def test_empty_catalog(authed: TestClient) -> None:
    text = authed.get("/gallery").text
    assert "Nothing is archived yet" in text


def test_pages(authed: TestClient) -> None:
    with catalog.open_catalog() as cat:
        cat.start_batch("b1", "Pictures/many", "many", bucket=BUCKET)
        for number in range(250):
            add(cat, f"IMG_{number:04d}.jpg", kind=media.PHOTO, collection="many")
    first = unescape(authed.get("/gallery?type=photo&sort=path").text)
    assert first.count('class="tile') == 200
    assert 'href="/gallery?sort=path&type=photo&page=2">Next page' in first
    second = unescape(authed.get("/gallery?type=photo&sort=path&page=2").text)
    assert second.count('class="tile') == 50
    assert "IMG_0249.jpg" in second


def test_needs_the_session_and_has_no_inline_script(
    client: TestClient, authed: TestClient, shas: dict[str, str]
) -> None:
    text = authed.get("/gallery?q=samui").text
    assert re.findall(r"<script(?![^>]*\bsrc=)", text) == []
    assert "https://" not in text
    client.cookies.clear()
    assert client.get("/gallery").status_code == 403


def test_menu_and_home_link_to_the_gallery(authed: TestClient) -> None:
    assert 'href="/gallery"' in authed.get("/").text
    assert 'href="/gallery"' in authed.get("/timeline").text
