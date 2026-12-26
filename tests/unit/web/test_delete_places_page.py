# SPDX-License-Identifier: Apache-2.0
"""Deleting a folder or ticked files on the pages (specs/archive-delete). moto and temporary
folders only."""

from __future__ import annotations

import hashlib
import html
import logging
import re
from collections.abc import Callable, Iterator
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
    moves,
    place_delete,
    storage,
    sync,
)
from icedepot.web import delete_places, shown
from icedepot.web.app import create_app
from icedepot.web.delete import BUSY, LEFTOVERS, NO_ADMIN, NO_CATALOG, NOT_CONFIRMED, NOT_SIGNED_IN
from icedepot.web.runner import ArchiveRunner
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes
from tests.unit.web.conftest import PORT

REGION = "eu-west-3"
BUCKET = f"icedepot-123456789012-{REGION}"
SAMUI = "/delete/folder?collection=trips&path=Samui"
A, B, KEEP = "data/trips/Samui/a.jpg", "data/trips/Samui/b.jpg", "data/trips/keep.jpg"


def fields_of(text: str) -> dict[str, Any]:
    """The hidden fields of the form that deletes."""
    form = text[text.index('action="/delete/run"') :]
    fields: dict[str, Any] = {}
    for name, value in re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)">', form):
        fields.setdefault(name, []).append(html.unescape(value))
    return fields


def said(text: str) -> str:
    """The words of a page's content, without its tags."""
    main = re.sub(r"(?s)<(form|noscript)\b.*?</\1>", "", text[text.index("<main") :])
    return html.unescape(" ".join(re.sub(r"<[^>]+>", " ", main).split()))


class Page:
    """The app with a server that does its background work at once, or when the test says."""

    def __init__(self, s3: Any, *, wait: bool = False, **values: Any) -> None:
        self.waiting: list[Callable[[], None]] = []
        settings = ServerSettings(port=PORT)
        overview = fakes.overview()
        self.runner = ArchiveRunner(
            overview, start=self.waiting.append if wait else lambda work: work()
        )
        self.app = create_app(
            settings,
            overview=overview,
            runner=self.runner,
            **{"connect": moto_connect, "admin_client": lambda _connection: s3, **values},
        )
        self.client = TestClient(
            self.app, base_url=f"http://127.0.0.1:{PORT}", follow_redirects=False
        )
        self.client.cookies.set(TOKEN_COOKIE, settings.token)
        self.csrf = csrf_token(settings.token)

    def get(self, url: str, **headers: str) -> Any:
        return self.client.get(url, headers=headers)

    def confirm(self, form: dict[str, Any], word: str = "delete") -> Any:
        return self.client.post("/delete/run", data={**form, "confirm": word})

    def delete(self, url: str = SAMUI) -> str:
        """Open the plan of a folder, confirm it, and read the page of the result."""
        answer = self.confirm(fields_of(self.get(url).text))
        assert answer.status_code == 303, said(answer.text)
        assert answer.headers["location"] == "/delete/run"
        return str(self.get("/delete/run").text)

    def ticked(self, *keys: str, back: str = "/library") -> Any:
        with catalog.open_read_only() as cat:
            files = [
                shown.reference(found) for key in keys if (found := cat.object_by_key(key, BUCKET))
            ]
        return self.client.post(
            "/delete/files", data={"csrf": self.csrf, "back": back, "file": files}
        )


def moto_connect() -> auth.Connection:
    return auth.connect(settings=config.Settings(region=REGION))


def add(s3: Any, key: str, *also_at: str) -> int:
    sha = hashlib.sha256(key.encode()).hexdigest()
    collection, _, path = key.removeprefix("data/").partition("/")
    s3.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=b"photo",
        StorageClass="DEEP_ARCHIVE",
        Metadata={storage.META_SHA256: sha},
    )
    with catalog.open_catalog() as cat:
        found = cat.add_object(
            bucket=BUCKET,
            key=key,
            collection=collection,
            rel_path=path,
            size=5,
            sha256=sha,
            mtime_ns=0,
            status=catalog.STATUS_VERIFIED,
        )
        for place in also_at:
            cat.add_alias(found.id, *place.split("/", 1))
        return found.id


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        client.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        client.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})
        add(client, A)
        add(client, B, "phone/b.jpg")
        add(client, KEEP)
        yield client


def originals(s3: Any) -> list[str]:
    answer = s3.list_object_versions(Bucket=BUCKET, Prefix="data/")
    assert "DeleteMarkers" not in answer
    return [one["Key"] for one in answer.get("Versions", [])]


