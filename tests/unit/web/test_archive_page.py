# SPDX-License-Identifier: Apache-2.0
"""The archive pages: specs/archive-page and the CSRF check of specs/local-web-server.

Runs use a runner that does the work at once (no thread), fake keep-awake, moto and temporary
folders. One test uses the real worker thread.
"""

from __future__ import annotations

import errno
import json
import os
import re
import stat
import subprocess
import sys
import threading
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from html import escape, unescape
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, parse_qsl, quote, urlencode

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from icedepot.core import (
    archive,
    archive_delete,
    archive_job,
    auth,
    awake,
    catalog,
    destination,
    health,
    marker,
    media,
    moves,
    place_delete,
    plan,
    reveal,
    reviews,
    scanner,
    storage,
    sync,
)
from icedepot.core import status as core_status
from icedepot.web import archive as web_archive
from icedepot.web import folder_field, review_list
from icedepot.web.app import create_app
from icedepot.web.catalog_sync import CatalogSyncer
from icedepot.web.security import csrf_ok, csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, emulate_checksums, make_bucket
from tests.unit.web.conftest import PORT
from tests.unit.web.test_shell import own

Overview = archive_job.OverviewProvider


def write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


@contextmanager
def no_sleep_change() -> Iterator[awake.Awake]:
    yield awake.Awake(awake.State.NOT_AVAILABLE)


def new_job(folder: Path, into: str | None) -> archive_job.ArchiveJob:
    return archive_job.ArchiveJob(folder, into, keep_awake=no_sleep_change)


def at_once(work: Any) -> None:
    work()


# The forms about one review name it, and an upload names the plan its page showed.
ABOUT_A_REVIEW = ("upload", "stop", "pause", "resume", "speed", "remove", "again", "show-folder")


class Page:
    """A signed-in browser tab on a test server."""

    def __init__(
        self,
        overview: Overview,
        *,
        start: web_archive.Start = at_once,
        system: str = "linux",
        pick_folder: web_archive.FolderPicker = lambda: None,
        pick_files: web_archive.FilesPicker = list,
        last_drag: web_archive.DragReader = list,
        show_folder: reveal.Run = lambda folder, system: pytest.fail("shown"),
    ) -> None:
        self.settings = ServerSettings(port=PORT)
        self.runner = web_archive.ArchiveRunner(overview, start=start, new_job=new_job)
        app = create_app(
            self.settings,
            overview=overview,
            runner=self.runner,
            system=system,
            pick_folder=pick_folder,
            pick_files=pick_files,
            last_drag=last_drag,
            show_folder=show_folder,
        )
        self.client = TestClient(app, base_url=f"http://127.0.0.1:{PORT}", follow_redirects=False)
        self.client.cookies.set(TOKEN_COOKIE, self.settings.token)
        self.csrf = csrf_token(self.settings.token)

    def get(self, url: str) -> Any:
        return self.client.get(url)

    def post(self, url: str, **fields: str) -> Any:
        """Send a form, with what the page of the latest review puts in it."""
        review = self.runner.current
        if review is not None and url.removeprefix("/archive/") in ABOUT_A_REVIEW:
            fields = {"id": str(review.id), "shown": review.job.view().shown, **fields}
        return self.client.post(url, data={"csrf": self.csrf, **fields})

    def text(self, url: str) -> str:
        response = self.get(url)
        assert response.status_code == 200, response.text
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", own(response.text)))


@pytest.fixture
def session() -> Iterator[boto3.Session]:
    with mock_aws():
        boto_session = boto3.Session(region_name=REGION)
        make_bucket(boto_session.client("s3"))
        emulate_checksums(boto_session)
        yield boto_session


def ready(session: boto3.Session, results: list[health.Result] | None = None) -> Overview:
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot")
    connection = auth.Connection(auth.SignIn.READY, REGION, identity, session=session)
    overview = core_status.Overview(connection, fakes.all_ok() if results is None else results)
    return lambda: overview


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    root = tmp_path / "2019"
    write(root / "a.jpg", b"0123456789")
    write(root / "trip" / "b.jpg", b"0123456789")
    write(root / "c.txt", b"abc")
    return root


def data_keys(session: boto3.Session) -> list[str]:
    listed = session.client("s3").list_objects_v2(Bucket=BUCKET, Prefix="data/")
    return sorted(item["Key"] for item in listed.get("Contents", []))


# --- The form ---------------------------------------------------------------------


def test_archive_form() -> None:
    page = Page(fakes.overview())
    response = page.get("/archive")
    assert response.status_code == 200
    html = response.text
    assert 'action="/archive/plan"' in html
    assert f'name="csrf" value="{page.csrf}"' in html
    assert "never deletes files on your computer" in html
    assert 'formaction="/archive/browse"' in html
    assert "Choose in Finder" not in html
    scripts = re.findall(r"(?i)<script[^>]*>", html)
    assert scripts == ['<script src="/static/folder-field.js" defer>']


def test_form_keeps_a_chosen_folder() -> None:
    page = Page(fakes.overview())
    assert 'value="/photos/2019"' in page.get("/archive?folder=/photos/2019").text


# What the form sends when the name of the folder is not kept: every choice of it.
AS_TYPED = {
    "preview_size": str(media.DEFAULT_PHOTO_SIZE),
    "clip_length": str(media.DEFAULT_CLIP_SECONDS),
}


def asked(page: Page, typed: str = "", **more: str) -> dict[str, Any]:
    """What the script of the folder field gets."""
    found = page.client.get("/archive/folders", params={"typed": typed, **more})
    assert found.status_code == 200, found.text
    return dict(found.json())


def suggested(page: Page, typed: str = "") -> list[str]:
    return [one["path"] for one in asked(page, typed)["folders"]]


def test_the_folder_field_is_in_sight() -> None:
    html = Page(fakes.overview()).get("/archive").text
    assert html.index('name="into"') < html.index('name="keep_name"') < html.index("<details")
    assert 'name="keep_name" value="1" checked' in html
    assert "collection" not in html.lower()


def the_box(html: str) -> str:
    """The box that keeps the name, as a screen reader says it."""
    [label] = re.findall(r"<label[^>]*><input[^>]*keep_name.*?</label>", html, re.DOTALL)
    return " ".join(unescape(re.sub(r"<[^>]+>", "", label)).split())


def test_the_two_folders_are_told_apart(folder: Path) -> None:
    page = Page(fakes.overview())
    first = page.get("/archive").text
    assert the_box(first) == "Put it in its own subfolder, name of the folder"
    chosen = page.get(f"/archive?{urlencode({'folder': str(folder), 'into': 'photo'})}").text
    assert ">On your computer: folder or file to archive</label>" in chosen
    assert ">Save it in this IceDepot folder</label>" in chosen
    assert the_box(chosen) == "Put it in its own subfolder, 2019"
    assert "Will be saved in <strong>photo / 2019</strong>" in chosen
    # The line cannot follow without the script, and says so.
    [without] = re.findall(r'<noscript><p class="hint">(.*?)</p>', chosen)
    assert "The review shows the folder" in without


def test_the_words_for_chosen_files(folder: Path) -> None:
    page = Page(fakes.overview())
    names = {"folder": str(folder), "file": ["a.jpg", "c.txt"]}
    two = page.get(f"/archive?{urlencode(names, doseq=True)}").text
    assert ">On your computer: folder of the files</label>" in two
    assert ">Save them in this IceDepot folder</label>" in two
    assert the_box(two) == "Put them in their own subfolder, 2019"
    one = page.get(f"/archive?{urlencode({'folder': str(folder), 'file': 'a.jpg'})}").text
    assert ">Save it in this IceDepot folder</label>" in one


def test_the_name_is_shown_as_text() -> None:
    html = Page(fakes.overview()).get(f"/archive?{urlencode({'folder': '/x/A & <b>B'})}").text
    assert "A &amp; &lt;b&gt;B</span></span></label>" in html
    assert "<b>B" not in html


def test_folders_of_the_archive_are_suggested(
    folder: Path, tmp_path: Path, session: boto3.Session
) -> None:
    page = Page(ready(session))
    assert suggested(page) == []
    page.post("/archive/plan", folder=str(folder), into="photo/")
    page.post("/archive/upload")
    other = tmp_path / "phone"
    write(other / "d.jpg", b"another photo")
    page.post("/archive/plan", folder=str(other), into='Family & "friends"', **AS_TYPED)
    page.post("/archive/upload")

    # A new start: the list of reviews is empty, and the folders come from the catalog.
    later = Page(ready(session))
    for review in later.runner.reviews():
        later.post("/archive/remove", id=str(review.id))
    assert later.runner.reviews() == []
    assert suggested(later) == ['Family & "friends"', "photo", "photo/2019"]
    assert suggested(later, "20") == ["photo/2019"]
    # Between a typed name and what is there, the capital letters are said, never changed.
    offer = asked(later, "Photo", folder="/x/2020")["line"]["offer"]
    assert (offer["button"], offer["typed"], offer["keep"]) == ("Use photo/2020", "photo", True)

    more = tmp_path / "camera"
    write(more / "e.jpg", b"one more photo")
    later.post("/archive/plan", folder=str(more), into='Family & "friends"', **AS_TYPED)
    later.post("/archive/upload")
    assert data_keys(session) == [
        'data/Family & "friends"/d.jpg',
        'data/Family & "friends"/e.jpg',
        "data/photo/2019/a.jpg",
        "data/photo/2019/c.txt",
    ]


