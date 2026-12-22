# SPDX-License-Identifier: Apache-2.0
"""The delete page (specs/archive-delete). moto and temporary folders only."""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from icedepot.core import archive_delete, auth, catalog, config, deletions, marker, media, storage
from icedepot.core import remove_path as core_remove_path
from icedepot.web import delete as delete_page
from icedepot.web.app import create_app
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes
from tests.unit.web.conftest import PORT

REGION = "eu-west-3"
BUCKET = f"icedepot-123456789012-{REGION}"
SHA = "ef" * 32
KEY = "data/trips/Koh Samui/IMG_1.jpg"
THUMB = storage.thumbnail_key(SHA, media.P512)


class Page:
    def __init__(self, connect: Any = None, admin: Any = None) -> None:
        self.settings = ServerSettings(port=PORT)
        app = create_app(
            self.settings,
            overview=fakes.overview(),
            connect=connect or (lambda: auth.Connection(auth.SignIn.NOT_SIGNED_IN, REGION)),
            admin_client=admin or (lambda _connection: None),
        )
        self.client = TestClient(app, base_url=f"http://127.0.0.1:{PORT}", follow_redirects=False)
        self.client.cookies.set(TOKEN_COOKIE, self.settings.token)
        self.csrf = csrf_token(self.settings.token)

    def post(self, object_id: int | str, **fields: str) -> Any:
        data = {"csrf": self.csrf, "id": str(object_id), "confirm": "delete", **fields}
        return self.client.post("/delete", data=data)


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        client.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        client.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})
        client.put_object(
            Bucket=BUCKET,
            Key=KEY,
            Body=b"photo",
            StorageClass="DEEP_ARCHIVE",
            Metadata={storage.META_SHA256: SHA},
        )
        client.put_object(Bucket=BUCKET, Key=THUMB, Body=b"webp")
        yield client


def moto_connect() -> auth.Connection:
    return auth.connect(settings=config.Settings(region=REGION))


def add_file() -> int:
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
        cat.add_thumb(found.id, media.P512, THUMB, 4)
        return found.id


def present(s3: Any, key: str) -> bool:
    answer = s3.list_object_versions(Bucket=BUCKET, Prefix=key)
    return bool(answer.get("Versions") or answer.get("DeleteMarkers"))


def in_catalog() -> bool:
    with catalog.open_read_only() as cat:
        return cat.object_by_key(KEY, BUCKET) is not None


def test_form_shows_what_goes_and_the_charge() -> None:
    object_id = add_file()
    page = Page()
    response = page.client.get(f"/delete?id={object_id}")
    assert response.status_code == 200
    text = response.text
    assert f"has never been synced with the bucket {BUCKET}" in text
    assert 'Use <a href="/health#catalog">Sync now on the health page</a>' in text
    assert "IMG_1.jpg" in text and KEY in text
    assert "cannot estimate the charge" in text
    assert "This cannot be undone" in text
    assert "MFA in the last 12 hours" in text
    assert f'name="csrf" value="{page.csrf}"' in text
    assert 'name="confirm"' in text


@pytest.mark.parametrize("value", ["", "abc", "999"])
def test_unknown_file(value: str) -> None:
    response = Page().client.get(f"/delete?id={value}")
    assert response.status_code == 404
    assert delete_page.NO_FILE in response.text


def test_delete_after_typing_the_word(s3: Any) -> None:
    object_id = add_file()
    page = Page(connect=moto_connect, admin=lambda _connection: s3)
    response = page.post(object_id)
    assert response.status_code == 200, response.text
    assert "was deleted from the archive, with 1 thumbnail or preview" in response.text
    assert not present(s3, KEY)
    assert not present(s3, THUMB)
    assert present(s3, deletions.PREFIX)
    assert not in_catalog()


@pytest.mark.parametrize("word", ["", "yes", "Delete it"])
def test_without_the_word_nothing_happens(s3: Any, word: str) -> None:
    object_id = add_file()
    page = Page(connect=moto_connect, admin=lambda _connection: s3)
    response = page.post(object_id, confirm=word)
    assert response.status_code == 400
    assert "Nothing was deleted" in response.text
    assert present(s3, KEY) and in_catalog()


def test_without_csrf_is_refused(s3: Any) -> None:
    object_id = add_file()
    page = Page(connect=moto_connect, admin=lambda _connection: s3)
    response = page.client.post(
        "/delete", data={"csrf": "wrong", "id": str(object_id), "confirm": "delete"}
    )
    assert response.status_code == 403
    assert present(s3, KEY) and in_catalog()


