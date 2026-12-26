# SPDX-License-Identifier: Apache-2.0
"""The delete page (specs/archive-delete). moto and temporary folders only."""

from __future__ import annotations

import hashlib
import html
import logging
import re
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from icedepot.core import (
    archive_delete,
    auth,
    catalog,
    config,
    delete_limit,
    deletions,
    marker,
    media,
    restore,
    snapshot,
    storage,
    sync,
)
from icedepot.core import remove_path as core_remove_path
from icedepot.web import delete as delete_page
from icedepot.web import shown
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
SNAPSHOT = snapshot.snapshot_key(datetime(2019, 7, 2, tzinfo=UTC))
THUMB = storage.thumbnail_key(SHA, media.P512)


def hidden_fields(text: str) -> dict[str, str]:
    found = re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)">', text)
    return {name: html.unescape(value) for name, value in found}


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
        """Open the delete page of a file and send its form."""
        return self.send(self.form(object_id), **fields)

    def form(self, object_id: int | str) -> dict[str, str]:
        """What the page of a file puts in its form."""
        return hidden_fields(self.client.get(f"/delete?id={object_id}").text)

    def send(self, form: dict[str, str], **fields: str) -> Any:
        return self.client.post("/delete", data={**form, "confirm": "delete", **fields})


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


def test_the_last_sync_is_in_local_words() -> None:
    def last_sync(at: datetime) -> str:
        record = sync.Record(1, SNAPSHOT, SHA, marker.format_time(at.astimezone(UTC)))
        sync.save_record(BUCKET, record)
        text = Page().client.get(f"/delete?id={object_id}").text
        [line] = re.findall(rf"last matched the bucket {BUCKET} ([^.]+)\.", text)
        return str(line)

    object_id = add_file()
    now = datetime.now().astimezone()
    noon = now.replace(hour=12, minute=5)
    assert last_sync(noon) == "today, 12:05"
    assert last_sync(datetime(2019, 7, 2, 21, 35).astimezone()) == "on Tue 2 Jul 2019, 21:35"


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
    assert 'recent sign-in with MFA. <a href="/settings#delete-sign-in">Settings</a>' in text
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


def test_a_photo_of_the_photos_import_is_still_in_the_album(s3: Any) -> None:
    object_id = add_file()
    page = Page(moto_connect, lambda _connection: s3)
    assert "Apple Photos" not in page.client.get(f"/delete?id={object_id}").text
    with catalog.open_catalog() as cat:
        cat.add_alias(object_id, "apple-photos", "2019/IMG_1.jpg")
    line = 'take it out of the album "IceDepot: archived" there'
    assert line in html.unescape(page.client.get(f"/delete?id={object_id}").text)
    done = html.unescape(page.post(object_id).text)
    assert "was deleted from the archive" in done and line in done


def test_a_deleted_file_leaves_the_restore_basket(s3: Any) -> None:
    object_id = add_file()
    with catalog.open_read_only() as cat, restore.open_store() as store:
        assert store.add(cat, BUCKET, [object_id]).added == 1
    assert Page(moto_connect, lambda _connection: s3).post(object_id).status_code == 200
    with restore.open_store() as store:
        assert store.open_basket(BUCKET).items == []


def test_a_restore_file_that_cannot_be_read_does_not_stop_a_delete(s3: Any) -> None:
    object_id = add_file()
    restore.store_path().write_bytes(b"not a database, but longer than its first header" * 9)
    done = Page(moto_connect, lambda _connection: s3).post(object_id)
    assert "was deleted from the archive" in done.text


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
        raise auth.AdminNeedsMfa(delete_limit.OLD_SETUP)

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
    assert '<a href="/unlock">look at the lock</a>' in response.text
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
    data = {**page.form(object_id), "path": path}
    data["csrf"] = csrf or page.csrf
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
    assert remove_path(page, 999).status_code == 409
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
    add_live_video(s3)
    return photo_id


def add_live_video(s3: Any) -> None:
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


# A sync while the page is open (redesign audit, H1)

OTHER_KEY = "data/trips/other.jpg"


def add_other_file(s3: Any) -> int:
    s3.put_object(
        Bucket=BUCKET, Key=OTHER_KEY, Body=b"other", Metadata={storage.META_SHA256: "ab" * 32}
    )
    with catalog.open_catalog() as cat:
        return cat.add_object(
            bucket=BUCKET,
            key=OTHER_KEY,
            collection="trips",
            rel_path="other.jpg",
            size=5,
            sha256="ab" * 32,
            mtime_ns=0,
            status=catalog.STATUS_VERIFIED,
        ).id


def sync_swaps_ids(one: int, two: int) -> None:
    with catalog.open_catalog() as cat, bf.swapped_ids(cat, BUCKET, one, two) as other:
        cat.replace_bucket(other, BUCKET)