def test_folders_under_review_are_suggested(folder: Path, tmp_path: Path) -> None:
    page = Page(fakes.overview())
    page.post("/archive/plan", folder=str(folder), into="Trips")
    other = tmp_path / "phone"
    write(other / "d.jpg", b"another photo")
    page.post("/archive/plan", folder=str(other))
    assert suggested(page) == ["phone", "Trips", "Trips/2019"]


def test_many_folders(monkeypatch: pytest.MonkeyPatch) -> None:
    many = {f"photo {n:02}": n for n in range(20)}
    monkeypatch.setattr(destination, "known", lambda *_: many)
    found = asked(Page(fakes.overview()), "photo")
    assert [one["files"] for one in found["folders"]][:3] == ["0 files", "1 file", "2 files"]
    assert (len(found["folders"]), found["more"]) == (8, "12 more, keep typing")


@pytest.mark.parametrize(
    ("typed", "keep", "folder", "path", "new", "note"),
    [
        ("photo", "1", "/x/2016", "photo/2016", True, ""),
        ("photo", "0", "/x/2016", "photo", False, "This folder has 1,234 files."),
        ("", "1", "/x/2016/", "2016", True, ""),
        ("photo", "1", "", "photo/…", False, "the name of the folder you choose"),
        ("", "1", "", "…", False, "the name of the folder you choose"),
        ("empty", "0", "", "empty", False, "no files yet"),
    ],
)
def test_the_line_below_the_field(
    monkeypatch: pytest.MonkeyPatch,
    typed: str,
    keep: str,
    folder: str,
    path: str,
    new: bool,
    note: str,
) -> None:
    monkeypatch.setattr(destination, "known", lambda *_: {"photo": 1234, "empty": 0})
    line = asked(Page(fakes.overview()), typed, keep=keep, folder=folder)["line"]
    assert (line["shown"], line["new"], line["problem"]) == (path.replace("/", " / "), new, "")
    assert note in line["note"]


def test_the_name_that_is_kept(folder: Path) -> None:
    page = Page(fakes.overview())
    assert asked(page)["name"] == ""
    assert asked(page, folder=str(folder))["name"] == "2019"
    # A file, or ticked files, keep the name of the folder they are in.
    assert asked(page, folder=str(folder / "a.jpg"))["line"]["shown"] == "2019"
    assert asked(page, folder=str(folder), files="1")["line"]["shown"] == "2019"
    twice = asked(page, "photo/2019", folder=str(folder))["line"]["offer"]
    assert (twice["button"], twice["typed"], twice["keep"]) == ("Use photo/2019", "photo", True)
    page.post("/archive/plan", folder=str(folder), file="a.jpg", into="photo")
    assert [review.request.into for review in page.runner.reviews()] == ["photo/2019"]


def test_the_form_opens_without_a_readable_catalog(folder: Path) -> None:
    def busy() -> catalog.Catalog:
        raise catalog.CatalogError("locked")

    assert web_archive.archived_before(busy, "/x/2016") == ([], "")
    assert folder_field.folders_there(busy, ["Trips/2019"]) == {"Trips/2019": 0, "Trips": 0}


# What a browser sends for the name and the choices of the form, and the address that keeps them.
CHOICES = {
    "into": "Été & co",
    "preview_size": "1024",
    "clips": "1",
    "clip_length": "10",
}
KEPT = "into=%C3%89t%C3%A9+%26+co&keep_name=0&previews=0&preview_size=1024&clip_length=10"


def holds_the_choices(html: str) -> bool:
    boxes = re.findall(r'name="(\w+)" value="(\w+)" checked', html)
    return 'value="Été &amp; co"' in html and boxes == [
        ("preview_size", "1024"),
        ("clips", "1"),
        ("clip_length", "10"),
    ]


def test_what_is_in_the_form_is_kept_with_a_dialog(folder: Path) -> None:
    page = Page(
        fakes.overview(),
        system="darwin",
        pick_folder=lambda: str(folder),
        pick_files=lambda: [str(folder / "a.jpg")],
    )
    where = f"/archive?folder={quote(str(folder), safe='')}"
    assert page.post("/archive/pick", **CHOICES).headers["location"] == f"{where}&{KEPT}"
    chosen = page.post("/archive/pick-files", **CHOICES).headers["location"]
    assert chosen == f"{where}&file=a.jpg&{KEPT}"
    html = page.get(chosen).text
    assert holds_the_choices(html)
    # Also when the whole folder is taken after all.
    whole = re.search(r'href="([^"]*)">Archive the whole folder instead', html)
    assert whole is not None
    assert holds_the_choices(page.get(unescape(whole[1])).text)


def test_what_is_in_the_form_is_kept_with_a_drop(folder: Path) -> None:
    page = Page(fakes.overview(), system="darwin", last_drag=lambda: [str(folder)])
    seen = {"name": "2019", "inside": ["a.jpg", "trip", "c.txt"]}
    dropped = page.post("/archive/drop", items=json.dumps([seen]), **CHOICES)
    assert dropped.headers["location"].endswith(f"2019&{KEPT}")
    refused = page.post("/archive/drop", items="[]", **CHOICES)
    assert refused.status_code == 400
    assert holds_the_choices(refused.text)


def test_what_is_in_the_form_is_kept_in_the_folder_browser(folder: Path) -> None:
    page = Page(fakes.overview())
    assert page.post("/archive/browse").headers["location"] == "/archive/browse"
    assert page.client.post("/archive/browse", data={}).status_code == 403
    first = page.post("/archive/browse", **CHOICES).headers["location"]
    assert first == f"/archive/browse?{KEPT}"
    html = page.get(f"/archive/browse?path={quote(str(folder))}&{KEPT}").text
    expected = dict(parse_qsl(KEPT))
    links = [unescape(link) for link in re.findall(r'href="(/archive[?/][^"]*)"', html)]
    assert len(links) == 4  # back, this folder, up, and the folder inside
    for link in links:
        kept = {name: found for name, [found] in parse_qs(link.partition("?")[2]).items()}
        assert {**kept, **expected} == kept
        if link.startswith("/archive?"):
            assert holds_the_choices(page.get(link).text)
    # The form of the ticked files.
    assert '<input type="hidden" name="into" value="Été &amp; co">' in html
    assert '<input type="hidden" name="keep_name" value="0">' in html
    assert '<input type="hidden" name="previews" value="0">' in html


def test_odd_choices_in_the_address_are_left_out() -> None:
    html = Page(fakes.overview()).get("/archive?preview_size=9&clip_length=x&clips=0").text
    assert 'name="preview_size" value="512" checked' in html
    long = Page(fakes.overview()).get(f"/archive?into={'x' * 9000}").text
    assert f'value="{"x" * folder_field.MAX_TYPED}"' in long


def test_enter_in_the_form_does_not_open_a_dialog() -> None:
    """Enter presses the first button of the form, wherever that is in the page."""
    for system in ("darwin", "linux"):
        html = Page(fakes.overview(), system=system).get("/archive").text
        first = next(b for b in re.findall(r"<button[^>]*>", html) if 'form="archive-form"' in b)
        assert "formaction" not in first
        assert 'aria-hidden="true"' in first


@pytest.mark.parametrize("name", ["a/../b", "..", "x" * 256, "a\u200bb"])
def test_a_name_that_cannot_be_used_is_refused_in_the_form(folder: Path, name: str) -> None:
    page = Page(fakes.overview())
    response = page.post("/archive/plan", folder=str(folder), into=name)
    assert response.status_code == 400
    assert "The name of a folder can" in response.text or "cannot be the name" in response.text
    assert page.runner.reviews() == []


def test_no_name_at_all_is_refused_in_the_form(folder: Path) -> None:
    page = Page(fakes.overview())
    response = page.post("/archive/plan", folder=str(folder), into=" / ", **AS_TYPED)
    assert response.status_code == 400
    assert "Type a folder, or keep the name of the folder you chose." in response.text
    assert page.runner.reviews() == []


