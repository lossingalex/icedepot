# SPDX-License-Identifier: Apache-2.0
"""The share page (specs/share-links). moto and temporary folders only."""

from __future__ import annotations

import html
import logging
import re
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from icedepot.core import auth, catalog, config, media, restore, storage
from icedepot.web import share as share_page
from icedepot.web.app import create_app
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import browse_fixtures as bf
from tests import fakes
from tests.unit.web.conftest import PORT

REGION = "eu-west-3"
BUCKET = f"icedepot-123456789012-{REGION}"
SHA = "ef" * 32
KEY = "data/trips/Koh Samui/IMG_1.jpg"


class Page:
    def __init__(self, connect: Any = None) -> None:
        self.settings = ServerSettings(port=PORT)
        app = create_app(
            self.settings,
            overview=fakes.overview(),
            connect=connect or (lambda: auth.Connection(auth.SignIn.NOT_SIGNED_IN, REGION)),
        )
        self.client = TestClient(app, base_url=f"http://127.0.0.1:{PORT}", follow_redirects=False)
        self.client.cookies.set(TOKEN_COOKIE, self.settings.token)
        self.csrf = csrf_token(self.settings.token)

    def post(self, object_id: int | str, **fields: str) -> Any:
        """Open the share page of a file and send its form."""
        return self.send(self.form(object_id), **fields)

    def form(self, object_id: int | str) -> dict[str, str]:
        text = self.client.get(f"/share?id={object_id}").text
        found = re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)">', text)
        return {name: html.unescape(value) for name, value in found}

    def send(self, form: dict[str, str], **fields: str) -> Any:
        return self.client.post("/share", data={**form, "hours": "12", **fields})


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        client.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        client.put_object(Bucket=BUCKET, Key=KEY, Body=b"photo", StorageClass="DEEP_ARCHIVE")
        client.put_object(Bucket=BUCKET, Key=storage.thumbnail_key(SHA, media.P512), Body=b"webp")
        yield client


def moto_connect() -> auth.Connection:
    return auth.connect(settings=config.Settings(region=REGION))


def add_file(variants: tuple[str, ...] = (media.P512,)) -> int:
    with catalog.open_catalog() as cat:
        found = cat.add_object(
            bucket=BUCKET,
            key=KEY,
            collection="trips",
            rel_path="Koh Samui/IMG_1.jpg",
            size=5,
            sha256=SHA,
            mtime_ns=0,
            status=catalog.STATUS_VERIFIED,
        )
        cat.set_media(found.id, media.Media(kind=media.PHOTO))
        for variant in variants:
            cat.add_thumb(found.id, variant, storage.thumbnail_key(SHA, variant), 4)
        return found.id


def test_form_for_an_archived_file() -> None:
    object_id = add_file()
    page = Page()
    response = page.client.get(f"/share?id={object_id}")
    assert response.status_code == 200
    text = response.text
    assert "IMG_1.jpg" in text and KEY in text
    assert f'name="csrf" value="{page.csrf}"' in text
    assert 'value="preview"' in text
    assert '<option value="12" selected>12 hours</option>' in text
    assert "free 100 GB per month" in text


def test_no_preview_choice_without_a_preview() -> None:
    object_id = add_file(variants=())
    assert 'value="preview"' not in Page().client.get(f"/share?id={object_id}").text


@pytest.mark.parametrize("object_id", ["", "abc", "999"])
def test_unknown_file(object_id: str) -> None:
    add_file()
    response = Page().client.get(f"/share?id={object_id}")
    assert response.status_code == 404
    assert "not in the catalog as an archived file" in response.text


def test_link_to_the_preview(s3: Any) -> None:
    object_id = add_file()
    response = Page(moto_connect).post(object_id, what="preview", hours="5")
    assert response.status_code == 200
    text = html.unescape(response.text)
    assert f"https://{BUCKET}.s3.{REGION}.amazonaws.com/_thumbs/" in text
    assert "X-Amz-Expires=" in text
    assert re.search(r"It works until <strong>[^<]+, \d\d:\d\d</strong>\.", text)
    assert 'data-copy="share-link"' in text
    assert "IceDepot does not keep the link" in text


def test_link_to_a_restored_file(s3: Any) -> None:
    s3.restore_object(Bucket=BUCKET, Key=KEY, RestoreRequest={"Days": 1})
    object_id = add_file()
    response = Page(moto_connect).post(object_id, what="original")
    assert response.status_code == 200
    assert "share the file with" in response.text


def test_original_not_restored_gets_a_fixed_text(s3: Any, caplog: pytest.LogCaptureFixture) -> None:
    object_id = add_file()
    response = Page(moto_connect).post(object_id, what="original")
    assert response.status_code == 409
    assert "Restore it first" in response.text
    assert "https://" + BUCKET not in response.text