def test_admin_role_refused(s3: Any, caplog: pytest.LogCaptureFixture) -> None:
    object_id = add_file()

    def refused(_connection: auth.Connection) -> Any:
        raise auth.AdminUnavailable("AWS refused the IceDepotAdmin role: Throttling.")

    def needs_mfa(_connection: auth.Connection) -> Any:
        raise auth.AdminUnavailable(auth.ADMIN_NEEDS_MFA)

    with caplog.at_level(logging.WARNING):
        response = Page(connect=moto_connect, admin=refused).post(object_id)
    assert response.status_code == 409
    assert delete_page.NO_ADMIN in response.text
    assert "Throttling" not in response.text
    assert "Throttling" in caplog.text
    response = Page(connect=moto_connect, admin=needs_mfa).post(object_id)
    assert response.status_code == 409
    assert "MFA in the last 12 hours" in response.text
    assert present(s3, KEY) and in_catalog()


def test_not_signed_in(s3: Any) -> None:
    object_id = add_file()
    response = Page(admin=lambda _connection: s3).post(object_id)
    assert response.status_code == 409
    assert delete_page.NOT_SIGNED_IN in response.text
    assert present(s3, KEY) and in_catalog()


def test_lock_busy(s3: Any) -> None:
    object_id = add_file()
    held = marker.acquire(s3, BUCKET, device="laptop")
    response = Page(connect=moto_connect, admin=lambda _connection: s3).post(object_id)
    assert response.status_code == 409
    assert delete_page.BUSY.replace("'", "&#39;") in response.text
    assert present(s3, KEY) and in_catalog()
    held.release()


def test_a_refused_delete_is_reported(s3: Any) -> None:
    object_id = add_file()

    class Refusing:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def delete_objects(self, **_: Any) -> dict[str, Any]:
            return {"Errors": [{"Code": "AccessDenied", "Key": KEY}]}

    response = Page(connect=moto_connect, admin=lambda _connection: Refusing()).post(object_id)
    assert response.status_code == 500
    assert delete_page.REFUSED_KEPT in response.text
    assert "AccessDenied" not in response.text
    assert present(s3, KEY) and in_catalog()
    with catalog.open_read_only() as cat:
        found = cat.object_by_key(KEY, BUCKET)
        assert found is not None and found.status == catalog.STATUS_VERIFIED


def test_a_partly_deleted_file_is_reported(s3: Any) -> None:
    object_id = add_file()

    class DeletesThenRefuses:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def delete_objects(self, **kwargs: Any) -> dict[str, Any]:
            s3.delete_objects(**kwargs)
            return {"Errors": [{"Code": "InternalError", "Key": KEY}]}

    response = Page(connect=moto_connect, admin=lambda _c: DeletesThenRefuses()).post(object_id)
    assert response.status_code == 500
    assert delete_page.STOPPED in response.text
    with catalog.open_read_only() as cat:
        found = cat.object_by_key(KEY, BUCKET)
        assert found is not None and found.status == catalog.STATUS_MISSING


def test_a_leftover_thumbnail_is_reported(s3: Any) -> None:
    object_id = add_file()

    class RefusingThumbs:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def delete_objects(self, **kwargs: Any) -> dict[str, Any]:
            if kwargs["Delete"]["Objects"][0]["Key"] == THUMB:
                return {"Errors": [{"Code": "AccessDenied", "Key": THUMB}]}
            return dict(s3.delete_objects(**kwargs))

    response = Page(connect=moto_connect, admin=lambda _c: RefusingThumbs()).post(object_id)
    assert response.status_code == 200
    assert "was deleted from the archive" in response.text
    assert delete_page.LEFTOVERS in response.text
    assert not present(s3, KEY) and present(s3, THUMB) and not in_catalog()


def test_the_file_links_to_the_delete_page() -> None:
    object_id = add_file()
    text = Page().client.get(f"/file?id={object_id}").text
    assert f'href="/delete?id={object_id}" data-sheet' in text


def test_shows_the_picture_of_what_goes() -> None:
    object_id = add_file()
    text = Page().client.get(f"/delete?id={object_id}").text
    assert re.search(r'<img src="/previews/[0-9a-f]{64}/p512" alt=""', text)


def test_part_for_the_viewer(s3: Any) -> None:
    object_id = add_file()
    page = Page(connect=moto_connect, admin=lambda _connection: s3)
    page.client.headers["HX-Request"] = "true"
    form = page.client.get(f"/delete?id={object_id}")
    assert "<html" not in form.text
    assert "<h2>Delete from the archive</h2>" in form.text
    # The word is asked for in the viewer too, and nothing changed: its page stays.
    refused = page.post(object_id, confirm="no")
    assert refused.status_code == 400
    assert "data-changed" not in refused.text
    assert present(s3, KEY) and in_catalog()
    done = page.post(object_id)
    assert "<html" not in done.text
    assert "data-changed" in done.text
    assert not present(s3, KEY)