@pytest.mark.parametrize(
    ("fields", "typed", "keep", "last"),
    [
        ({"into": "Family", **AS_TYPED}, "Family", False, "Family"),
        ({"into": "photo"}, "photo", True, "photo/2019"),
        ({}, "", True, "2019"),
    ],
)
def test_a_folder_archived_before_goes_to_the_same_folder(
    folder: Path,
    session: boto3.Session,
    fields: dict[str, str],
    typed: str,
    keep: bool,
    last: str,
) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder), **fields)
    page.post("/archive/upload")
    link = f"/archive?{urlencode({'folder': str(folder)})}"
    assert f'href="{escape(link)}"' in page.get("/archive").text
    # However it was chosen: with the link, or once more in a dialog.
    html = page.get(link).text
    assert f'name="into" type="text" value="{typed}"' in html
    assert ('name="keep_name" value="1" checked' in html) == keep
    assert f"This folder went to {last} last time" in html
    # drop.js does not take that along to another folder; a typed path it does.
    assert "data-of-folder" in html
    other = page.get(f"{link}&into=Trips").text
    assert 'value="Trips"' in other and "data-of-folder" not in other
    # For a path typed in the form, the script gets it.
    before = asked(page, folder=str(folder))["before"]
    assert (before["typed"], before["keep"]) == (typed, keep)


@pytest.mark.parametrize("form", ["NFC", "NFD"])
def test_the_name_of_the_folder_is_the_same_request_as_no_name(
    tmp_path: Path, form: Literal["NFC", "NFD"]
) -> None:
    folder = tmp_path / unicodedata.normalize("NFC", "Été")
    write(folder / "a.jpg", b"a photo")
    page = Page(fakes.overview())
    page.post("/archive/plan", folder=str(folder))
    page.post(
        "/archive/plan", folder=str(folder), into=unicodedata.normalize(form, "Été"), **AS_TYPED
    )
    assert len(page.runner.reviews()) == 1
    page.post("/archive/plan", folder=str(folder), into="Family")
    assert [one.request.into for one in page.runner.reviews()] == [None, "Family/Été"]


def test_home_page_links_to_the_archive_page() -> None:
    html = Page(fakes.overview()).get("/").text
    assert 'href="/archive"' in html
    assert "Pre-alpha: not ready for real data yet." in html


# --- CSRF -------------------------------------------------------------------------


def test_csrf_token() -> None:
    token = csrf_token("launch")
    assert csrf_ok("launch", token)
    assert not csrf_ok("launch", "")
    assert not csrf_ok("launch", csrf_token("another"))
    assert token != "launch"


@pytest.mark.parametrize(
    "url",
    [
        "/archive/plan",
        "/archive/upload",
        "/archive/stop",
        "/archive/remove",
        "/archive/again",
        "/archive/go-on",
        "/archive/pause",
        "/archive/resume",
        "/archive/speed",
        "/archive/show-folder",
    ],
)
def test_post_without_csrf_is_refused(url: str, folder: Path) -> None:
    page = Page(fakes.overview())
    for data in ({}, {"csrf": "wrong", "folder": str(folder)}):
        response = page.client.post(url, data=data)
        assert response.status_code == 403
    assert page.runner.job is None


def test_pick_without_csrf_is_refused() -> None:
    page = Page(fakes.overview(), system="darwin", pick_folder=lambda: pytest.fail("opened"))
    assert page.client.post("/archive/pick", data={}).status_code == 403


# --- Folder picking ---------------------------------------------------------------


def test_folder_browser_lists_folders_and_files(tmp_path: Path) -> None:
    (tmp_path / "Photos").mkdir()
    (tmp_path / "apple").mkdir()
    (tmp_path / ".hidden").mkdir()
    write(tmp_path / "file.jpg", b"x")
    page = Page(fakes.overview())
    response = page.get(f"/archive/browse?path={tmp_path}")
    assert response.status_code == 200
    html = response.text
    assert re.findall(r'browse\?path=[^"]+"><svg.*?</svg> ([^<>]+)</a></li>', html) == [
        "apple",
        "Photos",
    ]
    assert '<input type="checkbox" name="file" value="file.jpg">' in html
    assert ".hidden" not in html
    assert f'href="/archive?folder={quote(str(tmp_path))}"' in html
    assert f'href="/archive/browse?path={quote(str(tmp_path.parent))}"' in html


def test_folder_browser_starts_at_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "Pictures").mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert "Pictures</a>" in Page(fakes.overview()).get("/archive/browse").text


def test_folder_browser_missing_folder(tmp_path: Path) -> None:
    text = Page(fakes.overview()).text(f"/archive/browse?path={tmp_path / 'missing'}")
    assert Page(fakes.overview()).get("/archive/browse?path=%00").status_code == 200
    assert "This folder cannot be opened" in text


def test_finder_dialog_on_macos() -> None:
    page = Page(fakes.overview(), system="darwin", pick_folder=lambda: "/Users/me/Pictures/2019")
    assert "Choose in Finder" in page.get("/archive").text
    response = page.post("/archive/pick")
    assert response.status_code == 303
    assert response.headers["location"] == "/archive?folder=%2FUsers%2Fme%2FPictures%2F2019"


def test_finder_dialog_cancelled() -> None:
    page = Page(fakes.overview(), system="darwin", pick_folder=lambda: None)
    response = page.post("/archive/pick", collection="Trips")
    # No new page: the browser stays on the form, with everything typed in it.
    assert (response.status_code, response.content) == (204, b"")


def test_no_folder_dialog_on_linux() -> None:
    page = Page(fakes.overview(), pick_folder=lambda: pytest.fail("opened"))
    assert page.post("/archive/pick").status_code == 404


def test_windows_folder_dialog() -> None:
    page = Page(fakes.overview(), system="win32", pick_folder=lambda: "D:\\Fotos\\été 2019")
    html = page.get("/archive").text
    assert "Choose a folder" in html
    assert "Choose in Finder" not in html
    response = page.post("/archive/pick")
    assert response.status_code == 303
    assert response.headers["location"] == "/archive?folder=D%3A%5CFotos%5C%C3%A9t%C3%A9+2019"


def test_each_system_gets_its_own_dialog() -> None:
    assert web_archive.system_picker("darwin") is web_archive.pick_with_finder
    assert web_archive.system_picker("win32") is web_archive.pick_with_windows_dialog
    assert web_archive.system_picker("linux") is None


def test_pick_with_windows_dialog_runs_powershell(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[list[str], dict[str, Any]]] = []

    class Done:
        def __init__(self, code: int, out: str) -> None:
            self.returncode, self.stdout = code, out

    def run(command: list[str], **kwargs: Any) -> Done:
        calls.append((command, kwargs))
        return Done(0, "C:\\Users\\me\\Pictures\r\n")

    monkeypatch.setattr(web_archive.subprocess, "run", run)
    assert web_archive.pick_with_windows_dialog() == "C:\\Users\\me\\Pictures"
    command, kwargs = calls[0]
    assert command == [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-STA",
        "-Command",
        web_archive.WINDOWS_PICK_SCRIPT,
    ]
    assert "shell" not in kwargs
    assert kwargs["encoding"] == "utf-8"
    assert kwargs["timeout"] == web_archive.PICK_TIMEOUT
    assert "FolderBrowserDialog" in web_archive.WINDOWS_PICK_SCRIPT
    assert "UTF8Encoding $false" in web_archive.WINDOWS_PICK_SCRIPT
    monkeypatch.setattr(web_archive.subprocess, "run", lambda *a, **k: Done(0, "\ufeffD:\\été\n"))
    assert web_archive.pick_with_windows_dialog() == "D:\\été"
    for code, out in ((0, ""), (0, "  \r\n"), (1, "C:\\x")):
        monkeypatch.setattr(
            web_archive.subprocess, "run", lambda *a, c=code, o=out, **k: Done(c, o)
        )
        assert web_archive.pick_with_windows_dialog() is None

    def slow(*_: object, **__: object) -> None:
        raise web_archive.subprocess.TimeoutExpired("powershell.exe", 1)

    monkeypatch.setattr(web_archive.subprocess, "run", slow)
    assert web_archive.pick_with_windows_dialog() is None


def test_windows_drives_from_mask() -> None:
    assert web_archive.windows_drives(0) == []
    assert web_archive.windows_drives(0b1100) == ["C:\\", "D:\\"]
    assert web_archive.windows_drives(1 << 25 | 1) == ["A:\\", "Z:\\"]


def test_logical_drives_is_zero_off_windows() -> None:
    if sys.platform != "win32":
        assert web_archive._logical_drives() == 0
    else:
        assert web_archive._logical_drives() & 0x3FFFFFF


def test_folder_browser_lists_drives_on_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(web_archive, "_logical_drives", lambda: 0b10100)
    html = Page(fakes.overview(), system="win32").get(f"/archive/browse?path={tmp_path}").text
    assert "Drives:" in html
    assert 'href="/archive/browse?path=C%3A%5C"' in html
    assert 'href="/archive/browse?path=E%3A%5C"' in html


def test_folder_browser_drive_list_failure_is_quiet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> int:
        raise OSError("no drives")

    monkeypatch.setattr(web_archive, "_logical_drives", broken)
    html = Page(fakes.overview(), system="win32").text(f"/archive/browse?path={tmp_path}")
    assert "Drives:" not in html
    assert "Archive this folder" in html


def test_folder_browser_lists_no_drives_elsewhere(tmp_path: Path) -> None:
    assert "Drives:" not in Page(fakes.overview()).text(f"/archive/browse?path={tmp_path}")