def test_a_sync_that_changes_the_ids_never_deletes_another_file(s3: Any) -> None:
    object_id, other_id = add_file(), add_other_file(s3)
    page = Page(connect=moto_connect, admin=lambda _connection: s3)
    form = page.form(object_id)
    sync_swaps_ids(object_id, other_id)
    assert OTHER_KEY in page.client.get(f"/delete?id={object_id}").text  # the id moved
    response = page.send(form)
    assert response.status_code == 200, response.text
    assert "<strong>IMG_1.jpg</strong> was deleted" in response.text
    assert not present(s3, KEY)
    assert present(s3, OTHER_KEY)


@pytest.mark.parametrize("change", ["gone", "content"])
def test_a_file_changed_since_the_page_is_not_deleted(s3: Any, change: str) -> None:
    object_id = add_file()
    page = Page(connect=moto_connect, admin=lambda _connection: s3)
    form = page.form(object_id)
    with catalog.open_catalog() as cat:
        cat.remove_object(object_id)
    if change == "content":
        add_file()
        with sqlite3.connect(catalog.catalog_path()) as db:
            db.execute("UPDATE objects SET sha256 = ?", ("ab" * 32,))
    # The id is now the one of another file.
    other_id = add_other_file(s3)
    assert (other_id == object_id) == (change == "gone")
    response = page.send(form)
    assert response.status_code == 409
    assert delete_page.CHANGED in response.text
    assert present(s3, KEY) and present(s3, OTHER_KEY)
    assert not present(s3, deletions.PREFIX)


def test_a_video_the_page_did_not_show_is_not_deleted(s3: Any) -> None:
    object_id = add_file()
    page = Page(connect=moto_connect, admin=lambda _connection: s3)
    form = page.form(object_id)
    add_live_video(s3)
    response = page.send(form)
    assert response.status_code == 409
    assert delete_page.CHANGED in response.text
    assert present(s3, KEY) and present(s3, VIDEO_KEY)
    # The page now shows the video too, and its new form deletes both.
    assert VIDEO_KEY in response.text
    assert page.send(hidden_fields(response.text)).status_code == 200
    assert not present(s3, KEY) and not present(s3, VIDEO_KEY)


@pytest.mark.parametrize("missing", ["file", "seen"])
def test_a_form_that_does_not_say_what_it_showed_is_refused(s3: Any, missing: str) -> None:
    page = Page(connect=moto_connect, admin=lambda _connection: s3)
    form = page.form(add_file())
    del form[missing]
    assert page.send(form).status_code == 409
    assert present(s3, KEY)


def test_a_file_name_with_a_line_break_survives_the_form(s3: Any) -> None:
    with catalog.open_catalog() as cat:
        found = cat.add_object(
            bucket=BUCKET,
            key="data/trips/a\nb & c.jpg",
            collection="trips",
            rel_path="a\nb & c.jpg",
            size=5,
            sha256=SHA,
            mtime_ns=0,
            status=catalog.STATUS_VERIFIED,
        )
        form = Page().form(found.id)
        assert "\n" not in form["file"]
        assert shown.find(cat, form["file"]) == found


def test_a_place_found_on_another_computer_keeps_the_file(s3: Any) -> None:
    page = Page(connect=moto_connect, admin=lambda _connection: s3)
    object_id = add_file()
    form = page.form(object_id)
    real = sync.sync

    def found_elsewhere(*args: Any, **kwargs: Any) -> sync.SyncResult:
        add_alias(object_id)
        return real(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sync, "sync", found_elsewhere)
        response = page.send(form)
    assert response.status_code == 409
    assert delete_page.CHANGED in response.text and "phone/IMG_1.jpg" in response.text
    assert present(s3, KEY)
    assert page.send(hidden_fields(response.text)).status_code == 200  # shown now, so it goes


@pytest.mark.parametrize(
    ("where", "error", "text"),
    [
        ("sync", sync.SyncError("arn:aws"), delete_page.NOT_SYNCED),
        ("run", archive_delete.NotCertain("arn:aws"), delete_page.NOT_SYNCED),
        ("run", archive_delete.NewerRecords("arn:aws"), delete_page.NEWER),
        ("run", archive_delete.Changed("arn:aws"), delete_page.CHANGED),
        ("run", catalog.CatalogError("arn:aws"), delete_page.NO_CATALOG),
    ],
)
def test_nothing_goes_when_the_archive_is_not_known(
    s3: Any, monkeypatch: pytest.MonkeyPatch, where: str, error: Exception, text: str
) -> None:
    page = Page(connect=moto_connect, admin=lambda _connection: s3)
    form = page.form(add_file())

    def fails(*_: Any, **__: Any) -> Any:
        raise error

    monkeypatch.setattr(sync if where == "sync" else archive_delete, where, fails)
    response = page.send(form)
    assert response.status_code in (409, 503)
    assert text in response.text and "arn:aws" not in response.text
    assert present(s3, KEY)