def places() -> list[str]:
    with catalog.open_read_only() as cat:
        return [
            "/".join(row)
            for row in cat.query("SELECT place_collection, place_path FROM objects ORDER BY 1, 2")
        ]


# The buttons


def test_the_buttons_of_the_folders_page(s3: Any) -> None:
    page = Page(s3)
    text = page.get("/browse?collection=trips&path=Samui").text
    link = html.unescape(re.findall(r'href="(/delete/folder[^"]*)"', text)[0])
    assert "Delete this folder" in text
    plan = page.get(link)
    assert plan.status_code == 200
    assert fields_of(plan.text)["back"] == ["/browse?collection=trips&path=Samui"]
    assert 'formaction="/delete/files"' in text
    assert "Delete this folder" not in page.get("/browse").text  # never the whole archive


# The plan


def test_the_plan_of_a_folder_changes_nothing(s3: Any) -> None:
    text = said(Page(s3).get(SAMUI).text)
    assert "Delete Samui Folder trips/Samui, 2 files" in text
    assert "1 file, 5 bytes, leaves the archive for good. This cannot be undone." in text
    assert "trips/Samui/a.jpg" in text
    assert "1 file stays in the archive , because it is in another folder too." in text
    assert "trips/Samui/b.jpg stays at phone/b.jpg" in text
    assert "keep.jpg" not in text
    assert originals(s3) == [A, B, KEEP]


def test_photos_of_the_photos_import_are_still_in_the_album(s3: Any) -> None:
    line = 'If these photos are still in Photos, take them out of the album "IceDepot: archived"'
    add(s3, "data/apple-photos/2019/a.jpg")
    add(s3, "data/apple-photos/2019/b.mov")
    add(s3, "data/apple-photos/2019/c.jpg", "phone/c.jpg")  # stays in the archive
    page = Page(s3)
    folder = "/delete/folder?collection=apple-photos&path=2019"
    assert f"2 files came from Apple Photos. {line}" in said(page.get(folder).text)
    assert f"2 files came from Apple Photos. {line}" in said(page.delete(folder))
    assert "Apple Photos" not in said(page.get(SAMUI).text) + said(page.delete())


def test_the_plan_of_ticked_files(s3: Any) -> None:
    page = Page(s3)
    answer = page.ticked(A, KEEP, back="/library?year=2019")
    assert answer.status_code == 200
    assert "Delete 2 files" in said(answer.text)
    form = fields_of(answer.text)
    assert len(form["file"]) == 2 and form["back"] == ["/library?year=2019"]
    assert page.confirm(form).status_code == 303
    result = page.get("/delete/run").text
    assert "Deleted: 2 files 2 files left the archive." in said(result)
    assert 'href="/library?year=2019"' in result and "Back to the library" in result
    assert originals(s3) == [B]


def test_one_ticked_file_has_its_name(s3: Any) -> None:
    page = Page(s3)
    answer = page.ticked(KEEP, back="/file?id=3")
    assert "Delete keep.jpg" in said(answer.text)
    page.confirm(fields_of(answer.text))
    # The page of the file is gone, so the way back leads to its folder.
    assert 'href="/browse?collection=trips"' in page.get("/delete/run").text


@pytest.mark.parametrize(
    "url", ["/delete/folder", "/delete/folder?collection=trips&path=nope", "/delete/folder?path=x"]
)
def test_a_plan_of_nothing(s3: Any, url: str) -> None:
    answer = Page(s3).get(url)
    assert answer.status_code == 404
    assert delete_places.NOTHING in answer.text
    assert 'action="/delete/run"' not in answer.text


def test_ticked_files_that_changed_or_none(s3: Any) -> None:
    page = Page(s3)
    assert page.ticked().status_code == 404
    form = page.ticked(A)
    with catalog.open_catalog() as cat:
        found = cat.object_by_key(A, BUCKET)
        assert found is not None
        cat.remove_object(found.id)
    answer = page.confirm(fields_of(form.text))
    assert answer.status_code == 404
    assert delete_places.NOTHING in answer.text


