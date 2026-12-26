# SPDX-License-Identifier: Apache-2.0
"""The restore pages and the add buttons of the browse pages: specs/restore-requests and
specs/archive-browsing. A temporary catalog and moto only."""

from __future__ import annotations

import dataclasses
import re
import sqlite3
import sys
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from html import unescape
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from icedepot.core import auth, catalog, media, restore, status
from icedepot.web import restore as restore_pages
from icedepot.web import shown
from icedepot.web.app import create_app
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import browse_fixtures as bf
from tests import fakes
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, make_bucket
from tests.unit.web.conftest import PORT
from tests.unit.web.test_shell import own

KEYS = ("data/trip/a.jpg", "data/trip/day 2/b.jpg", "data/trip/day 2/c.mov")


@pytest.fixture(autouse=True)
def archived() -> None:
    with catalog.open_catalog() as cat:
        cat.start_batch("b1", "Pictures", "trip", bucket=BUCKET)
        bf.add(
            cat,
            "a.jpg",
            collection="trip",
            bucket=BUCKET,
            size=100,
            captured_at="2019-07-02T10:00:00",
            kind=media.PHOTO,
            variants=(media.GRID,),
        )
        bf.add(
            cat,
            "day 2/b.jpg",
            collection="trip",
            bucket=BUCKET,
            size=200,
            captured_at="2019-07-03T10:00:00",
            kind=media.PHOTO,
        )
        bf.add(
            cat,
            "day 2/c.mov",
            collection="trip",
            bucket=BUCKET,
            size=300,
            captured_at="2019-08-01T10:00:00",
            kind=media.VIDEO,
        )


@pytest.fixture
def session() -> Iterator[boto3.Session]:
    with mock_aws():
        boto_session = boto3.Session(region_name=REGION)
        s3 = boto_session.client("s3")
        make_bucket(s3)
        for key in KEYS:
            s3.put_object(Bucket=BUCKET, Key=key, Body=b"x", StorageClass="DEEP_ARCHIVE")
        yield boto_session


class Page:
    def __init__(
        self, overview: Callable[[], status.Overview] | None = None, system: str = sys.platform
    ) -> None:
        self.settings = ServerSettings(port=PORT)
        self.client = TestClient(
            create_app(self.settings, overview=overview or fakes.overview(), system=system),
            base_url=f"http://127.0.0.1:{PORT}",
            follow_redirects=False,
        )
        self.client.cookies.set(TOKEN_COOKIE, self.settings.token)
        self.csrf = csrf_token(self.settings.token)

    def post(self, url: str, data: dict[str, Any]) -> Any:
        return self.client.post(url, data={"csrf": self.csrf, **data})


def signed_in(session: boto3.Session) -> Callable[[], status.Overview]:
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot")
    connection = auth.Connection(auth.SignIn.READY, REGION, identity, session=session)
    overview = status.Overview(connection, fakes.all_ok())
    return lambda: overview


def object_id(key: str) -> int:
    with catalog.open_read_only() as cat:
        found = cat.object_by_key(key, BUCKET)
    assert found is not None
    return found.id


def reference(key: str) -> str:
    """What the tick box and the button of a file put in the form."""
    with catalog.open_read_only() as cat:
        found = cat.object_by_key(key, BUCKET)
    assert found is not None
    return shown.reference(dataclasses.replace(found, bucket=None))


def basket_keys() -> list[str]:
    with restore.open_store() as store:
        return [item.key for item in store.open_basket(BUCKET).items]


def test_grid_offers_tick_boxes_and_add_buttons() -> None:
    page = Page()
    html = unescape(page.client.get("/library?type=photo&type=video").text)
    assert f'name="file" value="{reference(KEYS[0])}" form="restore-pick"' in html
    assert 'action="/restore/add" id="restore-pick"' in html
    assert "Add all 3 to the restore basket" in html
    folder = unescape(page.client.get("/browse?collection=trip&path=day 2").text)
    assert "Add the whole folder (2) to the restore basket" in folder
    month = unescape(page.client.get("/library?from=2019-07-01&to=2019-07-31").text)
    assert "Add all 2 to the restore basket" in month
    assert "to the restore basket" not in page.client.get("/library").text
    assert '<a href="/restore"' in page.client.get("/").text


