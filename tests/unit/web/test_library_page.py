# SPDX-License-Identifier: Apache-2.0
"""The library page: search, filters, months and years (specs/archive-browsing).

The catalog is a temporary file; no AWS call is made.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import UTC, datetime, timedelta
from html import unescape

import pytest
from fastapi.testclient import TestClient

from icedepot.core import catalog, media, restore
from icedepot.web import library
from tests.browse_fixtures import BUCKET, add, many_rows, sample
from tests.unit.web.test_shell import own


@pytest.fixture
def shas() -> dict[str, str]:
    with catalog.open_catalog() as cat:
        return sample(cat)


def names(html: str) -> list[str]:
    """The files of the grid, in order."""
    return re.findall(r'aria-label="Select ([^"]+)"', html)


def chips(html: str) -> dict[str, str]:
    return dict(re.findall(r'<a class="chip"[^>]*>([^<]+) <span>(\d+)</span>', html))


def test_whole_archive_by_month(authed: TestClient, shas: dict[str, str]) -> None:
    text = authed.get("/library").text
    assert "4 files, 8.0 KB" in text
    assert names(text) == ["clip.mp4", "notes.txt", "IMG_2.jpg", "IMG_1.jpg"]
    assert re.findall(r'<h2 id="m[\d-]+">([^<]+)</h2>\s*<span class="hint">([^<]+)<', text) == [
        ("March 2021", "1 file"),
        ("July 2019", "3 files"),
    ]
    assert '<script src="/static/viewer.js" defer></script>' in text
    assert f'data-clip="/previews/{shas["clip.mp4"]}/clip480"' in text
    assert '<option value="photos-2019">photos-2019</option>' in text
    # Only files with no picture of their own show their name.
    assert re.findall(r'<span class="caption"[^>]*>([^<]+)<', text) == ["notes.txt"]


def test_words_and_type(authed: TestClient, shas: dict[str, str]) -> None:
    text = unescape(own(authed.get("/library?q=samui&type=photo").text))
    assert "2 files, 3.0 KB for <q>samui</q>" in text
    assert shas["Koh Samui/IMG_1.jpg"] in text
    assert shas["clip.mp4"] not in text
    assert 'value="samui"' in text
    assert '<input type="hidden" name="type" value="photo">' in text
    assert "<h2 id=" not in text  # best match first has no months


def test_chips_count_and_link(authed: TestClient, shas: dict[str, str]) -> None:
    text = unescape(authed.get("/library?type=video&collection=photos-2019").text)
    assert chips(text) == {"All": "4", "Photos": "2", "Videos": "1", "Other files": "1"}
    assert '<a class="chip" href="/library?collection=photos-2019&type=photo">Photos' in text
    # The chip that is on takes its filter off again.
    assert '<a class="chip" href="/library?collection=photos-2019" aria-current="true">V' in text


def test_filters(authed: TestClient, shas: dict[str, str]) -> None:
    text = authed.get("/library?min_size=1.5KB&from=2019-07-10&to=2019-12-31").text
    assert "1 file, 2.0 KB" in text
    assert '<details class="more" open>' in text
    assert names(text) == ["IMG_2.jpg"]
    video = authed.get("/library?type=video&collection=photos-2019&sort=oldest").text
    assert names(video) == ["clip.mp4"]
    assert '<option value="oldest" selected>' in video


def test_no_match(authed: TestClient, shas: dict[str, str]) -> None:
    text = authed.get("/library?q=zanzibar").text
    assert "No archived file matches" in text
    assert "data-view" not in text


def test_wrong_value(authed: TestClient, shas: dict[str, str]) -> None:
    response = authed.get("/library?min_size=lots")
    assert response.status_code == 400
    text = unescape(response.text)
    assert "'lots' is not a size" in text
    assert 'name="q"' in text


def test_empty_catalog(authed: TestClient) -> None:
    text = authed.get("/library").text
    assert "Nothing is archived yet" in text
    assert 'name="q"' not in text


def test_pages_and_years(authed: TestClient) -> None:
    with catalog.open_catalog() as cat:
        cat.start_batch("b1", "Pictures/many", "many", bucket=BUCKET)
        many_rows(cat)
        for number in range(250):
            year = 2024 if number < 210 else 2022
            taken = f"{year}-05-01T10:{number // 60:02d}:{number % 60:02d}"
            add(cat, f"IMG_{number:04d}.jpg", captured_at=taken, kind=media.PHOTO)
    first = unescape(authed.get("/library?type=photo").text)
    assert len(names(first)) == 200
    assert 'href="/library?type=photo&page=2">Next page' in first
    assert '<h2 id="m2024-05">May 2024</h2>' in first
    assert "210 files" in first  # the whole month, not only this page's part
    # 2022 starts on the second page.
    assert '<a href="/library?type=photo#y2024">2024</a>' in first
    assert '<a href="/library?type=photo&page=2#y2022">2022</a>' in first
    second = unescape(authed.get("/library?type=photo&page=2").text)
    assert len(names(second)) == 50
    assert 'id="y2022"' in second
    assert 'href="/library?type=photo">Previous page' in second
    oldest = unescape(authed.get("/library?sort=oldest").text)
    assert '<a href="/library?sort=oldest#y2024">2024</a>' in oldest


def test_restored_files_say_so(authed: TestClient, shas: dict[str, str]) -> None:
    ends = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    with catalog.open_read_only() as cat, restore.open_store() as store:
        store.add(cat, BUCKET, [found.id for found in cat.all_objects()][:2])
        keys = [item.key for item in store.open_basket(BUCKET).items]
    assert "Restoring" not in authed.get("/library").text  # only in the basket
    with sqlite3.connect(restore.store_path()) as raw:
        raw.execute("UPDATE baskets SET requested_at = ?, ready_by = ?", (ends, ends))
        raw.execute("UPDATE items SET state = 'requested'")
        raw.execute(
            "UPDATE items SET state = 'ready', expires_at = ? WHERE key = ?", (ends, keys[0])
        )
    text = authed.get("/library").text
    assert '<span class="state ready">Ready</span>' in text
    assert '<span class="state restoring">Restoring</span>' in text
    assert chips(text)["Ready"] == chips(text)["Restoring"] == "1"
    ready = authed.get("/library?state=ready").text
    assert names(ready) == [keys[0].rsplit("/", 1)[-1]]
    assert "to the restore basket</button>" not in ready
    assert len(names(authed.get("/library?state=other").text)) == 4
    folder = authed.get("/browse?collection=photos-2019&path=Koh Samui").text
    assert '<span class="state ' in folder


def test_old_addresses_lead_to_the_library(authed: TestClient, shas: dict[str, str]) -> None:
    def target(url: str) -> str:
        response = authed.get(url)
        assert response.status_code == 301
        return response.headers["location"]

    assert target("/gallery") == target("/timeline") == "/library"
    assert target("/gallery?q=samui&type=photo") == "/library?q=samui&type=photo"
    month = target("/timeline?month=2019-07")
    assert month == "/library?from=2019-07-01&to=2019-07-31&sort=oldest"
    assert names(authed.get(month).text) == ["IMG_1.jpg", "IMG_2.jpg", "notes.txt"]
    assert target("/timeline?month=2020-02") == (
        "/library?from=2020-02-01&to=2020-02-29&sort=oldest"
    )
    assert target("/timeline?month=2019-13") == "/library"
    assert target("/gallery?q=//evil.example") == "/library?q=//evil.example"


def test_month_title() -> None:
    assert library.month_title("2019-07") == "July 2019"
    assert library.month_title("") == "No date"


def test_needs_the_session_and_has_no_inline_script(
    client: TestClient, authed: TestClient, shas: dict[str, str]
) -> None:
    text = own(authed.get("/library?q=samui").text)
    assert re.findall(r"<script(?![^>]*\bsrc=)", text) == []
    assert "https://" not in text
    script = authed.get("/static/selection.js").text
    assert script.startswith("// SPDX-License-Identifier: Apache-2.0")
    assert "http" not in script
    client.cookies.clear()
    assert client.get("/library").status_code == 403
