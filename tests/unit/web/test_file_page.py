# SPDX-License-Identifier: Apache-2.0
"""The page of one file and the parts the viewer asks for (specs/archive-browsing).

The catalog and the restore records are temporary files; no AWS call is made.
"""

from __future__ import annotations

import dataclasses
import re
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from html import escape, unescape

import pytest
from fastapi.testclient import TestClient

from icedepot.core import browse, catalog, media, restore
from icedepot.web import file as file_page
from icedepot.web import shown
from icedepot.web.security import csrf_token
from icedepot.web.settings import ServerSettings
from tests.browse_fixtures import BUCKET, COLLECTION, OTHER_BUCKET, add
from tests.unit.web.test_shell import own

PART = {"HX-Request": "true"}


def words(html: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", own(html)))).strip()


def object_id(rel_path: str) -> int:
    with catalog.open_read_only() as cat:
        found = cat.object_by_key(f"data/{COLLECTION}/{rel_path}", BUCKET)
        assert found is not None
        return found.id


def reference(number: int) -> str:
    with catalog.open_read_only() as cat:
        found = cat.object_by_id(number)
    assert found is not None
    return shown.reference(dataclasses.replace(found, bucket=None))


@pytest.fixture
def photo() -> int:
    with catalog.open_catalog() as cat:
        cat.start_batch("b1", "/photos", COLLECTION, bucket=BUCKET)
        add(cat, "Koh Samui/IMG_1.jpg", size=2_500_000, variants=(media.GRID, media.P512))
        found = cat.object_by_key(f"data/{COLLECTION}/Koh Samui/IMG_1.jpg", BUCKET)
        assert found is not None
        cat.set_media(
            found.id,
            media.Media(
                kind=media.PHOTO,
                captured_at="2019-07-02T14:32:00",
                camera="Test Camera",
                width=4032,
                height=3024,
            ),
        )
        for number in range(7):
            cat.add_alias(found.id, "phone", f"copy {number}.jpg")
    with sqlite3.connect(catalog.catalog_path()) as db:
        db.execute("UPDATE objects SET batch_id = 'b1'")
    return found.id


def restore_it(number: int, state: str, ends: datetime) -> None:
    with catalog.open_read_only() as cat, restore.open_store() as store:
        store.add(cat, BUCKET, [number])
    with sqlite3.connect(restore.store_path()) as db:
        db.execute(
            "UPDATE baskets SET requested_at = ?, ready_by = ?",
            (datetime.now(UTC).isoformat(), ends.isoformat()),
        )
        db.execute("UPDATE items SET state = ?, expires_at = ?", (state, ends.isoformat()))


def test_page_of_a_photo(authed: TestClient, photo: int) -> None:
    html = unescape(authed.get(f"/file?id={photo}").text)
    assert re.findall(r"<h1>([^<]+)</h1>", html) == ["IMG_1.jpg"]
    assert re.search(r'<img src="/previews/[0-9a-f]{64}/p512" alt="IMG_1.jpg">', html)
    text = words(html)
    assert "Taken Tue 2 Jul 2019, 14:32" in text
    assert "Camera Test Camera" in text
    assert "Size 2.5 MB, 4032 \u00d7 3024" in text
    assert 'href="/browse?collection=photos-2019&path=Koh+Samui"' in html
    assert "phone/copy 4.jpg" in text and "phone/copy 5.jpg" not in text
    assert "and 2 other places" in text
    assert "Archived today" in text
    assert "Add to restore basket" in text
    # The page itself needs no script.
    assert "<script" not in html


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="no time zone change on Windows")
@pytest.mark.parametrize("zone", ["America/New_York", "UTC", "Asia/Bangkok"])
def test_the_date_of_a_file_is_the_local_one(
    authed: TestClient, monkeypatch: pytest.MonkeyPatch, zone: str
) -> None:
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    try:
        with catalog.open_catalog() as cat:
            cat.start_batch("b1", "/files", COLLECTION, bucket=BUCKET)
            add(cat, "notes.txt", mtime="2019-07-02T12:00:00")
        text = words(authed.get(f"/file?id={object_id('notes.txt')}").text)
    finally:
        monkeypatch.undo()
        time.tzset()
    assert "Date Tue 2 Jul 2019" in text


def test_part_for_the_viewer(authed: TestClient, photo: int) -> None:
    html = authed.get(f"/file?id={photo}", headers=PART).text
    assert "<html" not in html and "<h1" not in html
    assert '<h2 class="file-name">IMG_1.jpg</h2>' in html
    assert f'name="file" value="{escape(reference(photo))}"' in html