# --- One path only (specs/remove-path) ------------------------------------------------


def add_alias(object_id: int) -> None:
    with catalog.open_catalog() as cat:
        cat.add_alias(object_id, "phone", "IMG_1.jpg")


def remove_path(page: Page, object_id: int, path: str = "phone/IMG_1.jpg", csrf: str = "") -> Any:
    data = {"csrf": csrf or page.csrf, "id": str(object_id), "path": path}
    return page.client.post("/delete/path", data=data)


def test_remove_only_one_path(s3: Any) -> None:
    object_id = add_file()
    page = Page(connect=moto_connect)
    assert "Remove only one path" not in page.client.get(f"/delete?id={object_id}").text
    add_alias(object_id)
    assert "Remove this path" in page.client.get(f"/delete?id={object_id}").text
    assert remove_path(page, object_id, csrf="wrong").status_code == 403
    response = remove_path(page, object_id)
    assert response.status_code == 200, response.text
    assert "is no longer recorded. The archived file stays." in response.text
    assert "Remove this path" not in response.text
    assert present(s3, KEY)
    assert in_catalog()
    again = remove_path(page, object_id)
    assert again.status_code == 409
    assert delete_page.PATH_GONE in again.text


def test_remove_path_problems(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    object_id = add_file()
    add_alias(object_id)
    assert remove_path(Page(), object_id).status_code == 409  # not signed in
    page = Page(connect=moto_connect)
    assert remove_path(page, 999).status_code == 404
    held = marker.acquire(s3, BUCKET, device="laptop")
    busy = remove_path(page, object_id)
    assert busy.status_code == 409
    assert "Nothing was changed: an archive run holds" in busy.text
    held.release(None)

    def refuse(*_: object, **__: object) -> None:
        raise core_remove_path.RemovePathError("arn:aws:secret")

    monkeypatch.setattr(core_remove_path, "run", refuse)
    failed = remove_path(page, object_id)
    assert failed.status_code == 500
    assert "arn:aws" not in failed.text
    assert delete_page.PATH_NOT_REMOVED in failed.text


# Live Photos (M5/M6 audit, L2)

VIDEO_KEY = "data/trips/Koh Samui/IMG_1.mov"


def add_live_photo(s3: Any) -> int:
    photo_id = add_file()
    body = b"motion"
    sha = hashlib.sha256(body).hexdigest()
    s3.put_object(Bucket=BUCKET, Key=VIDEO_KEY, Body=body, Metadata={storage.META_SHA256: sha})
    with catalog.open_catalog() as cat:
        video = cat.add_object(
            bucket=BUCKET,
            key=VIDEO_KEY,
            collection="trips",
            rel_path="Koh Samui/IMG_1.mov",
            size=len(body),
            sha256=sha,
            mtime_ns=0,
            status=catalog.STATUS_VERIFIED,
        )
        cat.set_media(video.id, media.Media(kind=media.VIDEO, duration_s=2.9))
    return photo_id


def test_live_photo_says_so_and_deletes_both(s3: Any) -> None:
    object_id = add_live_photo(s3)
    page = Page(connect=moto_connect, admin=lambda _connection: s3)
    text = page.client.get(f"/delete?id={object_id}").text
    assert "This is a Live Photo:" in text and VIDEO_KEY in text
    response = page.post(object_id)
    assert response.status_code == 200, response.text
    assert "with the video of its Live Photo and 1 thumbnail or preview" in response.text
    assert not present(s3, KEY) and not present(s3, VIDEO_KEY)


@pytest.mark.parametrize("gone", [False, True])
def test_live_photo_whose_video_is_refused(
    s3: Any, monkeypatch: pytest.MonkeyPatch, gone: bool
) -> None:
    object_id = add_live_photo(s3)
    real = archive_delete.remove_every_version

    def refuse(admin_s3: Any, bucket: str, key: str) -> int:
        if key == VIDEO_KEY:
            if gone:
                real(admin_s3, bucket, key)
            raise archive_delete.DeleteError("S3 refused")
        return real(admin_s3, bucket, key)

    monkeypatch.setattr(archive_delete, "remove_every_version", refuse)
    response = Page(connect=moto_connect, admin=lambda _connection: s3).post(object_id)
    assert response.status_code == 500
    assert (delete_page.VIDEO_PARTLY if gone else delete_page.VIDEO_KEPT) in response.text
    assert delete_page.RECORDS_KEPT not in response.text