def test_add_ticked_files_and_come_back() -> None:
    page = Page()
    response = page.post(
        "/restore/add",
        {"file": [reference(KEYS[0]), "x"], "back": "/library?q=a&added=9"},
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/library?q=a&added=1"
    assert basket_keys() == [KEYS[0]]
    html = page.client.get("/library?q=a&added=1").text
    assert "1 file added to the restore basket." in html


def test_add_folders_and_a_file_together(monkeypatch: pytest.MonkeyPatch) -> None:
    with catalog.open_catalog() as cat:
        for path in (" spaced /1.txt", " spaced /2.txt", "Alps/3.txt"):
            bf.add(cat, path, collection="more", bucket=BUCKET)
    page = Page()
    fields = {
        "folder": ["more/ spaced ", "more/Alps", "nowhere"],
        "file": [reference(KEYS[0]), reference("data/more/Alps/3.txt")],
        "back": "/browse?collection=more&left_out=7",
    }
    response = page.post("/restore/add", fields)
    assert response.headers["location"] == "/browse?collection=more&added=4"
    assert set(basket_keys()) == {
        KEYS[0],
        *(f"data/more/{path}" for path in (" spaced /1.txt", " spaced /2.txt", "Alps/3.txt")),
    }
    page.post("/restore/clear", {})
    monkeypatch.setattr(restore, "MAX_FILES", 3)
    response = page.post("/restore/add", fields)
    assert response.headers["location"] == "/browse?collection=more&added=3&left_out=1"
    for address in (response.headers["location"], "/restore?added=3&left_out=1"):
        text = re.sub(r"<[^>]+>", "", page.client.get(address).text)
        assert "3 files added to the restore basket. 1 file did not fit:" in text
        assert "a basket holds up to 1,000 files" in text
    assert "left_out" not in page.client.get(response.headers["location"]).text


@pytest.mark.parametrize(
    "fields",
    [
        {"folder": ["trip"]},
        {"scope": "folder", "collection": "trip"},
        {"scope": "search", "collection": "trip"},
    ],
)
def test_the_rest_comes_with_the_next_basket(
    fields: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Adding the same again after the request takes what did not fit the first time."""
    monkeypatch.setattr(restore, "MAX_FILES", 2)
    page = Page()
    back = {"back": "/browse?collection=trip&underway=8"}
    first = page.post("/restore/add", {**fields, **back}).headers["location"]
    assert first == "/browse?collection=trip&added=2&left_out=1"
    assert "add the same folder or search again" in page.client.get(first).text
    asked = basket_keys()
    with restore.open_store() as store:
        basket = store.open_basket(BUCKET)
        later = (datetime.now(UTC) + timedelta(hours=48)).isoformat()
        with store._db as raw:
            raw.execute(
                "UPDATE baskets SET requested_at = ?, ready_by = ?, days = 7", (later, later)
            )
            raw.execute("UPDATE items SET state = 'requested'")
        assert store.open_basket(BUCKET).id != basket.id
    second = page.post("/restore/add", {**fields, **back}).headers["location"]
    assert second == "/browse?collection=trip&added=1&underway=2"
    assert sorted([*asked, *basket_keys()]) == sorted(KEYS)
    for address in (second, "/restore?added=1&underway=2"):
        text = page.client.get(address).text
        assert "2 files are already being restored or ready to download." in text
    page.post("/restore/add", {"file": reference(asked[0])})  # chosen by hand
    assert asked[0] in basket_keys()


def test_add_a_whole_folder_with_a_space_at_its_end() -> None:
    with catalog.open_catalog() as cat:
        bf.add(cat, " spaced /1.txt", collection="more", bucket=BUCKET)
    fields = {"scope": "folder", "collection": "more", "path": " spaced "}
    assert Page().post("/restore/add", fields).headers["location"].endswith("added=1")


def test_ticked_files_stay_the_same_after_a_sync() -> None:
    """A sync while the page is open gives the ids of the ticked files to other files."""
    page = Page()
    ticked = reference(KEYS[0])
    with catalog.open_catalog() as cat:
        ids = [object_id(key) for key in KEYS[:2]]
        with bf.swapped_ids(cat, BUCKET, *ids) as other:
            cat.replace_bucket(other, BUCKET)
    assert object_id(KEYS[1]) == ids[0]
    page.post("/restore/add", {"file": ticked})
    assert basket_keys() == [KEYS[0]]


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"scope": "folder", "collection": "trip", "path": "day 2"}, list(KEYS[1:])),
        ({"scope": "search", "from": "2019-07-01", "to": "2019-07-31"}, list(KEYS[:2])),
        ({"scope": "search", "q": "", "type": "video"}, [KEYS[2]]),
    ],
)
def test_add_a_whole_scope(fields: dict[str, str], expected: list[str]) -> None:
    page = Page()
    response = page.post("/restore/add", {**fields, "back": "/browse"})
    assert response.status_code == 303
    assert basket_keys() == expected


def test_add_refuses_a_bad_search_and_a_missing_token() -> None:
    page = Page()
    response = page.post("/restore/add", {"scope": "search", "from": "2019-13-01"})
    assert response.status_code == 400
    refused = page.client.post("/restore/add", data={"file": reference(KEYS[0])})
    assert refused.status_code == 403
    assert basket_keys() == []


@pytest.mark.parametrize(
    "back", ["https://example.com/x", "//example.com", "gallery", "/\\example.com", ""]
)
def test_back_never_leaves_the_site(back: str) -> None:
    assert restore_pages.local_url(back) == "/restore"


def test_basket_page_estimate_remove_and_clear() -> None:
    page = Page()
    page.post("/restore/add", {"scope": "folder", "collection": "trip", "back": "/restore"})
    html = unescape(own(page.client.get("/restore?days=3").text))
    assert "3 files, 600 bytes" in html
    prices = re.findall(r'<h3[^>]*>(\w+) </h3>.*?<p class="price">([^<]+)</p>', html, re.DOTALL)
    assert prices == [("Bulk", "under $0.01"), ("Standard", "under $0.01")]
    # Each speed has its own button, which names the price.
    buttons = re.findall(r'name="tier" value="(\w+)">([^<]+)</button>', html)
    assert buttons == [
        ("Bulk", "Request restore for under $0.01"),
        ("Standard", "Request restore for under $0.01"),
    ]
    assert 'href="/restore?days=2"' in html and 'href="/restore?days=4"' in html
    assert re.search(r'<img class="thumb" src="/previews/[0-9a-f]{64}/s256"', html)
    assert "Rates of us-east-1" in html
    assert re.search(r'name="days" value="3"', html)
    assert page.client.get("/restore?days=99").status_code == 400
    page.post("/restore/remove", {"key": KEYS[0]})
    assert basket_keys() == list(KEYS[1:])
    page.post("/restore/clear", {})
    assert basket_keys() == []
    assert "The basket is empty." in page.client.get("/restore").text


def seen(page: Page) -> str:
    """What the page's form says about the basket whose price it shows."""
    found = re.search(r'name="seen" value="([0-9a-f]+)"', page.client.get("/restore").text)
    assert found is not None
    return found[1]


def test_request_needs_a_sign_in() -> None:
    page = Page(fakes.overview(auth.SignIn.NOT_SIGNED_IN))
    page.post("/restore/add", {"scope": "folder", "collection": "trip"})
    response = page.post("/restore/request", {"tier": "Bulk", "days": "7", "seen": seen(page)})
    assert response.status_code == 409
    assert "Sign in first" in response.text
    with restore.open_store() as store:
        assert store.requested() == []


def test_request_only_what_the_price_was_for(session: boto3.Session) -> None:
    """Files added in another tab after the price was shown are not requested unseen."""
    page = Page(signed_in(session))
    page.post("/restore/add", {"file": reference(KEYS[0])})
    before = seen(page)
    page.post("/restore/add", {"file": reference(KEYS[1])})
    for stale in ({"seen": before}, {}):
        response = page.post("/restore/request", {"tier": "Bulk", "days": "7", **stale})
        assert response.status_code == 409
        assert "Nothing was requested: the basket changed" in response.text
    with restore.open_store() as store:
        assert store.requested() == []


def test_no_rates_for_the_region(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(restore, "estimate", lambda *_: None)
    page = Page()
    page.post("/restore/add", {"scope": "folder", "collection": "trip"})
    html = page.client.get("/restore").text
    assert "No cost estimate" in html
    assert re.findall(r'value="Bulk">([^<]+)</button>', html) == ["Request restore"]


def test_request_then_status(session: boto3.Session) -> None:
    page = Page(signed_in(session))
    page.post("/restore/add", {"scope": "folder", "collection": "trip"})
    data = {"tier": "Standard", "days": "2", "seen": seen(page)}
    response = page.post("/restore/request", data)
    assert response.status_code == 303
    location = response.headers["location"]
    basket_id = location.rsplit("/", 1)[-1]
    assert restore.valid_basket_id(basket_id)
    html = unescape(page.client.get(location).text)
    assert "<h1>3 files from trip</h1>" in html
    assert "Standard, copy kept 2 days" in html
    assert "S3 is restoring 3 files" in html
    assert "Restoring</span>" in html
    assert f"_restores/{basket_id}.json" in html
    checked = page.post(f"/restore/{basket_id}/check", {})
    assert checked.headers["location"] == location
    html = unescape(page.client.get(location).text)
    assert "All 3 files are ready to download" in html
    assert re.search(
        r'<li class="act" aria-current="step"><strong>Ready</strong><span>until ', html
    )
    listing = page.client.get("/restore").text
    assert f'href="/restore/{basket_id}"' in listing
    assert "3 files ready to download" in listing


def test_ended_and_failed_files_go_back_to_the_basket(session: boto3.Session) -> None:
    page = Page(signed_in(session))
    page.post("/restore/add", {"scope": "folder", "collection": "trip"})
    where = page.post("/restore/request", {"tier": "Bulk", "days": "1", "seen": seen(page)})
    location = where.headers["location"]
    with sqlite3.connect(restore.store_path()) as db:
        db.execute(
            "UPDATE items SET state = 'ready', expires_at = '2020-01-01T00:00:00+00:00' "
            "WHERE key = ?",
            (KEYS[0],),
        )
        db.execute("UPDATE items SET state = 'failed', error = 'Denied' WHERE key = ?", (KEYS[1],))
    html = unescape(page.client.get(location).text)
    assert "1 restored copy ended, 1 file could not be restored" in html
    assert "Put 2 files back in the basket" in html
    refused = page.client.post(f"{location}/again", data={"csrf": "wrong"})
    assert refused.status_code == 403
    assert basket_keys() == []
    back = page.post(f"{location}/again", {})
    assert back.headers["location"] == "/restore?added=2"
    assert basket_keys() == list(KEYS[:2])
    # Nothing was requested: the price comes first.
    with restore.open_store() as store:
        assert len(store.requested(BUCKET)) == 1
    assert page.post("/restore/nope/again", {}).status_code == 404


def forget(*keys: str) -> None:
    """What a sync does with files that another computer deleted from the archive."""
    with catalog.open_catalog() as cat:
        cat.remove_objects([object_id(key) for key in keys])


def test_files_deleted_from_the_archive_leave_the_basket(session: boto3.Session) -> None:
    page = Page(signed_in(session))
    page.post("/restore/add", {"scope": "folder", "collection": "trip"})
    price = seen(page)
    forget(KEYS[1])
    refused = page.post("/restore/request", {"tier": "Bulk", "days": "1", "seen": price})
    assert refused.status_code == 409 and "Nothing was requested" in refused.text
    assert basket_keys() == [KEYS[0], KEYS[2]]
    forget(KEYS[0])
    html = page.client.get("/restore").text
    assert "1 file was taken out of the basket: it is not in the archive any more." in html
    assert "taken out of the basket" not in page.client.get("/restore").text
    assert basket_keys() == [KEYS[2]]


@pytest.mark.parametrize("deleted", [1, 2])
def test_only_files_still_archived_are_offered_again(session: boto3.Session, deleted: int) -> None:
    page = Page(signed_in(session))
    page.post("/restore/add", {"scope": "folder", "collection": "trip"})
    where = page.post("/restore/request", {"tier": "Bulk", "days": "1", "seen": seen(page)})
    location = where.headers["location"]
    with sqlite3.connect(restore.store_path()) as db:
        db.execute("UPDATE items SET state = 'failed' WHERE key IN (?, ?)", KEYS[:2])
    html = page.client.get(location).text
    assert "The archived originals are still there. Put these files back" in html
    forget(*KEYS[:deleted])
    html = page.client.get(location).text
    assert "2 files could not be restored" in html
    if deleted == 1:
        assert "1 file is not in the archive any more, so it cannot be restored." in html
        assert "The archived original is still there. Put this file back" in html
        assert "Put 1 file back in the basket" in html
        assert page.post(f"{location}/again", {}).headers["location"] == "/restore?added=1"
    else:
        assert "2 files are not in the archive any more, so they cannot be restored." in html
        assert "still there" not in html and "back in the basket" not in html


def test_free_meter() -> None:
    assert restore_pages.free_meter(100, 70, 20) == restore_pages.FreeMeter(30, 20)
    assert not restore_pages.free_meter(100, 70, 20).over
    assert restore_pages.free_meter(100, 10, 20).over
    assert restore_pages.free_meter(0, 0, 20).over is False


def test_unknown_basket() -> None:
    page = Page()
    assert page.client.get("/restore/nope").status_code == 404
    assert page.client.get("/restore/20261201T100000Z-abcdef").status_code == 404
    assert page.post("/restore/nope/check", {}).status_code == 404


SECRET = "/private/secret-path/restores.sqlite: disk I/O error"


def broken_store(monkeypatch: pytest.MonkeyPatch) -> None:
    """The restore file fails with a system error that names a local path."""

    def failing(*_args: object, **_kwargs: object) -> Any:
        raise restore.StoreError(f"The restore file cannot be read: {SECRET}.")

    monkeypatch.setattr(restore.Store, "_rows", failing)


def test_add_answers_fixed_words_when_the_restore_file_fails(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    page = Page()
    broken_store(monkeypatch)
    response = page.post("/restore/add", {"scope": "folder", "collection": "trip"})
    assert response.status_code == 503
    assert response.text == restore_pages.ADD_FAILED
    assert "terminal window" in response.text
    assert SECRET not in response.text
    assert SECRET in caplog.text


def test_add_answers_fixed_words_for_a_bad_scope(caplog: pytest.LogCaptureFixture) -> None:
    page = Page()
    response = page.post("/restore/add", {"scope": "search", "from": "2019-13-01"})
    assert response.status_code == 400
    assert response.text == restore_pages.ADD_REFUSED


def test_pages_hide_restore_file_errors(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    page = Page()
    broken_store(monkeypatch)
    for url in ("/restore", "/restore/20261217T000000Z-abcdef"):
        response = page.client.get(url)
        assert response.status_code == 503
        assert SECRET not in unescape(response.text)
        assert "terminal window" in unescape(response.text)
    response = page.client.get("/restore")
    assert "The restore basket could not be read." in unescape(response.text)
    assert SECRET in caplog.text


def test_own_messages_are_still_shown(caplog: pytest.LogCaptureFixture) -> None:
    own = restore.RestoreError("The restore basket is empty: add files first.")
    assert restore_pages.shown(own, "Failed") == str(own)
    system = restore.StoreError(f"The restore file cannot be read: {SECRET}.")
    assert restore_pages.shown(system, "Failed") == f"Failed. {restore_pages.DETAILS}"
    assert SECRET in caplog.text


def test_remove_and_clear_failures_show_fixed_words(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    page = Page()
    page.post("/restore/add", {"scope": "folder", "collection": "trip", "back": "/restore"})

    def broken(*_: object, **__: object) -> None:
        raise restore.StoreError("The restore file /home/me/secret/restores.sqlite is locked.")

    monkeypatch.setattr(restore.Store, "remove", broken)
    monkeypatch.setattr(restore.Store, "clear", broken)
    for url, data in (("/restore/remove", {"key": KEYS[0]}), ("/restore/clear", {})):
        response = page.post(url, data)
        assert response.status_code == 503
        assert "terminal window" in response.text
        assert "/home/me/secret" not in response.text
    assert "/home/me/secret" in caplog.text
