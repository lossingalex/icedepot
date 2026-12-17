# SPDX-License-Identifier: Apache-2.0
"""The share page (specs/share-links). moto and temporary folders only."""

from __future__ import annotations

import html
import logging
from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from icedepot.core import auth, catalog, config, media, storage
from icedepot.web.app import create_app
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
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
        data = {"csrf": self.csrf, "id": str(object_id), "hours": "12", **fields}
        return self.client.post("/share", data=data)


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        client.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        client.put_object(Bucket=BUCKET, Key=KEY, Body=b"photo", StorageClass="DEEP_ARCHIVE")
        client.put_object(
            Bucket=BUCKET, Key=storage.thumbnail_key(SHA, media.PREVIEW), Body=b"webp"
        )
        yield client


def moto_connect() -> auth.Connection:
    return auth.connect(settings=config.Settings(region=REGION))


def add_file(variants: tuple[str, ...] = (media.PREVIEW,)) -> int:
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
    assert "about 5 hours from now." in text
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
    s3.delete_object(Bucket=BUCKET, Key=storage.thumbnail_key(SHA, media.PREVIEW))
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


def test_without_csrf_is_refused() -> None:
    object_id = add_file()
    page = Page(lambda: pytest.fail("signed in"))
    response = page.client.post("/share", data={"csrf": "wrong", "id": str(object_id)})
    assert response.status_code == 403


def test_lightbox_has_a_share_button() -> None:
    object_id = add_file(variants=(media.GRID, media.PREVIEW))
    text = Page().client.get("/gallery").text
    assert f'data-share="/share?id={object_id}"' in text
    assert "data-share-link" in text