def test_pick_with_finder_runs_osascript(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    class Done:
        def __init__(self, code: int, out: str) -> None:
            self.returncode, self.stdout = code, out

    def run(command: list[str], **kwargs: Any) -> Done:
        calls.append(command)
        assert "shell" not in kwargs
        return Done(0, "/Users/me/Pictures/\n")

    monkeypatch.setattr(web_archive.subprocess, "run", run)
    assert web_archive.pick_with_finder() == "/Users/me/Pictures/"
    assert calls == [["/usr/bin/osascript", "-e", web_archive.PICK_SCRIPT]]
    monkeypatch.setattr(web_archive.subprocess, "run", lambda *a, **k: Done(1, ""))
    assert web_archive.pick_with_finder() is None

    def missing(*_: object, **__: object) -> None:
        raise FileNotFoundError("osascript")

    monkeypatch.setattr(web_archive.subprocess, "run", missing)
    assert web_archive.pick_with_finder() is None


# --- Drag and drop ------------------------------------------------------------------


def dropped_on(page: Page, *items: dict[str, Any]) -> Any:
    return page.post("/archive/drop", items=json.dumps(items))


def file_seen(path: Path) -> dict[str, Any]:
    """What drop.js sends for a file."""
    found = path.stat()
    return {
        "name": path.name,
        "size": found.st_size,
        "modified": found.st_mtime_ns // 10**6,
    }


def test_drop_a_folder(folder: Path) -> None:
    page = Page(fakes.overview(), system="darwin", last_drag=lambda: [str(folder)])
    html = page.get("/archive").text
    assert "/static/drop.js" in html and 'action="/archive/drop"' in html
    response = dropped_on(page, {"name": "2019", "inside": ["a.jpg", "trip", "c.txt"]})
    assert response.status_code == 303
    assert response.headers["location"] == f"/archive?folder={quote(str(folder), safe='')}"


def test_drop_files(folder: Path) -> None:
    dragged = [str(folder / "a.jpg"), str(folder / "c.txt")]
    page = Page(fakes.overview(), system="darwin", last_drag=lambda: dragged)
    response = dropped_on(page, *(file_seen(Path(path)) for path in dragged))
    assert response.headers["location"].endswith("2019&file=a.jpg&file=c.txt")


def test_drop_that_is_not_certain_asks(folder: Path) -> None:
    page = Page(fakes.overview(), system="darwin", last_drag=lambda: [str(folder)])
    response = dropped_on(page, {"name": "2019", "inside": ["other.jpg"]})
    assert response.status_code == 400
    assert "could not tell for certain" in response.text
    assert "Choose in Finder" in response.text
    assert str(folder) not in response.text
    assert page.runner.job is None


def test_drop_a_folder_and_a_file(folder: Path) -> None:
    dragged = [str(folder / "trip"), str(folder / "a.jpg")]
    page = Page(fakes.overview(), system="darwin", last_drag=lambda: dragged)
    response = dropped_on(page, {"name": "trip", "inside": ["b.jpg"]}, file_seen(folder / "a.jpg"))
    assert response.status_code == 400
    assert "Give one folder, or files of one folder" in response.text


def test_drop_is_refused_without_csrf_and_elsewhere() -> None:
    page = Page(fakes.overview(), system="darwin", last_drag=lambda: pytest.fail("read"))
    assert page.client.post("/archive/drop", data={"items": "[]"}).status_code == 403
    for system in ("linux", "win32"):
        page = Page(fakes.overview(), system=system, last_drag=lambda: pytest.fail("read"))
        assert dropped_on(page, {"name": "a"}).status_code == 404
        assert "drop.js" not in page.get("/archive").text


def test_last_drag_reads_the_drag_pasteboard(monkeypatch: pytest.MonkeyPatch) -> None:
    class Done:
        returncode = 0
        stdout = '["/Users/me/a\\nb", "/Users/me/\u00e9t\u00e9"]\n'

    calls: list[list[str]] = []

    def run(command: list[str], **kwargs: Any) -> type[Done]:
        calls.append(command)
        assert "shell" not in kwargs
        return Done

    monkeypatch.setattr(web_archive.subprocess, "run", run)
    assert web_archive.last_drag_on_macos() == ["/Users/me/a\nb", "/Users/me/été"]
    assert calls[0][:4] == ["/usr/bin/osascript", "-l", "JavaScript", "-e"]
    for output in ("", "null", '["/a", null]'):  # nothing dragged, or not a file of this Mac
        Done.stdout = output
        assert web_archive.last_drag_on_macos() == []
    assert web_archive.system_drag_reader("darwin") is web_archive.last_drag_on_macos
    assert web_archive.system_drag_reader("win32") is None


@pytest.mark.skipif(sys.platform != "darwin", reason="the Mac's own drag pasteboard")
def test_last_drag_on_a_real_mac(tmp_path: Path) -> None:
    folder = tmp_path / "été & co"
    folder.mkdir()
    write(folder / "a.jpg", b"x")
    put = """
    ObjC.import("AppKit");
    function run(argv) {
      const board = $.NSPasteboard.pasteboardWithName("Apple CFPasteboard drag");
      board.clearContents;
      const items = argv.slice(1).map(function (path) {
        const url = $.NSURL.fileURLWithPath(path);
        const item = $.NSPasteboardItem.alloc.init;
        const given = argv[0] === "number" ? url.fileReferenceURL : url;
        item.setStringForType(given.absoluteString, "public.file-url");
        return item;
      });
      const line = $(String(board.writeObjects($(items))) + "\\n");
      const out = $.NSFileHandle.fileHandleWithStandardOutput;
      out.writeData(line.dataUsingEncoding($.NSUTF8StringEncoding));
      $.NSRunLoop.currentRunLoop.runUntilDate($.NSDate.dateWithTimeIntervalSinceNow(120));
      delay(120);  // the loop ends at once when nothing is attached to it
    }
    """
    for form in ("path", "number"):  # Finder may give either
        # Like Finder, the program that was dragged from is still there when IceDepot reads.
        # With one that ended at once, this test failed now and then.
        source = subprocess.Popen(  # noqa: S603 - fixed arguments
            ["/usr/bin/osascript", "-l", "JavaScript", "-e", put, form, str(folder)],
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            assert source.stdout is not None
            assert source.stdout.readline().strip() == "true"
            paths = web_archive.last_drag_on_macos()
            if len(paths) != 1:  # say what the system answered
                script = ["/usr/bin/osascript", "-l", "JavaScript", "-e"]
                again = subprocess.run(  # noqa: S603 - fixed arguments
                    [*script, web_archive.LAST_DRAG_SCRIPT],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                pytest.fail(f"{form}: {paths}, then {again}")
        finally:
            source.kill()
            source.communicate()
        [found] = paths
        assert os.path.samefile(found, folder)
        assert os.path.basename(found) == unicodedata.normalize("NFD", folder.name) or (
            os.path.basename(found) == folder.name
        )


# --- Files --------------------------------------------------------------------------


def test_folder_browser_shows_at_most_500_files(tmp_path: Path) -> None:
    for number in range(502):
        write(tmp_path / f"{number:03}.jpg", b"x")
    html = Page(fakes.overview()).get(f"/archive/browse?path={tmp_path}").text
    assert html.count('name="file"') == 500
    assert "2 more files not shown" in html


def test_form_keeps_chosen_files() -> None:
    html = Page(fakes.overview()).get("/archive?folder=/tmp/2019&file=a.jpg&file=b%26c.jpg").text
    assert "2 chosen files, not the rest of the folder" in html
    assert 'name="file" value="a.jpg" checked' in html
    assert 'name="file" value="b&amp;c.jpg" checked' in html
    assert 'href="/archive?folder=/tmp/2019"' in html


def test_file_dialog(folder: Path) -> None:
    write(folder / "c.jpg", b"c")
    chosen = [str(folder / "a.jpg"), str(folder / "c.jpg")]
    page = Page(fakes.overview(), system="darwin", pick_files=lambda: chosen)
    assert "Choose files in Finder" in page.get("/archive").text
    response = page.post("/archive/pick-files")
    assert response.status_code == 303
    where = f"/archive?folder={quote(str(folder), safe='')}&file=a.jpg&file=c.jpg"
    assert response.headers["location"] == where


def test_file_dialog_cancelled_or_refused(folder: Path, tmp_path: Path) -> None:
    page = Page(fakes.overview(), system="win32")
    assert page.post("/archive/pick-files").status_code == 204
    assert page.client.post("/archive/pick-files", data={}).status_code == 403
    assert Page(fakes.overview()).post("/archive/pick-files").status_code == 404
    write(tmp_path / "other.jpg", b"x")
    apart = [str(folder / "a.jpg"), str(tmp_path / "other.jpg")]
    response = Page(fakes.overview(), system="darwin", pick_files=lambda: apart).post(
        "/archive/pick-files"
    )
    assert response.status_code == 400
    assert "different folders" in response.text


def test_file_dialog_with_too_many_files(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(web_archive, "MAX_CHOSEN_URL", 10)
    chosen = [str(folder / "a.jpg")]
    page = Page(fakes.overview(), system="darwin", pick_files=lambda: chosen)
    response = page.post("/archive/pick-files")
    assert response.status_code == 400
    assert "Too many files" in response.text


def test_file_dialogs_read_one_path_per_line(monkeypatch: pytest.MonkeyPatch) -> None:
    class Done:
        returncode = 0
        stdout = "/Users/me/a b.jpg\n/Users/me/c.jpg\n\n"

    monkeypatch.setattr(web_archive.subprocess, "run", lambda *_, **__: Done())
    assert web_archive.pick_files_with_finder() == ["/Users/me/a b.jpg", "/Users/me/c.jpg"]
    Done.stdout = "\ufeffC:\\a.jpg\r\nC:\\b.jpg\r\n"
    assert web_archive.pick_files_with_windows_dialog() == ["C:\\a.jpg", "C:\\b.jpg"]
    Done.returncode = 1
    assert web_archive.pick_files_with_finder() == []
    assert web_archive.system_files_picker("linux") is None


def test_archive_chosen_files_from_the_page(folder: Path, session: boto3.Session) -> None:
    page = Page(ready(session))
    response = page.client.post(
        "/archive/plan", data={"csrf": page.csrf, "folder": str(folder), "file": ["a.jpg"]}
    )
    assert response.headers["location"] == "/archive"
    assert "1 chosen file, 10 bytes" in page.text("/archive/run")
    page.post("/archive/upload")
    assert data_keys(session) == ["data/2019/a.jpg"]
    text = page.text("/archive/run")
    assert "The whole folder" not in text
    assert "Files safe to delete" in text


def test_no_file_left_ticked_is_never_the_whole_folder(
    folder: Path, session: boto3.Session
) -> None:
    page = Page(ready(session))
    form = page.get(f"/archive?folder={quote(str(folder))}&file=a.jpg").text
    assert '<input type="hidden" name="offered" value="a.jpg">' in form
    response = page.post("/archive/plan", folder=str(folder), offered="a.jpg")
    assert response.status_code == 400
    assert web_archive.NO_FILE_TICKED in response.text
    # The file is still offered, with its box as the person left it.
    assert '<input type="checkbox" name="file" value="a.jpg">' in response.text
    assert page.get("/archive/run").status_code == 303  # no plan was started


def test_type_the_path_of_one_file(folder: Path, session: boto3.Session) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder / "a.jpg"))
    page.post("/archive/upload")
    assert data_keys(session) == ["data/2019/a.jpg"]


def test_plan_of_a_missing_file(folder: Path) -> None:
    response = Page(fakes.overview()).post("/archive/plan", folder=str(folder), file="gone.jpg")
    assert response.status_code == 400
    assert 'name="file" value="gone.jpg" checked' in response.text


# --- Plan ---------------------------------------------------------------------------


def test_plan_shows_counts_and_cost_and_uploads_nothing(
    folder: Path, session: boto3.Session
) -> None:
    page = Page(ready(session))
    response = page.post("/archive/plan", folder=str(folder))
    assert response.status_code == 303
    assert response.headers["location"] == "/archive"
    text = page.text("/archive/run")
    assert "To upload 13 bytes 2 files" in text
    assert "Copies, stored once 1 inside this folder" in text
    assert "What it costs" in text
    assert "Upload, once under $0.01" in text
    assert "Upload 2 files for under $0.01" in text
    assert f"Goes to Deep Archive in {BUCKET}" in text
    assert "at least 180 days" in text
    assert "Nothing has been uploaded yet." in text
    assert 'http-equiv="refresh"' not in page.get("/archive/run").text
    assert data_keys(session) == []
    with catalog.open_read_only() as cat:
        assert cat.object_count() == 0


def test_plan_with_a_folder_of_the_archive(folder: Path) -> None:
    page = Page(fakes.overview())
    page.post("/archive/plan", folder=str(folder), into="Trips")
    text = page.text("/archive/run")
    assert "Review Trips/2019" in text
    assert "Will be saved in Trips / 2019" in text


def test_the_review_says_what_stays_elsewhere(
    folder: Path, tmp_path: Path, session: boto3.Session
) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    page.post("/archive/plan", folder=str(folder), into="photo")
    text = page.text("/archive/run")
    assert "3 files are in your archive already, in another place." in text
    assert "To show them in photo/2019, use Move in Folders" in text
    assert "Review photo/2019" in text and "Will be saved in" not in text


def test_the_review_says_which_files_get_a_number(
    folder: Path, tmp_path: Path, session: boto3.Session
) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder), into="photo", **AS_TYPED)
    page.post("/archive/upload")
    other = tmp_path / "phone"
    write(other / "a.jpg", b"another photo")
    page.post("/archive/plan", folder=str(other), into="photo", **AS_TYPED)
    text = page.text("/archive/run")
    assert "1 file has the name of a file with other content in photo. Nothing is replaced" in text
    assert "a.jpg -&gt; data/photo/a (2).jpg" in page.get("/archive/run").text
    page.post("/archive/upload")
    assert data_keys(session) == ["data/photo/a (2).jpg", "data/photo/a.jpg", "data/photo/c.txt"]