def test_a_long_plan_is_cut(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(delete_places, "LISTED", 12)
    for number in range(20):
        add(s3, f"data/big/{number:02}.jpg")
    text = said(Page(s3).get("/delete/folder?collection=big").text)
    assert "20 files, 100 bytes, leave the archive for good." in text
    assert "big/09.jpg Show 12 files big/10.jpg big/11.jpg and 8 files more" in text
    assert "big/12.jpg" not in text


def test_a_file_moved_into_the_folder_is_named_with_its_key(s3: Any) -> None:
    page = Page(s3)
    move = {"csrf": page.csrf, "folder": "trips/Samui", "to": "junk"}
    assert page.client.post("/move/run", data=move).status_code == 303
    text = said(page.get("/delete/folder?collection=junk").text)
    assert f"junk/Samui/a.jpg Check this one: the bucket holds it as {A}" in text


def test_names_are_escaped(s3: Any) -> None:
    add(s3, 'data/odd/<b>"x" & y</b>.txt', "other/<i>z.txt")
    add(s3, "data/odd/<u>.txt")
    text = Page(s3).get("/delete/folder?collection=odd").text
    assert "<b>" not in text and "<i>z" not in text and "<u>" not in text
    assert 'odd/<b>"x" & y</b>.txt' in html.unescape(text)


# The delete


def test_delete_a_folder(s3: Any) -> None:
    page = Page(s3)
    text = page.delete()
    assert (
        "Deleted: Samui 1 file left the archive. 1 file stays in the archive, in another folder."
        in said(text)
    )
    assert 'href="/browse?collection=trips"' in text
    assert "hx-get" not in text  # nothing asks for more
    assert originals(s3) == [B, KEEP]
    assert places() == ["phone/b.jpg", "trips/keep.jpg"]
    assert marker.load(s3, BUCKET).marker.lock is None
    assert "Samui" not in page.get("/browse?collection=trips").text


def test_the_way_back_is_a_folder_that_is_still_there(s3: Any) -> None:
    page = Page(s3)
    add(s3, "data/deep/a/b/c.txt")
    assert 'href="/browse"' in page.delete("/delete/folder?collection=deep&path=a/b")


@pytest.mark.parametrize("word", ["", "yes", "delete it"])
def test_without_the_word_nothing_happens(s3: Any, word: str) -> None:
    page = Page(s3)
    answer = page.confirm(fields_of(page.get(SAMUI).text), word)
    assert answer.status_code == 400
    assert NOT_CONFIRMED in answer.text
    assert originals(s3) == [A, B, KEEP]
    assert page.get("/delete/run").headers["location"] == "/browse"


def test_when_every_file_stays_neither_word_nor_role_is_asked(s3: Any) -> None:
    def refused(_connection: auth.Connection) -> Any:
        raise auth.AdminNeedsMfa(delete_limit.OLD_SETUP)

    page = Page(s3, admin_client=refused)
    answer = page.ticked(B)
    assert 'name="confirm"' not in answer.text and "Delete from here" in answer.text
    assert page.confirm(fields_of(answer.text), "").status_code == 303
    text = said(page.get("/delete/run").text)
    assert "Deleted: b.jpg 1 file stays in the archive, in another folder." in text
    assert "left the archive" not in text
    assert places() == ["phone/b.jpg", "trips/Samui/a.jpg", "trips/keep.jpg"]
    assert originals(s3) == [A, B, KEEP]


def test_forms_without_the_token_are_refused(s3: Any) -> None:
    page = Page(s3)
    form = {**fields_of(page.get(SAMUI).text), "csrf": "wrong"}
    assert page.confirm(form).status_code == 403
    for url in ("/delete/files", "/delete/stop"):
        assert page.client.post(url, data=form).status_code == 403
    assert originals(s3) == [A, B, KEEP]


@pytest.mark.parametrize("change", ["place", "file", "seen"])
def test_only_what_was_shown(s3: Any, change: str) -> None:
    page = Page(s3)
    form = fields_of(page.get(SAMUI).text)
    if change == "place":
        with catalog.open_catalog() as cat:
            found = cat.object_by_key(A, BUCKET)
            assert found is not None
            cat.add_alias(found.id, "phone", "a.jpg")
    elif change == "file":
        add(s3, "data/trips/Samui/new.jpg")
    else:
        del form["seen"]
    answer = page.confirm(form)
    assert answer.status_code == 409
    assert delete_places.CHANGED in answer.text
    assert A in originals(s3)
    assert page.confirm(fields_of(answer.text)).status_code == 303  # the page shows the new plan


def test_sign_in_problems_show_on_the_plan(s3: Any, caplog: pytest.LogCaptureFixture) -> None:
    signed_out = auth.Connection(auth.SignIn.NOT_SIGNED_IN, REGION)

    def needs_mfa(_connection: auth.Connection) -> Any:
        raise auth.AdminNeedsMfa(delete_limit.OLD_SETUP)

    def refused(_connection: auth.Connection) -> Any:
        raise auth.AdminUnavailable("AWS refused arn:aws:iam::role")

    for values, text in (
        ({"connect": lambda: signed_out}, NOT_SIGNED_IN),
        ({"admin_client": needs_mfa}, delete_limit.refusal(delete_limit.OLD_SETUP)),
        ({"admin_client": refused}, NO_ADMIN),
    ):
        page = Page(s3, **values)
        with caplog.at_level(logging.WARNING):
            answer = page.confirm(fields_of(page.get(SAMUI).text))
        assert answer.status_code == 409
        assert text in html.unescape(answer.text) and "arn:aws" not in answer.text
        assert ('href="/sign-in"' in answer.text.split("<main")[1]) == (text != NO_ADMIN)
        assert 'action="/delete/run"' in answer.text  # it can be sent again from here
    assert "arn:aws:iam::role" in caplog.text
    assert originals(s3) == [A, B, KEEP]


def test_another_bucket(s3: Any) -> None:
    elsewhere = moto_connect()
    other = auth.Connection(
        auth.SignIn.READY, "us-east-1", elsewhere.identity, session=elsewhere.session
    )
    page = Page(s3, connect=lambda: other)
    answer = page.confirm(fields_of(page.get(SAMUI).text))
    assert answer.status_code == 409
    assert delete_places.OTHER_BUCKET in answer.text


def test_busy_with_other_work(s3: Any) -> None:
    page = Page(s3, wait=True)
    form = fields_of(page.get(SAMUI).text)
    assert page.runner.run_other(lambda: None)
    answer = page.confirm(form)
    assert answer.status_code == 409
    assert delete_places.BUSY_HERE in answer.text
    page.waiting.pop()()
    assert page.confirm(form).status_code == 303
    assert page.confirm(form).status_code == 409  # one at a time
    page.waiting.pop()()
    assert originals(s3) == [B, KEEP]


# Problems in the background


def test_lock_held_by_another_computer(s3: Any) -> None:
    held = marker.acquire(s3, BUCKET, device="laptop")
    text = Page(s3).delete()
    assert BUSY in html.unescape(text) and 'href="/unlock"' in text
    assert 'href="/delete/folder?collection=trips&amp;path=Samui"' in text
    assert "Not deleted: Samui" in said(text)
    held.release()
    assert originals(s3) == [A, B, KEEP]


def raising(error: Exception) -> Callable[..., Any]:
    def work(*_: object, **__: object) -> Any:
        raise error

    return work


@pytest.mark.parametrize(
    ("where", "error", "text"),
    [
        (sync, sync.SyncError("arn:aws"), delete_places.NOT_SYNCED),
        (place_delete, place_delete.Changed("arn:aws"), delete_places.CHANGED),
        (place_delete, archive_delete.NotCertain("arn:aws"), delete_places.NOT_SYNCED),
        (place_delete, archive_delete.NewerRecords("arn:aws"), delete_places.NEWER),
        (place_delete, archive_delete.DeleteError("arn:aws"), delete_places.NOT_STARTED),
        (place_delete, catalog.CatalogError("arn:aws"), NO_CATALOG),
        (place_delete, RuntimeError("arn:aws"), delete_places.UNEXPECTED),
    ],
)
def test_problems_have_fixed_texts(
    s3: Any, monkeypatch: pytest.MonkeyPatch, where: Any, error: Exception, text: str
) -> None:
    page = Page(s3)
    monkeypatch.setattr(where, "sync" if where is sync else "run", raising(error))
    answer = page.delete()
    assert text in html.unescape(answer) and "arn:aws" not in answer
    assert originals(s3) == [A, B, KEEP]
    assert not page.runner.busy


class Refusing:
    """An admin client whose S3 refuses to delete the keys that start with ``prefix``."""

    def __init__(self, s3: Any, prefix: str, first: bool = False) -> None:
        self.s3, self.prefix, self.first = s3, prefix, first

    def __getattr__(self, name: str) -> Any:
        return getattr(self.s3, name)

    def delete_objects(self, **kwargs: Any) -> Any:
        key = kwargs["Delete"]["Objects"][0]["Key"]
        if not key.startswith(self.prefix):
            return self.s3.delete_objects(**kwargs)
        if self.first:
            self.s3.delete_objects(**kwargs)
        return {"Errors": [{"Code": "AccessDenied", "Key": key}]}


@pytest.mark.parametrize("partly", [False, True])
def test_a_refused_file_is_reported(s3: Any, partly: bool) -> None:
    page = Page(s3, admin_client=lambda _connection: Refusing(s3, A, first=partly))
    text = page.delete()
    assert "Not all deleted: Samui" in said(text)
    assert "1 file was not deleted." in said(text)
    assert delete_places.REFUSED_FILE in text and "AccessDenied" not in text
    assert (delete_places.PARTLY in text) == partly
    assert "Delete the rest" in text
    assert "trips/Samui/b.jpg" in places()  # the places come after the files


def test_leftovers_and_places_that_stay_are_reported(
    s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = place_delete.run

    def odd(*args: Any, **kwargs: Any) -> place_delete.Outcome:
        outcome = real(*args, **kwargs)
        assert outcome.result is not None
        outcome.result.leftovers.append("thumbs/x")
        outcome.not_moved = "arn:aws"
        outcome.warnings.append("arn:aws")
        return outcome

    monkeypatch.setattr(place_delete, "run", odd)
    text = html.unescape(Page(s3).delete())
    assert LEFTOVERS in text and delete_places.NOT_MOVED in text and "arn:aws" not in text


def test_files_moved_meanwhile_are_reported(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(archive_delete, "_moved_away", lambda group, *_: [group[0].key])
    text = said(Page(s3).delete())
    assert "Deleted: Samui" in text and "not deleted" not in text
    assert "moved to another folder while the delete ran" in text
    assert A in originals(s3)


# Progress


def test_progress_and_stop(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(archive_delete, "GROUP", 2)
    for number in range(9):
        add(s3, f"data/big/{number}.jpg")
    page = Page(s3, wait=True)
    seen: list[str] = []

    class Watching(Refusing):
        def delete_objects(self, **kwargs: Any) -> Any:
            key = kwargs["Delete"]["Objects"][0]["Key"]
            if key == "data/big/1.jpg":
                seen.append(page.get("/delete/run", **{"HX-Request": "true"}).text)
                seen.append(page.get("/browse").text)
                assert page.client.post("/delete/stop", data={"csrf": page.csrf}).is_redirect
                seen.append(page.get("/delete/run").text)
            return self.s3.delete_objects(**kwargs)

    page = Page(s3, wait=True, admin_client=lambda _connection: Watching(s3, "none"))
    form = fields_of(page.get("/delete/folder?collection=big").text)
    assert page.confirm(form).status_code == 303
    before = page.get("/delete/run").text
    assert "Checking the files, then deleting." in before and 'hx-get="/delete/run"' in before
    page.waiting.pop()()
    part, elsewhere, stopping = seen
    assert "<html" not in part and 'hx-get="/delete/run"' in part
    assert 'aria-valuenow="11"' in part and re.search(r'class="big">1 <', part)
    assert 'id="run-pill" class="run-pill" href="/delete/run" hx-swap-oob="true"' in part
    assert "<strong>Deleting</strong> 1 of 9 files" in elsewhere
    assert "Stopping after the files under way." in stopping
    assert 'action="/delete/stop"' not in stopping
    text = said(page.get("/delete/run").text)
    assert "Stopped: big 3 files left the archive. 6 files were not deleted." in text
    assert 'class="run-pill"' not in page.get("/browse").text
    assert len(places()) == 3 + 6
    assert page.get("/delete/folder?collection=big").status_code == 200  # to go on


def test_a_server_that_ends_stops_the_delete(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(archive_delete, "GROUP", 1)
    page = Page(s3, wait=True)
    page.confirm(fields_of(page.get("/delete/folder?collection=trips").text))
    page.runner.stop()
    page.waiting.pop()()
    assert delete_places.STOPPED in page.get("/delete/run").text
    assert originals(s3) == [A, B, KEEP]
    assert marker.load(s3, BUCKET).marker.lock is None
    assert page.runner.wait(0)


# One file with other places


def test_a_file_with_other_places_offers_this_folder_first(s3: Any) -> None:
    page = Page(s3)
    with catalog.open_read_only() as cat:
        found = cat.object_by_key(B, BUCKET)
        assert found is not None
    text = page.get(f"/delete?id={found.id}").text
    assert text.index("Delete from this folder only") < text.index("Delete the file, with every")
    assert "Take it out of <code>trips/Samui</code> only" in text
    assert "at <code>phone/b.jpg</code>" in text
    form = re.search(r'(?s)<form method="post" action="/delete/files">.*?</form>', text)
    assert form is not None
    hidden = re.findall(r'name="(\w+)" value="([^"]*)"', form[0])
    plan = page.client.post("/delete/files", data={k: html.unescape(v) for k, v in hidden})
    assert "Delete b.jpg" in said(plan.text)
    page.confirm(fields_of(plan.text), "")
    assert 'href="/browse?collection=trips&amp;path=Samui"' in page.get("/delete/run").text
    # Shown at its other place now: that one is not listed as one more.
    file_page = page.get(f"/file?id={found.id}").text
    assert "Also at" not in file_page and "Archived as" in file_page
    text = page.get(f"/delete?id={found.id}").text
    assert "Delete from this folder only" not in text
    assert "IceDepot shows it as phone/b.jpg" in text
    assert not page.runner.busy
    assert deletions.PREFIX not in str(originals(s3))


# Several folders at once


def ticked_folders(page: Page, *folders: str, keys: tuple[str, ...] = ()) -> Any:
    with catalog.open_read_only() as cat:
        found = [cat.object_by_key(key, BUCKET) for key in keys]
        files = [shown.reference(one) for one in found if one]
    fields = {"csrf": page.csrf, "back": "/browse", "folder": list(folders), "file": files}
    return page.client.post("/delete/files", data=fields)


def make_folders(s3: Any, *names: str) -> None:
    for name in names:
        with catalog.open_catalog() as cat:
            planned = moves.plan_new(cat, BUCKET, moves.TOP, name)
        moves.run(planned, s3=s3)


def test_folders_and_a_file_are_deleted_together(s3: Any) -> None:
    add(s3, "data/docs/a.txt")
    make_folders(s3, "Empty")
    page = Page(s3)
    answer = ticked_folders(page, "trips/Samui", "phone", "Empty", keys=("data/docs/a.txt",))
    text = said(answer.text)
    assert "Delete 3 folders and 1 file 3 files" in text
    assert "Folders: trips/Samui, phone, Empty" in text
    assert "3 files, 15 bytes, leave the archive for good." in text  # b.jpg was in both folders
    assert "Empty : this folder is empty and goes too." in text.replace("Empty:", "Empty :")
    form = fields_of(answer.text)
    assert form["folder"] == ["trips/Samui", "phone", "Empty"] and len(form["file"]) == 1
    assert page.confirm(form, "").status_code == 400
    assert page.confirm(form).status_code == 303
    result = page.get("/delete/run").text
    assert "Deleted: 3 folders and 1 file 3 files left the archive." in said(result)
    assert 'href="/browse"' in result
    assert originals(s3) == [KEEP] and places() == ["trips/keep.jpg"]
    with catalog.open_read_only() as cat:
        assert cat.folders(BUCKET) == []


def test_what_stays_when_one_of_two_places_goes(s3: Any) -> None:
    make_folders(s3, "Empty")
    page = Page(s3)
    add(s3, "data/docs/a.txt", "work/a.txt")
    answer = ticked_folders(page, "docs", "Empty")
    text = said(answer.text)
    assert "Only its place in what you delete goes." in text
    assert "Delete from these folders" in answer.text
    assert page.confirm(fields_of(answer.text), "").status_code == 303
    assert "work/a.txt" in places()


def test_one_folder_of_several_cannot_be_shown_again_alone(s3: Any) -> None:
    """ "Delete the rest" must not lead to the plan of only one of them."""
    page = Page(s3, wait=True)
    assert page.confirm(fields_of(ticked_folders(page, "trips", "phone").text)).status_code == 303
    page.client.post("/delete/stop", data={"csrf": page.csrf})
    page.waiting.pop()()
    text = page.get("/delete/run").text
    assert "Not deleted: 2 folders" in said(text) and "Look at it again" not in text


def test_only_empty_folders_are_removed_without_a_delete(s3: Any) -> None:
    make_folders(s3, "One", "Two")
    page = Page(s3)
    answer = ticked_folders(page, "One", "Two")
    text = said(answer.text)
    assert answer.status_code == 200 and "Remove 2 empty folders" in text
    assert "No file is in them, so nothing leaves the archive." in text
    assert 'action="/move/remove"' in answer.text and 'action="/delete/run"' not in answer.text
    assert answer.text.count('type="hidden" name="folder"') == 2
    assert ticked_folders(page, "One", "nowhere").status_code == 404
    assert ticked_folders(page).status_code == 404