def test_add_to_the_basket_from_the_viewer(
    authed: TestClient, settings: ServerSettings, photo: int
) -> None:
    data = {"csrf": csrf_token(settings.token), "file": reference(photo)}
    refused = authed.post("/restore/add", data={**data, "csrf": "wrong"}, headers=PART)
    assert refused.status_code == 403
    added = authed.post("/restore/add", data=data, headers=PART)
    assert added.status_code == 200
    assert words(added.text) == "In the restore basket. See the basket"
    text = own(authed.get(f"/file?id={photo}").text)
    assert "In the restore basket." in text
    assert "Add to restore basket" not in text
    # Without the script, the form brings back to the page of the file.
    back = authed.post("/restore/add", data={**data, "back": f"/file?id={photo}"})
    assert back.status_code == 303
    assert back.headers["location"].startswith(f"/file?id={photo}&added=")


def test_state_of_the_restore(authed: TestClient, photo: int) -> None:
    ends = datetime.now(UTC) + timedelta(days=2)
    restore_it(photo, restore.REQUESTED, ends)
    text = words(authed.get(f"/file?id={photo}").text)
    assert "Restoring ready by" in text
    assert "See the restore" in text and "Add to restore basket" not in text
    with sqlite3.connect(restore.store_path()) as db:
        db.execute("UPDATE items SET state = ?", (restore.READY,))
    text = words(authed.get(f"/file?id={photo}").text)
    assert "Ready to download until" in text
    assert "Go to the download" in text


def test_video_live_photo_and_file_without_preview(authed: TestClient) -> None:
    with catalog.open_catalog() as cat:
        cat.start_batch("b1", "/photos", COLLECTION, bucket=BUCKET)
        clip = add(
            cat,
            "film.mp4",
            kind=media.VIDEO,
            duration_s=125.4,
            variants=(media.GRID, media.POSTER, media.CLIP_5S),
        )
        still = add(cat, "IMG_9.HEIC", kind=media.PHOTO, variants=(media.GRID, media.P512))
        motion = add(
            cat,
            "IMG_9.MOV",
            kind=media.VIDEO,
            duration_s=2.8,
            variants=(media.POSTER, "clip480-5s"),
        )
        add(cat, "notes.txt")
    film = authed.get(f"/file?id={object_id('film.mp4')}").text
    assert f'poster="/previews/{clip}/poster" src="/previews/{clip}/clip480-5s"' in film
    assert "Length 2:05" in words(film)
    live = authed.get(f"/file?id={object_id('IMG_9.HEIC')}").text
    assert f'poster="/previews/{still}/p512" src="/previews/{motion}/clip480-5s"' in live
    assert "Live Photo with its video" in words(live)
    # The video of a Live Photo has no tile, but its address works.
    assert "IMG_9.MOV" in authed.get(f"/file?id={object_id('IMG_9.MOV')}").text
    notes = authed.get(f"/file?id={object_id('notes.txt')}").text
    assert "No preview is stored for this file." in notes
    assert "/static/icons/text.svg" in notes


def test_only_verified_files_of_the_bucket(authed: TestClient) -> None:
    with catalog.open_catalog() as cat:
        add(cat, "missing.jpg", status=catalog.STATUS_MISSING)
        add(cat, "other.jpg", bucket=OTHER_BUCKET)
        cat.start_batch("b1", "/photos", COLLECTION, bucket=BUCKET)
        ids = [found.id for found in cat.all_objects()]
        with pytest.raises(browse.NotFound):
            browse.details(cat, BUCKET, ids[0])
    for value in [*map(str, ids), "", "abc", "999"]:
        response = authed.get(f"/file?id={value}")
        assert response.status_code == 404
        assert file_page.NO_FILE in response.text


def test_unreadable_records(
    authed: TestClient, photo: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    restore.store_path().parent.mkdir(parents=True, exist_ok=True)
    restore.store_path().write_bytes(b"not a database" * 100)
    assert "Add to restore basket" in authed.get(f"/file?id={photo}").text
    catalog.catalog_path().write_bytes(b"not a database" * 100)
    response = authed.get(f"/file?id={photo}")
    assert response.status_code == 503
    assert "terminal window" in response.text


@pytest.mark.parametrize(
    ("seconds", "text"), [(None, ""), (4.6, "0:05"), (725, "12:05"), (3723, "1:02:03")]
)
def test_length(seconds: float | None, text: str) -> None:
    assert file_page.length(seconds) == text


def test_copy_script(authed: TestClient) -> None:
    script = authed.get("/static/copy.js").text
    assert script.startswith("// SPDX-License-Identifier: Apache-2.0")
    assert "http" not in script