def test_plan_of_a_missing_folder(tmp_path: Path) -> None:
    page = Page(fakes.overview())
    response = page.post("/archive/plan", folder=str(tmp_path / "missing"))
    assert response.status_code == 400
    assert "is not a folder or a file on this computer" in response.text
    assert page.runner.job is None


def test_plan_needs_a_folder() -> None:
    response = Page(fakes.overview()).post("/archive/plan", folder="  ")
    assert response.status_code == 400
    assert "Choose a folder or files to archive." in response.text


def test_run_page_without_a_run_goes_to_the_form() -> None:
    response = Page(fakes.overview()).get("/archive/run")
    assert response.status_code == 303
    assert response.headers["location"] == "/archive"


def test_start_over_drops_the_plan(folder: Path, session: boto3.Session) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    response = page.post("/archive/remove")
    assert response.headers["location"] == "/archive"
    assert page.runner.job is None
    assert page.post("/archive/upload").status_code == 409
    assert data_keys(session) == []


# --- Upload -------------------------------------------------------------------------


def test_upload_shows_result_report_and_note(folder: Path, session: boto3.Session) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    response = page.post("/archive/upload")
    assert response.status_code == 303
    text = page.text("/archive/run")
    assert "Archived and verified: 2 files, 13 bytes." in text
    assert "Recorded as other paths of archived files: 1 file." in text
    assert "Manifest written: _manifests/" in text
    assert "Catalog snapshot saved" in text
    assert "Archived, verified and unchanged: 3 files, 23 bytes." in text
    assert "The whole folder is safe to delete" in text
    assert str(folder) in text
    assert "IceDepot did not delete anything and never will." in text
    assert data_keys(session) == ["data/2019/a.jpg", "data/2019/c.txt"]
    assert marker.load(session.client("s3"), BUCKET).marker.lock is None
    assert sorted(p.name for p in folder.rglob("*")) == ["a.jpg", "b.jpg", "c.txt", "trip"]

    note = page.get("/archive/note")
    assert note.status_code == 200
    assert note.headers["content-type"].startswith("text/plain")
    assert note.headers["content-disposition"] == 'attachment; filename="where-did-my-files-go.txt"'
    assert "a.jpg" in note.text
    assert not list(folder.parent.rglob(web_archive.NOTE_NAME))  # IceDepot wrote no file

    # The plan was carried out: a second press uploads nothing.
    assert page.post("/archive/upload").status_code == 409


def delete_from_the_archive(session: boto3.Session, *folders: str) -> None:
    """Delete folders of the archive for good, as the delete page does."""
    s3 = session.client("s3")
    with catalog.open_read_only() as cat:
        wanted = place_delete.plan(cat, BUCKET, folders=[moves.parse(name) for name in folders])
    done = place_delete.run(wanted, s3=s3, admin_s3=s3, confirmed=True)
    assert done.result.deleted


def on_another_computer(session: boto3.Session, folder: Path, *deleted: str) -> None:
    """Another computer, with its data in ``folder``, deletes folders from the archive."""
    folder.mkdir()
    with pytest.MonkeyPatch.context() as other:
        other.setenv("ICEDEPOT_DATA_DIR", str(folder))
        assert sync.sync(session.client("s3"), BUCKET).action is sync.Action.DOWNLOADED
        delete_from_the_archive(session, *deleted)


def test_what_another_computer_deleted_is_not_called_safe(
    folder: Path, session: boto3.Session, tmp_path: Path
) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    page.get("/")
    assert "The whole folder is safe to delete" in page.text("/archive/run")
    on_another_computer(session, tmp_path / "other computer", "2019")
    assert data_keys(session) == []
    note = page.get("/archive/note").text  # the note looks too, also when it is opened first
    assert "Files listed: 0 " in note and "Not checked" not in note
    text = page.text("/archive/run")
    assert "safe to delete</h2>" not in page.get("/archive/run").text
    assert "Nothing in this folder is safe to delete now." in text
    assert "a.jpg: not archived" in text and "Not checked against the archive" not in text


