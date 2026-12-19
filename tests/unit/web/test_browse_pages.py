# SPDX-License-Identifier: Apache-2.0
"""Folder view, timeline and lightbox pages (specs/archive-browsing, specs/home-page).

The catalog is a temporary file; no AWS call is made.
"""

from __future__ import annotations

import re
from html import unescape

import pytest
from fastapi.testclient import TestClient

from icedepot.core import catalog
from tests.browse_fixtures import BUCKET, COLLECTION, add, sample


@pytest.fixture
def shas() -> dict[str, str]:
    with catalog.open_catalog() as cat:
        return sample(cat)


def no_aws(monkeypatch: pytest.MonkeyPatch) -> None:
    import boto3

    def fail(*_: object, **__: object) -> None:
        pytest.fail("AWS was reached")

    monkeypatch.setattr(boto3, "client", fail)
    monkeypatch.setattr(boto3.Session, "client", fail)


def test_empty_catalog(authed: TestClient) -> None:
    for path in ("/browse", "/timeline"):
        response = authed.get(path)
        assert response.status_code == 200
        assert "Nothing is archived yet" in response.text
        assert 'href="/archive"' in response.text


def test_collections_page(
    authed: TestClient, shas: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    no_aws(monkeypatch)
    text = authed.get("/browse").text
    assert f'href="/browse?collection={COLLECTION}"' in text
    assert "4 files, 8.0 KB" in text


def test_folder_page(authed: TestClient, shas: dict[str, str]) -> None:
    text = unescape(authed.get(f"/browse?collection={COLLECTION}").text)
    assert 'href="/browse?collection=photos-2019&path=Koh+Samui"' in text
    assert "Koh Samui/" in text
    assert "2 files, 3.0 KB" in text
    clip = shas["clip.mp4"]
    assert f'src="/previews/{clip}/s256"' in text
    assert f'href="/previews/{clip}/poster"' in text
    assert f'data-clip="/previews/{clip}/clip480"' in text
    # A file with no preview stored shows the icon of its type, with its name.
    assert (
        '<span class="placeholder icon" title="No preview stored">'
        '<img src="/static/icons/text.svg" alt="notes.txt" width="64" height="64"></span>'
    ) in text
    assert authed.get("/static/icons/text.svg").headers["content-type"] == "image/svg+xml"
    assert '<script src="/static/lightbox.js" defer></script>' in text


def test_nested_folder_and_parents(authed: TestClient, shas: dict[str, str]) -> None:
    text = unescape(authed.get("/browse?collection=photos-2019&path=Koh+Samui").text)
    photo = shas["Koh Samui/IMG_1.jpg"]
    assert f'href="/previews/{photo}/p1600"' in text
    assert 'href="/browse?collection=photos-2019&path=Koh+Samui%2Fbeach"' in text
    assert 'href="/browse?collection=photos-2019&path="' in text
    assert '<span aria-current="location">Koh Samui</span>' in text
    beach = unescape(authed.get("/browse?collection=photos-2019&path=Koh+Samui/beach").text)
    assert f'href="/previews/{shas["Koh Samui/beach/IMG_2.jpg"]}/s256"' in beach


def test_unknown_folder(authed: TestClient, shas: dict[str, str]) -> None:
    response = authed.get("/browse?collection=photos-2019&path=nowhere")
    assert response.status_code == 404
    assert "No archived file is in photos-2019/nowhere." in response.text


def test_pages(authed: TestClient) -> None:
    with catalog.open_catalog() as cat:
        cat.start_batch("b1", "Pictures/many", "many", bucket=BUCKET)
        for number in range(250):
            add(cat, f"IMG_{number:04d}.jpg", collection="many")
    first = unescape(authed.get("/browse?collection=many").text)
    assert first.count('class="tile') == 200
    assert 'href="/browse?collection=many&path=&page=2">Next page' in first
    assert "Files 1 to 200 of 250" in first
    second = unescape(authed.get("/browse?collection=many&page=2").text)
    assert second.count('class="tile') == 50
    assert 'href="/browse?collection=many&path=&page=1">Previous page' in second
    assert "Next page" not in second


def test_timeline_page(authed: TestClient, shas: dict[str, str]) -> None:
    text = authed.get("/timeline").text
    assert text.index("March 2021") < text.index("July 2019")
    assert 'href="/timeline?month=2019-07"' in text
    assert re.search(r"July 2019</a> <span class=\"hint\">3 files", text)


def test_month_page(authed: TestClient, shas: dict[str, str]) -> None:
    text = authed.get("/timeline?month=2019-07").text
    assert "July 2019" in text
    first = text.index(shas["Koh Samui/IMG_1.jpg"])
    second = text.index(shas["Koh Samui/beach/IMG_2.jpg"])
    assert first < second
    assert "notes.txt" in text
    assert shas["clip.mp4"] not in text


def test_wrong_month(authed: TestClient, shas: dict[str, str]) -> None:
    response = authed.get("/timeline?month=2019-13")
    assert response.status_code == 400
    assert "2019-13" in unescape(response.text)


def test_pages_need_the_session(client: TestClient) -> None:
    for path in ("/browse", "/timeline"):
        assert client.get(path).status_code == 403


def test_pages_have_no_inline_script(authed: TestClient, shas: dict[str, str]) -> None:
    for path in ("/browse", f"/browse?collection={COLLECTION}", "/timeline?month=2019-07"):
        text = authed.get(path).text
        assert re.findall(r"<script(?![^>]*\bsrc=)", text) == []
        assert "http://" not in text.replace("http://127.0.0.1", "")
        assert "https://" not in text


def test_lightbox_script_is_served(authed: TestClient) -> None:
    response = authed.get("/static/lightbox.js")
    assert response.status_code == 200
    script = response.text
    assert script.startswith("// SPDX-License-Identifier: Apache-2.0")
    for word in ("showModal", "ArrowLeft", "ArrowRight", "data-action", "clip"):
        assert word in script
    assert "http" not in script


def test_home_links_to_browse(authed: TestClient) -> None:
    text = authed.get("/").text
    assert 'href="/browse"' in text
    assert 'href="/timeline"' in text


def test_unreadable_catalog_shows_fixed_words(
    authed: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    path = catalog.catalog_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not a database" * 100)
    for url in ("/browse", "/browse?collection=x", "/timeline", "/gallery"):
        response = authed.get(url)
        assert response.status_code == 503, url
        assert "terminal window" in response.text
        assert str(path) not in unescape(response.text)
    assert str(path) in caplog.text


def test_live_photo_is_one_tile(authed: TestClient) -> None:
    from icedepot.core import media

    with catalog.open_catalog() as cat:
        still = add(cat, "day/IMG_9.HEIC", kind=media.PHOTO, variants=(media.GRID, media.P512))
        motion = add(
            cat,
            "day/IMG_9.MOV",
            kind=media.VIDEO,
            duration_s=2.8,
            variants=(media.GRID, media.POSTER, media.CLIP_5S),
        )
    text = unescape(authed.get(f"/browse?collection={COLLECTION}&path=day").text)
    assert f'data-motion="/previews/{motion}/clip480-5s"' in text
    assert f'data-still="/previews/{still}/p512"' in text
    assert '<span class="badge">Live</span>' in text
    assert f'data-still="/previews/{motion}/' not in text
    assert "IMG_9.MOV" not in text
    script = authed.get("/static/lightbox.js").text
    assert "dataset.motion" in script