def test_aws_details_stay_in_the_log(s3: Any, caplog: pytest.LogCaptureFixture) -> None:
    object_id = add_file()
    s3.delete_object(Bucket=BUCKET, Key=storage.thumbnail_key(SHA, media.P512))
    with caplog.at_level(logging.WARNING):
        response = Page(moto_connect).post(object_id, what="preview")
    assert response.status_code == 409
    assert "not in the bucket you are signed in to" in response.text
    assert "_thumbs/" not in response.text
    assert "_thumbs/" in caplog.text


def test_not_signed_in() -> None:
    object_id = add_file()
    response = Page().post(object_id, what="preview")
    assert response.status_code == 409
    assert "Not signed in" in response.text


@pytest.mark.parametrize("hours", ["0", "13", "x"])
def test_wrong_hours(hours: str) -> None:
    object_id = add_file()
    response = Page(lambda: pytest.fail("signed in")).post(object_id, hours=hours)
    assert response.status_code == 400
    assert "Choose 1 to 12 hours." in response.text


def test_a_sync_while_the_page_is_open_shares_the_same_file_or_none(s3: Any) -> None:
    object_id = add_file()
    page = Page(moto_connect)
    form = page.form(object_id)
    with catalog.open_catalog() as cat:
        bf.add(cat, "other.jpg", bucket=BUCKET, variants=(media.P512,))
        found = cat.object_by_key(f"data/{bf.COLLECTION}/other.jpg", BUCKET)
        assert found is not None
        other_id = found.id
        with bf.swapped_ids(cat, BUCKET, object_id, other_id) as other:
            cat.replace_bucket(other, BUCKET)
    made = page.send(form, what="preview")
    assert made.status_code == 200
    assert KEY in made.text
    with catalog.open_catalog() as cat:
        found = cat.object_by_key(KEY, BUCKET)
        assert found is not None
        cat.remove_object(found.id)
    gone = page.send(form, what="preview")
    assert gone.status_code == 409
    assert share_page.CHANGED in gone.text and "X-Amz" not in gone.text


def test_a_file_of_another_bucket_is_not_shared(s3: Any) -> None:
    """The bucket signed in to can hold another file at the same key."""
    add_file()
    with catalog.open_catalog() as cat:
        elsewhere = cat.add_object(
            bucket="icedepot-210987654321-eu-west-3",
            key=KEY,
            collection="trips",
            rel_path="Koh Samui/IMG_1.jpg",
            size=9,
            sha256="ab" * 32,
            mtime_ns=0,
            status=catalog.STATUS_VERIFIED,
        ).id
    response = Page(moto_connect).post(elsewhere, what="original")
    assert response.status_code == 409
    assert "not in the bucket you are signed in to" in response.text


def test_without_csrf_is_refused() -> None:
    object_id = add_file()
    page = Page(lambda: pytest.fail("signed in"))
    response = page.client.post("/share", data={"csrf": "wrong", "id": str(object_id)})
    assert response.status_code == 403


def test_the_file_has_a_share_button() -> None:
    object_id = add_file(variants=(media.GRID, media.P512))
    text = Page().client.get(f"/file?id={object_id}").text
    assert f'href="/share?id={object_id}" data-sheet' in text


def chosen(text: str) -> list[str]:
    return re.findall(r'name="what" value="(\w+)" checked', text)


def test_the_choice_that_works_now_comes_first() -> None:
    object_id = add_file()
    page = Page()
    assert chosen(page.client.get(f"/share?id={object_id}").text) == ["preview"]
    with catalog.open_read_only() as cat, restore.open_store() as store:
        store.add(cat, BUCKET, [object_id])
        basket = store.open_basket(BUCKET)
        ends = datetime.now(UTC) + timedelta(days=2)
        with sqlite3.connect(restore.store_path()) as db:
            db.execute("UPDATE baskets SET requested_at = ?", (datetime.now(UTC).isoformat(),))
            db.execute(
                "UPDATE items SET state = ?, expires_at = ? WHERE basket_id = ?",
                (restore.READY, ends.isoformat(), basket.id),
            )
    text = page.client.get(f"/share?id={object_id}").text
    assert chosen(text) == ["original"]
    assert "Its restored copy is ready." in text


def test_part_for_the_viewer(s3: Any) -> None:
    """The viewer gets the form and the link without the frame of a page."""
    object_id = add_file()
    page = Page(moto_connect)
    page.client.headers["HX-Request"] = "true"
    form = page.client.get(f"/share?id={object_id}")
    assert "<html" not in form.text
    assert "<h2>Share IMG_1.jpg</h2>" in form.text
    assert 'hx-target="#sheet-body"' in form.text
    made = page.post(object_id, what="preview")
    assert "<html" not in made.text
    assert "X-Amz-Expires=" in made.text
    # The checks of a full request apply to a part too.
    refused = page.client.post("/share", data={"csrf": "wrong", "id": str(object_id)})
    assert refused.status_code == 403