@pytest.mark.parametrize("why", ["error", "busy", "signed out", "other account"])
def test_a_catalog_that_could_not_be_synced_is_said_beside_safe_to_delete(
    folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    seen = [ready(session)()]
    page = Page(lambda: seen[0])
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    assert "Not checked against the archive just now." not in page.text("/archive/run")
    if why == "error":

        def fails(*_: object, **__: object) -> sync.SyncResult:
            raise sync.SyncError("the bucket could not be read")

        monkeypatch.setattr(sync, "look", fails)
    elif why == "busy":  # something is new, and another folder is being uploaded
        monkeypatch.setattr(sync, "look", lambda *_: False)
        assert page.runner._claim()
    elif why == "signed out":
        seen[0] = fakes.overview()()
        page.get("/")
    else:
        identity = auth.Identity("210987654321", "arn:aws:sts::210987654321:user/x")
        other = auth.Connection(auth.SignIn.READY, REGION, identity, session=session)
        seen[0] = core_status.Overview(other, fakes.all_ok())
        page.runner.tell(lambda found: None)
        monkeypatch.setattr(sync, "sync", lambda *_: pytest.fail("another account"))
        with pytest.MonkeyPatch.context() as quiet:
            quiet.setattr(CatalogSyncer, "start_when_old", lambda *_: None)
            page.get("/")
    text = page.text("/archive/run")
    assert "The whole folder is safe to delete" in text
    line = f"This computer's catalog last matched the bucket {BUCKET} today, "
    assert f"Not checked against the archive just now. {line}" in unescape(text)
    assert "on another computer since then may still be listed as safe to delete" in text
    note = re.sub(r"\s+", " ", page.get("/archive/note").text)
    assert f"This computer's catalog last matched the bucket {BUCKET} at 20" in note


def test_a_folder_is_checked_while_another_one_uploads(
    folder: Path, session: boto3.Session
) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    assert page.runner._claim()
    text = page.text("/archive/run")
    assert "The whole folder is safe to delete" in text and "Not checked against" not in text


def test_a_delete_cut_off_on_another_computer_counts(
    folder: Path, session: boto3.Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its files are gone, and no catalog says so yet: only the deletion record does."""
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")

    def cut_off(*_: object, **__: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as killed, pytest.raises(KeyboardInterrupt):
        killed.setattr(sync, "save_under_lock", cut_off)
        killed.setattr(archive_delete, "release_lock", lambda *_: None)
        on_another_computer(session, tmp_path / "other computer", "2019")
    assert data_keys(session) == []
    for held in marker._AT_WORK.held():  # it was another process
        marker._AT_WORK.remove(held)
    marker._OURS.clear()
    text = page.text("/archive/run")  # its lock is still there
    assert "Not checked against the archive just now." in text
    found = marker.load(session.client("s3"), BUCKET).marker.lock
    assert found is not None
    marker.remove_lock(session.client("s3"), BUCKET, found.id, found.expires)
    text = page.text("/archive/run")
    assert "Nothing in this folder is safe to delete now." in text
    assert "Not checked against the archive" not in text


def test_safe_to_delete_is_looked_at_again(folder: Path, session: boto3.Session) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    assert "The whole folder is safe to delete" in page.text("/archive/run")
    assert "Checked today," in page.text("/archive/run")

    write(folder / "c.txt", b"changed")  # and a new file
    write(folder / "new.jpg", b"new")
    text = page.text("/archive/run")
    assert "The whole folder is safe" not in text and "2 files safe to delete" in text
    assert "c.txt: changed since it was archived" in text and "new.jpg: not archived" in text
    note = page.get("/archive/note").text
    assert "a.jpg -> " in note and "c.txt -> " not in note and "new.jpg" not in note

    delete_from_the_archive(session, "2019")
    text = page.text("/archive/run")
    assert "Nothing in this folder is safe to delete now." in text
    assert "2 files were archived and verified" in text  # what the upload did
    assert "a.jpg: not archived" in text and "Keep the note" not in text
    assert " -> " not in page.get("/archive/note").text.partition("Files (path")[2][60:]


def test_safe_to_delete_when_the_folder_is_gone(folder: Path, session: boto3.Session) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    folder.rename(folder.with_name("moved"))
    text = page.text("/archive/run")
    assert "is not on this computer any more" in text and "See it in the library" in text
    assert "is safe to delete" not in text and "Keep the note" not in text
    note = page.get("/archive/note")
    assert note.status_code == 404 and "is not on this computer any more" in note.text


def edit_in_place(path: Path, content: bytes) -> None:
    """As some programs do: the same size, and the old date put back."""
    before = path.stat()
    assert len(content) == before.st_size
    path.write_bytes(content)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))


@pytest.mark.parametrize("stopped", [False, True])
def test_an_edit_that_kept_its_date_and_was_not_archived_is_never_safe(
    folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch, stopped: bool
) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    edit_in_place(folder / "c.txt", b"XYZ")
    page.post("/archive/plan", folder=str(folder))
    review = page.runner.current
    assert review is not None and review.job.view().to_do == 1  # it was read again
    original = archive.carry_out

    def stop_at_once(*args: Any, **kwargs: Any) -> Any:
        return original(*args, **{**kwargs, "stop": lambda: True})

    def refuse(*_: Any, **__: Any) -> Any:
        raise storage.StorageError("no connection")

    if stopped:
        monkeypatch.setattr(archive, "carry_out", stop_at_once)
    else:
        monkeypatch.setattr(storage, "upload", refuse)
    page.post("/archive/upload")
    text = page.text("/archive/run")
    assert "The whole folder is safe" not in text
    assert "c.txt: changed since it was archived" in text
    assert "c.txt -> " not in page.get("/archive/note").text

    # An edit after that, which the catalog alone can judge, is not safe either.
    write(folder / "c.txt", b"longer")
    assert "c.txt: changed since it was archived" in page.text("/archive/run")


def test_safe_to_delete_when_the_folder_cannot_be_read(
    folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No permission any more, or a network share that went away."""
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    original = os.stat

    def refused(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        if str(path) == str(folder):
            raise PermissionError(errno.EACCES, "Permission denied")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", refused)
    monkeypatch.setattr(Path, "is_dir", lambda self: stat.S_ISDIR(os.stat(self).st_mode))
    text = page.text("/archive/run")
    assert "could not check what is safe to delete now: the folder cannot be read" in text
    assert "folder is safe to delete" not in text
    note = page.get("/archive/note")
    assert note.status_code == 404 and "the folder cannot be read" in note.text
    assert "Permission denied" not in note.text


def test_safe_to_delete_is_not_claimed_without_the_catalog(
    folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")

    def busy(*_: object) -> catalog.Catalog:
        raise catalog.CatalogBusy("the catalog is in use")

    monkeypatch.setattr(catalog, "open_read_only", busy)
    text = page.text("/archive/run")
    assert "could not check what is safe to delete now: the catalog cannot be read" in text
    assert "Keep the note" not in text


def test_note_before_any_report() -> None:
    assert Page(fakes.overview()).get("/archive/note").status_code == 404


def test_upload_not_signed_in(folder: Path, session: boto3.Session) -> None:
    page = Page(fakes.overview())
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    text = page.get("/archive/run").text
    assert '<a href="/sign-in">Sign in to AWS</a>, then come back here' in text
    assert "Try the upload again" in text
    assert data_keys(session) == []


def test_upload_with_a_bucket_problem(folder: Path, session: boto3.Session) -> None:
    page = Page(ready(session, fakes.one_problem()))
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    text = page.text("/archive/run")
    assert "has a problem" in text
    assert "Turn on all four Block Public Access settings." in text
    assert data_keys(session) == []


def test_upload_while_another_computer_holds_the_lock(folder: Path, session: boto3.Session) -> None:
    marker.acquire(session.client("s3"), BUCKET, device="other-mac")
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    text = page.text("/archive/run")
    assert "If IceDepot is not working on other-mac any more, you can remove its lock" in text
    assert data_keys(session) == []


def test_a_lock_that_could_not_be_given_back(
    folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))

    def refused(*_: object) -> bool:
        raise marker.MarkerError("S3 refused to write icedepot.json (AccessDenied)")

    monkeypatch.setattr(marker.Held, "release", refused)
    page.post("/archive/upload")
    html = page.get("/archive/run").text
    assert "This run could not give its archive lock back." in html
    assert 'href="/unlock">remove the lock</a>' in html


def test_some_files_fail(
    folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    original = archive_job.archive.carry_out

    def changed_meanwhile(*args: Any, **kwargs: Any) -> Any:
        write(folder / "c.txt", b"changed after the last check")
        return original(*args, **kwargs)

    monkeypatch.setattr(archive_job.archive, "carry_out", changed_meanwhile)
    page.post("/archive/upload")
    text = page.text("/archive/run")
    assert "Not archived, left in place: 1 file." in text
    assert "c.txt: not archived" in text
    assert "Not safe to delete: keep these" in text


def test_nothing_to_upload_makes_the_report(folder: Path, session: boto3.Session) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    page.post("/archive/plan", folder=str(folder))
    text = page.text("/archive/run")
    assert "Nothing to upload Every file is already archived" in text
    assert "Make the report" in text
    page.post("/archive/upload")
    assert "The whole folder is safe to delete" in page.text("/archive/run")


# --- The four steps -----------------------------------------------------------------


def current_step(page: Page, url: str) -> str:
    found = re.findall(
        r'aria-current="step">\s*<span class="num">.*?</span> ([^<]+?)\s*</li>',
        page.get(url).text,
        re.DOTALL,
    )
    assert len(found) == 1
    return str(found[0])


def test_each_page_says_its_step(folder: Path, session: boto3.Session) -> None:
    page = Page(ready(session))
    assert current_step(page, "/archive") == "Choose"
    page.post("/archive/plan", folder=str(folder))
    assert current_step(page, "/archive/run") == "Review"
    page.post("/archive/upload")
    assert current_step(page, "/archive/run") == "Clean up"


def test_folders_archived_before_are_offered_again(folder: Path, session: boto3.Session) -> None:
    page = Page(ready(session))
    assert "Archived before" not in page.text("/archive")
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    html = page.get("/archive").text
    assert "Archived before" in html
    assert f'href="/archive?{urlencode({"folder": str(folder)})}"' in html
    # Only while no folder is chosen.
    assert "Archived before" not in page.get(f"/archive?folder={quote(str(folder))}").text


def test_recent_folders_are_local_and_still_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = tmp_path / "here"
    here.mkdir()
    looked: list[str] = []
    real = web_archive.os.path.isdir

    def isdir(path: str) -> bool:
        looked.append(path)
        return real(path)

    sources = [
        str(here),
        str(here),
        str(tmp_path / "gone"),
        "\\\\server\\share",
        "//server/share",
        "\\/server/share",
        "relative/folder",
    ]
    with catalog.open_catalog() as cat:
        for number, source in enumerate(sources):
            cat.start_batch(f"run-{number}", source, "c", BUCKET)
            cat.finish_batch(f"run-{number}", files=1, size=1, report="{}")
    monkeypatch.setattr(web_archive.os.path, "isdir", isdir)
    batches, _ = web_archive.archived_before(catalog.open_read_only, "")
    found = web_archive.recent_folders(batches)
    assert [recent.path for recent in found] == [str(here)]
    assert set(looked) == {str(tmp_path / "gone"), str(here)}


@pytest.mark.parametrize(
    ("system", "path", "local"),
    [
        ("win32", "C:\\Users\\me\\Pictures", True),
        ("win32", "d:/photos", True),
        ("win32", "\\\\server\\share", False),
        ("win32", "\\??\\UNC\\server\\share", False),
        ("win32", "\\\\?\\UNC\\server\\share", False),
        ("win32", "/??/UNC/server/share", False),
        ("win32", "C:relative", False),
        ("win32", "C:\\\\server", False),
        ("darwin", "/Users/me/Pictures", True),
        ("darwin", "/Volumes/Disk/Pictures", True),
        ("darwin", "/net/server/share", False),
        ("darwin", "/NET/server", False),
        ("darwin", "/Network/Servers/server", False),
        ("darwin", "/Users/../net/server", False),
        ("darwin", "/System/Volumes/Data/net/server", False),
        ("linux", "/network-photos", True),
        ("linux", "/net/server/share", False),
        ("linux", "//server/share", False),
        ("linux", "relative", False),
        ("linux", "", False),
    ],
)
def test_only_paths_that_name_no_other_computer_are_local(
    system: str, path: str, local: bool
) -> None:
    assert web_archive.is_local_path(path, system) is local


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/Users/me/Pictures", "/Users/me/Pictures"),
        ("/Volumes/Macintosh HD/Users/me", "/Users/me"),
        ("/Volumes/Macintosh HD/net/server/share", None),
        ("/Volumes/Macintosh HD/NET/server", None),
        ("/Users/me/up/net/server", None),
        ("/Users/me/relative/2019", "/Users/me/Pictures/2019"),
        ("/Users/me/Pictures/../relative/./a", "/Users/me/Pictures/a"),
        ("/Users/me/shortcut", None),
        ("/loop/a", None),
        ("/Users/me/nul\0", None),
    ],
)
def test_links_to_network_folders_are_not_followed(
    monkeypatch: pytest.MonkeyPatch, path: str, expected: str | None
) -> None:
    links = {
        "/Volumes/Macintosh HD": "/",
        "/Users/me/up": "../..",
        "/Users/me/relative": "Pictures",
        "/Users/me/shortcut": "/net/server/share",
        "/loop": "/loop",
    }

    def readlink(there: str) -> str:
        assert not there.lower().startswith("/net/"), "a network folder was looked at"
        if "\0" in there:
            raise ValueError("embedded null byte")
        if there not in links:
            raise OSError("not a link")
        return links[there]

    monkeypatch.setattr(web_archive.os, "readlink", readlink)
    assert web_archive.without_links(path) == expected


@pytest.mark.skipif(sys.platform == "win32", reason="links need rights on Windows")
def test_a_folder_behind_a_link_to_the_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "Macintosh HD"
    root.symlink_to("/")
    assert web_archive.on_this_computer(f"{root}{tmp_path}")
    monkeypatch.setattr(web_archive.os.path, "isdir", lambda path: pytest.fail(path))
    assert not web_archive.on_this_computer(f"{root}/net/server/share")


def entry(size: int, action: plan.Action) -> plan.PlanEntry:
    file = scanner.ScannedFile(str(size), Path(f"/x/{size}"), size, 0)
    return plan.PlanEntry(scanner.HashedFile(file, "0" * 64, size, 0), action, "data/x")


def test_composition_shares_by_size() -> None:
    entries = [
        entry(50, plan.Action.UPLOAD),
        entry(25, plan.Action.ALREADY_ARCHIVED),
        entry(15, plan.Action.DUPLICATE_OF_ARCHIVE),
        entry(10, plan.Action.DUPLICATE_IN_BATCH),
    ]
    shares = web_archive.composition(plan.ArchivePlan("c", entries))
    assert [(s.kind, s.files, s.size, s.start, s.width) for s in shares] == [
        ("upload", 1, 50, 0.0, 50.0),
        ("already", 1, 25, 50.0, 25.0),
        ("copies", 2, 25, 75.0, 25.0),
    ]
    empty = [entry(0, plan.Action.UPLOAD), entry(0, plan.Action.ALREADY_ARCHIVED)]
    shares = web_archive.composition(plan.ArchivePlan("c", empty))
    assert [(s.start, s.width) for s in shares] == [(0.0, 50.0), (50.0, 50.0)]
    assert web_archive.composition(plan.ArchivePlan("c", [])) == []


@pytest.mark.parametrize(
    ("seconds", "text"),
    [
        (None, ""),
        (59, "less than a minute left"),
        (61, "about 2 min left"),
        (3600, "about 1 h 0 min left"),
        (3600 * 2 + 60 * 47, "about 2 h 40 min left"),
        (3600 * 12, "about 12 h left"),
        (86400 * 3, "about 3 days left"),
    ],
)
def test_time_left_in_words(seconds: float | None, text: str) -> None:
    assert web_archive.time_left(seconds) == text


def test_percent_is_100_only_at_the_end() -> None:
    assert review_list.percent(999, 1000) == 99
    assert review_list.percent(1000, 1000) == 100
    assert review_list.percent(0, 0) == 0


def test_show_the_archived_folder(folder: Path, session: boto3.Session) -> None:
    shown: list[tuple[Path, str]] = []
    answer = [True, False]

    def show(path: Path, system: str) -> bool:
        shown.append((path, system))
        return answer.pop(0)

    page = Page(ready(session), system="darwin", show_folder=show)
    assert page.post("/archive/show-folder").status_code == 404  # no run yet
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    assert "Show in Finder" in page.text("/archive/run")
    # A path sent by the browser is ignored.
    response = page.post("/archive/show-folder", folder="/etc")
    assert response.headers["location"] == "/archive/run?id=1"
    assert page.post("/archive/show-folder").headers["location"] == "/archive/run?id=1&shown=no"
    assert shown == [(folder, "darwin")] * 2
    assert "The folder could not be shown." in page.text("/archive/run?shown=no")


def test_no_file_manager_button_on_linux(folder: Path, session: boto3.Session) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    page.post("/archive/upload")
    assert "/archive/show-folder" not in page.get("/archive/run").text
    assert page.post("/archive/show-folder").status_code == 404


# --- Runs in the background ------------------------------------------------------------


class Held:
    """A start function that keeps the work until the test lets it run."""

    def __init__(self) -> None:
        self.work: list[Any] = []

    def __call__(self, work: Any) -> None:
        self.work.append(work)

    def run(self) -> None:
        self.work.pop(0)()


def test_run_page_refreshes_while_running(folder: Path) -> None:
    held = Held()
    page = Page(fakes.overview(), start=held)
    page.post("/archive/plan", folder=str(folder))
    html = page.get("/archive/run").text
    # Without JavaScript the page reloads; with it, only the moving part is replaced.
    assert '<noscript><meta http-equiv="refresh" content="2"></noscript>' in html
    assert 'src="/static/htmx.min.js"' in html
    assert 'hx-get="/archive/run/live?id=1&amp;phase=waiting"' in html
    assert "Waiting for its turn" in page.text("/archive/run")
    held.run()
    assert "htmx" not in page.get("/archive/run").text


def test_live_part(folder: Path) -> None:
    held = Held()
    page = Page(fakes.overview(), start=held)
    assert page.get("/archive/run/live?id=1&phase=waiting").headers["hx-refresh"] == "true"
    page.post("/archive/plan", folder=str(folder))
    part = page.get("/archive/run/live?id=1&phase=waiting")
    assert "hx-refresh" not in part.headers
    assert part.text.lstrip().startswith('<div id="run-live"')
    assert "<html" not in part.text
    assert "Waiting for its turn" in part.text
    assert 'id="run-pill"' in part.text and 'hx-swap-oob="true"' in part.text
    # Another phase, or the end of the run, needs the whole page.
    assert page.get("/archive/run/live?id=1&phase=hashing").headers["hx-refresh"] == "true"
    held.run()
    assert page.get("/archive/run/live?id=1&phase=waiting").headers["hx-refresh"] == "true"


def test_stop_a_plan(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    page = Page(fakes.overview())
    original = scanner.scan

    def stop_meanwhile(*args: Any, **kwargs: Any) -> Any:
        assert "Reading the folder." in page.text("/archive/run")
        assert page.post("/archive/stop").headers["location"] == "/archive/run?id=1"
        assert "Stopping." in page.text("/archive/run")
        return original(*args, **kwargs)

    monkeypatch.setattr(archive_job.scanner, "scan", stop_meanwhile)
    page.post("/archive/plan", folder=str(folder))
    assert "Stopped. Nothing was uploaded" in page.text("/archive/run")
    monkeypatch.undo()
    page.post("/archive/again")
    assert "Review 2019" in page.text("/archive/run")


def test_upload_progress_and_stop(folder: Path, session: boto3.Session) -> None:
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    seen: list[str] = []
    original = archive_job.archive.carry_out

    def watch(*args: Any, **kwargs: Any) -> Any:
        progress = kwargs["progress"]

        def first_then_stop(done: Any) -> None:
            progress(done)
            seen.append(page.text("/archive/run"))
            page.post("/archive/stop")

        kwargs["progress"] = first_then_stop
        return original(*args, **kwargs)

    held = Held()
    page.runner._start = held  # the upload waits for the test
    page.post("/archive/upload")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(archive_job.archive, "carry_out", watch)
        held.run()
    assert "76% 10 bytes of 13 bytes Files done 1 of 3" in seen[0]
    assert "Last file: a.jpg" in seen[0]
    text = page.text("/archive/run")
    assert "Stopped before the end. Files already verified are kept" in text
    assert "Go on with this folder" in text
    assert data_keys(session) == ["data/2019/a.jpg"]


def test_pause_resume_and_speed_limit(folder: Path, session: boto3.Session) -> None:
    """specs/archive-page, "Pause and speed limit on the page"."""
    page = Page(ready(session))
    page.post("/archive/plan", folder=str(folder))
    confirm = page.text("/archive/run")
    assert "Upload speed limit Mbit/s, empty for none" in confirm
    assert "No speed limit." in confirm
    assert page.post("/archive/speed", speed_limit="fast").headers["location"] == (
        "/archive/run?id=1&speed=invalid"
    )
    refused = page.text("/archive/run?speed=invalid")
    assert "The speed limit must be a number of Mbit/s from 0.1 to 10,000." in refused
    assert "No speed limit." in refused
    page.post("/archive/speed", speed_limit="5")
    assert "Uploads are limited to 5 Mbit/s." in page.text("/archive/run")
    job = page.runner.job
    assert job is not None
    assert job.pacer.mbit == 5
    seen: list[str] = []
    original = archive_job.archive.carry_out

    def watch(*args: Any, **kwargs: Any) -> Any:
        progress = kwargs["progress"]
        pacer = kwargs["pacer"]

        def first_then_pause(done: Any) -> None:
            progress(done)
            page.post("/archive/pause")
            seen.append(page.text("/archive/run"))
            page.post("/archive/speed", speed_limit="")

        def wait() -> None:
            if pacer.paused:
                seen.append(page.text("/archive/run"))
                page.post("/archive/resume")
                seen.append(page.text("/archive/run"))

        kwargs["progress"] = first_then_pause
        pacer.wait = wait
        return original(*args, **kwargs)

    held = Held()
    page.runner._start = held
    page.post("/archive/upload")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(archive_job.archive, "carry_out", watch)
        held.run()
    assert "Paused Uploaded 10 bytes of 13 bytes Files done 1 of 3" in seen[0]
    assert "Resume" in seen[0] and "Pause" not in seen[0].replace("Paused", "")
    assert "No speed limit." in seen[1]
    assert "10 bytes of 13 bytes Files done" in seen[2]
    assert "Pause" in seen[2]
    assert job.pacer.mbit is None
    assert not job.view().paused
    assert "Archived and verified: 2 files" in page.text("/archive/run")


def test_unexpected_error_ends_the_run(
    folder: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    page = Page(fakes.overview())

    def broken(*_: object, **__: object) -> None:
        raise ValueError("secret detail /private/path")

    monkeypatch.setattr(archive_job.ArchiveJob, "prepare", broken)
    page.post("/archive/plan", folder=str(folder))
    text = page.text("/archive/run")
    assert "IceDepot stopped on an unexpected error." in text
    # The error's own text stays out of the page, and goes to the log with its traceback.
    assert "secret detail" not in text
    assert "/private/path" not in page.get("/archive/run").text
    [record] = [r for r in caplog.records if r.name == "icedepot.web.runner"]
    assert record.exc_info is not None
    assert "secret detail /private/path" in caplog.text
    assert not page.runner.busy


def test_real_thread_keeps_awake_in_the_worker(folder: Path) -> None:
    threads: list[str] = []

    @contextmanager
    def record() -> Iterator[awake.Awake]:
        threads.append(threading.current_thread().name)
        yield awake.Awake(awake.State.ON)

    settings = ServerSettings(port=PORT)
    runner = web_archive.ArchiveRunner(
        fakes.overview(),
        new_job=lambda f, c: archive_job.ArchiveJob(f, c, keep_awake=record),
    )
    client = TestClient(
        create_app(settings, overview=fakes.overview(), runner=runner),
        base_url=f"http://127.0.0.1:{PORT}",
        follow_redirects=False,
    )
    client.cookies.set(TOKEN_COOKIE, settings.token)
    client.post("/archive/plan", data={"csrf": csrf_token(settings.token), "folder": str(folder)})
    for _ in range(500):
        if not runner.busy:
            break
        threading.Event().wait(0.01)
    assert not runner.busy
    assert runner.job is not None
    assert runner.job.view().phase is archive_job.Phase.PLANNED
    assert threads == ["icedepot-archive"]


class _SlowJob:
    """A plan that runs until it is asked to stop."""

    def __init__(self) -> None:
        self.stopped = threading.Event()
        self.known: dict[str, reviews.Known] = {}

    def wait(self) -> None:
        pass

    def prepare(self, overview: object, alone: object) -> None:
        self.stopped.wait(5)

    def stop(self) -> None:
        self.stopped.set()


def test_runner_wait_until_a_stopped_run_ends(tmp_path: Path) -> None:
    job = _SlowJob()
    runner = web_archive.ArchiveRunner(
        lambda: None,  # type: ignore[arg-type, return-value]
        new_job=lambda folder, into: job,  # type: ignore[arg-type, return-value]
    )
    assert runner.wait(0)  # no run yet
    assert runner.plan(tmp_path, None)
    assert runner.busy
    assert not runner.wait(0.05)
    runner.stop()
    assert runner.wait(5)
    assert not runner.busy


@pytest.mark.parametrize("asks", ["is_file", "is_dir"])
def test_a_path_the_system_refuses_says_why(
    folder: Path, monkeypatch: pytest.MonkeyPatch, asks: str
) -> None:
    """A folder inside one the person may not read, or a name that is too long."""

    def refused(self: Path) -> bool:
        raise PermissionError(errno.EACCES, "Permission denied")

    page = Page(fakes.overview())
    monkeypatch.setattr(Path, asks, refused)
    response = page.post("/archive/plan", folder=str(folder))
    assert response.status_code == 400
    assert "cannot be read: " in response.text and str(folder) in response.text
    assert page.runner.reviews() == []


def test_a_name_that_is_too_long_says_so(folder: Path) -> None:
    response = Page(fakes.overview()).post("/archive/plan", folder=str(folder / ("x" * 300)))
    assert response.status_code == 400 and "x" * 300 in response.text
