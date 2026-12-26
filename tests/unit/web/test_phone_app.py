# SPDX-License-Identifier: Apache-2.0
"""The app a phone reaches: specs/phone-access. moto and temporary folders only."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient

from icedepot.core import auth, catalog, config, media, sync
from icedepot.web import archive as web_archive
from icedepot.web import phone as web_phone
from icedepot.web.app import HERE, templates
from icedepot.web.previews import PreviewSource
from icedepot.web.security import csrf_token
from tests import fakes
from tests.browse_fixtures import sample
from tests.media_fixtures import photo
from tests.s3_checksums import BUCKET
from tests.unit.web import test_archive_page
from tests.unit.web.test_archive_page import at_once, data_keys, new_job, ready
from tests.unit.web.test_shell import words

session = test_archive_page.session  # the fixture: an archive in moto

HOST = "192.168.1.20:4233"
PASSWORD = "right-one"


class FakeAccess:
    """The switch, on, with one password."""

    def __init__(self) -> None:
        self.hosts = frozenset({HOST, "a-mac.local:4233"})
        self.sessions: list[str] = []
        self.wait = False

    def sign_in(self, given: str, address: str) -> tuple[str | None, bool]:
        if self.wait or given != PASSWORD:
            return None, self.wait
        self.sessions.append(f"session-{len(self.sessions)}-of-{address}")
        return self.sessions[-1], False

    def knows(self, session: str) -> bool:
        return session in self.sessions


class Phone:
    """A phone on the home network."""

    def __init__(
        self,
        root: Path,
        overview: Any = None,
        *,
        address: str = "192.168.1.30",
        signed_in: bool = True,
        start: web_archive.Start = at_once,
    ) -> None:
        self.root = root
        self.access = FakeAccess()
        self.used: list[int] = []
        self.runner = web_archive.ArchiveRunner(
            overview or fakes.overview(), start=start, new_job=new_job
        )
        app = web_phone.create_phone_app(
            self.access,
            templates,
            HERE / "static",
            self.runner,
            PreviewSource(),
            folder=lambda: root,
            stay_awake=lambda: self.used.append(1),
        )
        self.client = TestClient(
            app,
            base_url=f"http://{HOST}",
            follow_redirects=False,
            client=(address, 50000),
            headers={"accept": "text/html"},
        )
        if signed_in:
            assert self.sign_in().status_code == 303

    def sign_in(self, password: str = PASSWORD) -> Any:
        return self.client.post("/sign-in", data={"password": password})

    @property
    def csrf(self) -> str:
        return csrf_token(self.access.sessions[-1])

    def script(self, url: str, body: bytes = b"") -> Any:
        """What phone.js sends."""
        return self.client.post(url, content=body, headers={"X-IceDepot-Csrf": self.csrf})

    def begin(self) -> str:
        return str(self.script("/send").json()["id"])

    def send(self, number: str, name: str, body: bytes, size: int | None = None) -> Any:
        size = len(body) if size is None else size
        return self.script(f"/send/{number}/file?name={name}&size={size}&modified=0", body)

    def form(self, url: str, **fields: str) -> Any:
        return self.client.post(url, data={"csrf": self.csrf, **fields})

    def shown(self, number: str) -> str:
        """The plan the page of a sending shows."""
        found = re.search(r'name="shown" value="([^"]+)"', self.client.get(f"/send/{number}").text)
        assert found
        return found[1]

    def text(self, url: str) -> str:
        answer = self.client.get(url)
        assert answer.status_code == 200, answer.text
        return words(answer.text)

    def files(self) -> list[Path]:
        return sorted(path for path in self.root.rglob("*") if path.is_file())


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "Pictures" / "IceDepot from phone"


@pytest.fixture
def phone(root: Path) -> Phone:
    return Phone(root)


@pytest.fixture
def stranger(root: Path) -> Phone:
    return Phone(root, signed_in=False)


# --- Who may come in -------------------------------------------------------------------


@pytest.mark.parametrize("address", ["203.0.113.7", "100.64.0.9", "::1", "testclient"])
def test_a_visitor_from_elsewhere_gets_nothing(root: Path, address: str) -> None:
    visitor = Phone(root, address=address, signed_in=False)
    for path in ("/", "/sign-in", "/static/phone.css"):
        answer = visitor.client.get(path)
        assert answer.status_code == 403
        assert answer.text == "Only for the home network.\n"
    assert visitor.sign_in().status_code == 403


@pytest.mark.parametrize("host", ["evil.example:4233", "192.168.1.20", "192.168.1.20:80", ""])
def test_another_host_is_refused(phone: Phone, host: str) -> None:
    assert phone.client.get("/", headers={"host": host}).status_code == 400


def test_the_name_of_the_mac_is_taken(phone: Phone) -> None:
    assert phone.client.get("/", headers={"host": "A-Mac.local:4233"}).status_code == 200


def test_another_site_cannot_post(phone: Phone, stranger: Phone) -> None:
    for one in (phone, stranger):
        for origin in ("http://evil.example", "null", "http://192.168.1.20"):
            answer = one.client.post(
                "/sign-in", data={"password": PASSWORD}, headers={"origin": origin}
            )
            assert answer.status_code == 403
    same = phone.client.post(
        "/sign-in", data={"password": PASSWORD}, headers={"origin": f"http://{HOST}"}
    )
    assert same.status_code == 303


@pytest.mark.parametrize(
    "path", ["/", "/photos", "/photo?id=1", "/send/x", "/send/x/live", "/settings", "/nothing"]
)
def test_a_page_needs_a_sign_in(stranger: Phone, path: str) -> None:
    answer = stranger.client.get(path)
    assert (answer.status_code, answer.headers["location"]) == (303, "/sign-in")
    assert answer.headers["cache-control"] == "no-store"
    stranger.client.cookies.set(web_phone.SESSION_COOKIE, "made-up")
    assert stranger.client.get(path).status_code == 303


def test_a_picture_and_a_file_need_a_sign_in(stranger: Phone, root: Path) -> None:
    picture = stranger.client.get("/previews/" + "0" * 64 + "/s256.webp", headers={"accept": "*/*"})
    assert picture.status_code == 401
    for path in ("/send", "/send/x/file?name=a.jpg&size=1", "/send/x/done", "/send/x/archive"):
        for_script = {"accept": "*/*"}
        assert stranger.client.post(path, content=b"1", headers=for_script).status_code == 401
        assert stranger.client.post(path, content=b"1").headers["location"] == "/sign-in"
    assert not root.exists()


def test_the_sign_in_page(stranger: Phone) -> None:
    answer = stranger.client.get("/sign-in")
    text = words(answer.text)
    assert "not encrypted" in text
    assert "Archive" not in text  # no way in from here
    assert "default-src 'self'" in answer.headers["content-security-policy"]
    assert stranger.client.get("/static/phone.css").status_code == 200


def test_signing_in(stranger: Phone) -> None:
    answer = stranger.sign_in()
    cookie = answer.headers["set-cookie"]
    assert answer.status_code == 303
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    assert "Max-Age" not in cookie  # gone when the browser closes
    assert stranger.client.get("/").status_code == 200
    assert stranger.client.get("/sign-in").status_code == 303


def test_a_wrong_password(stranger: Phone) -> None:
    answer = stranger.sign_in("wrong")
    assert answer.status_code == 403
    assert "not the password" in answer.text
    assert "set-cookie" not in answer.headers
    assert "wrong" not in answer.text  # it is not shown again
    stranger.access.wait = True
    assert stranger.sign_in().status_code == 429


def test_a_large_form_is_not_read(phone: Phone, stranger: Phone) -> None:
    large = "password=" + "x" * web_phone.MOST_FORM_BYTES
    assert stranger.client.post("/sign-in", content=large).status_code == 413
    assert phone.client.post("/send/x/done", content=large).status_code == 413

    def pieces() -> Iterator[bytes]:
        yield b"password=right-one"

    assert stranger.client.post("/sign-in", content=pieces()).status_code == 411
    assert phone.client.post("/send/x/file", content=pieces()).status_code == 411


# --- Only what a phone may do --------------------------------------------------------------

ONLY_ON_THE_COMPUTER = (
    "/settings",
    "/archive",
    "/archive/run?id=1",
    "/browse",
    "/library",
    "/file?id=1",
    "/share?id=1",
    "/delete?id=1",
    "/restore",
    "/health",
    "/setup",
    "/sign-out",
    "/unlock",
    "/healthz",
    "/api/search?q=a",
    "/docs",
    "/openapi.json",
)


@pytest.mark.parametrize("path", ONLY_ON_THE_COMPUTER)
def test_the_computers_pages_are_not_here(phone: Phone, path: str) -> None:
    answer = phone.client.get(path)
    assert answer.status_code == 404
    assert "This page is not here" in answer.text
    assert phone.form(path).status_code == 404


def test_every_route_is_known() -> None:
    """A new route for a phone is a decision: add it to specs/phone-access first."""
    app = web_phone.create_phone_app(
        FakeAccess(),
        templates,
        HERE / "static",
        web_archive.ArchiveRunner(fakes.overview()),
        PreviewSource(),
    )
    assert {route.path for route in app.routes} == {  # type: ignore[attr-defined]
        "/static",
        "/sign-in",
        "/",
        "/send",
        "/send/{number}",
        "/send/{number}/file",
        "/send/{number}/done",
        "/send/{number}/live",
        "/send/{number}/archive",
        "/folders",
        "/photos",
        "/photo",
        "/previews/{sha256}/{variant}",
    }


# --- Sending -----------------------------------------------------------------------------


def test_the_page_says_what_an_iphone_leaves_out(phone: Phone) -> None:
    text = phone.text("/")
    for part in ("converted", "Options", "Current", "Location", "Live Photo"):
        assert part in text
    html = phone.client.get("/").text
    assert 'accept="image/*,video/*" multiple' in html  # naming HEIC would convert every photo
    assert 'value="Phone"' in html
    iphone = {"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X)"}
    assert 'value="iPhone"' in phone.client.get("/", headers=iphone).text


def test_files_arrive(phone: Phone, tmp_path: Path) -> None:
    number = phone.begin()
    body = photo(tmp_path / "a.jpg").read_bytes()
    assert phone.send(number, "IMG_1.jpg", body).json() == {"name": "IMG_1.jpg"}
    assert phone.send(number, "IMG_1.jpg", b"another").json() == {"name": "IMG_1 (2).jpg"}
    assert [path.read_bytes() for path in phone.files()] == [b"another", body]
    assert phone.used  # the computer stays awake
    text = phone.text(f"/send/{number}")
    assert "2 files on the computer" in text
    assert "2 JPEG" in text
    assert "1 photo came without the place" in text


def test_a_large_file_is_written_in_pieces(phone: Phone) -> None:
    body = bytes(range(256)) * 4096 * 5 + b"end"
    phone.send(phone.begin(), "a.mov", body)
    assert phone.files()[0].read_bytes() == body


@pytest.mark.parametrize(
    ("name", "body", "size", "reason"),
    [
        ("notes.pdf", b"1", 1, "Only photos"),
        ("a.jpg", b"", 0, "empty"),
        ("a.jpg", b"half", 10, "whole"),
        ("a.jpg", b"too much", 2, "whole"),
    ],
)
def test_a_file_that_is_not_taken(
    phone: Phone, name: str, body: bytes, size: int, reason: str
) -> None:
    number = phone.begin()
    answer = phone.send(number, name, body, size)
    assert answer.status_code == 422
    assert reason in answer.json()["error"]
    assert all(path.stat().st_size == 0 for path in phone.files())
    assert phone.send(number, "b.jpg", b"next").status_code == 200  # the others go on
    assert "1 file on the computer" in phone.text(f"/send/{number}")


@pytest.mark.parametrize(
    "query",
    [
        "",
        "?name=a.jpg",
        "?name=a.jpg&size=-4",
        "?name=a.jpg&size=9e9",
    ],
)
def test_odd_questions_are_refused(phone: Phone, query: str) -> None:
    number = phone.begin()
    assert phone.script(f"/send/{number}/file{query}", b"1234").status_code == 422
    assert not phone.files()


def test_what_a_script_sends_needs_the_csrf_token(phone: Phone) -> None:
    number = phone.begin()
    for path in ("/send", f"/send/{number}/file?name=a.jpg&size=1"):
        assert phone.client.post(path, content=b"1").status_code == 403
    for path in (f"/send/{number}/done", f"/send/{number}/archive"):
        assert phone.client.post(path, data={"into": "x"}).status_code == 403
    assert not phone.files()


def test_an_unknown_sending(phone: Phone) -> None:
    assert phone.client.get("/send/nothing").status_code == 404
    assert phone.client.get("/send/nothing/live").headers["HX-Refresh"] == "true"
    assert phone.send("nothing", "a.jpg", b"1").status_code == 409
    assert phone.form("/send/nothing/done").status_code == 404
    assert phone.form("/send/nothing/archive").status_code == 404
    empty = phone.begin()
    assert phone.form(f"/send/{empty}/done").status_code == 404
    assert phone.form(f"/send/{empty}/archive").status_code == 404


def test_many_tries_are_forgotten(phone: Phone) -> None:
    kept = phone.begin()
    phone.send(kept, "a.jpg", b"1")
    empty = [phone.begin() for _ in range(web_phone.MOST_SENDINGS)]
    assert phone.client.get(f"/send/{empty[0]}").status_code == 404
    assert phone.client.get(f"/send/{kept}").status_code == 200


def test_a_folder_that_cannot_be_used(phone: Phone) -> None:
    number = phone.begin()
    phone.send(number, "a.jpg", b"1")
    answer = phone.form(f"/send/{number}/done", into="photo/..")
    assert "cannot be used" in answer.text
    assert 'value="photo/.."' in answer.text  # to correct it
    assert phone.runner.reviews() == []


# --- To Deep Archive ------------------------------------------------------------------------


def arrived(phone: Phone, tmp_path: Path, count: int = 2, into: str = "iPhone") -> str:
    """``count`` photos on the computer, looked at."""
    number = phone.begin()
    for one in range(count):
        body = photo(tmp_path / "in" / f"{one}.jpg", (64, 48 + one)).read_bytes()
        assert phone.send(number, f"IMG_{one}.jpg", body).status_code == 200
    answer = phone.form(f"/send/{number}/done", into=into)
    assert (answer.status_code, answer.headers["location"]) == (303, f"/send/{number}")
    return number


def test_from_the_phone_to_deep_archive(session: boto3.Session, root: Path, tmp_path: Path) -> None:
    phone = Phone(root, ready(session))
    number = arrived(phone, tmp_path)
    text = phone.text(f"/send/{number}")
    assert "Archive 2 files in iPhone?" in text
    assert "Upload, once" in text
    assert data_keys(session) == []  # nothing before the person agrees

    # Another plan than the one on the page uploads nothing.
    phone.form(f"/send/{number}/archive", shown="another")
    assert data_keys(session) == []

    phone.form(f"/send/{number}/archive", shown=phone.shown(number))
    assert data_keys(session) == ["data/iPhone/IMG_0.jpg", "data/iPhone/IMG_1.jpg"]
    text = phone.text(f"/send/{number}")
    assert "2 files in Deep Archive" in text
    assert "safe to delete" not in text
    assert "Finished" in phone.text("/")
    assert len(phone.files()) == 2  # the computer deletes nothing

    # The same photos again: nothing is uploaded a second time.
    again = arrived(phone, tmp_path)
    assert "2 files already in Deep Archive" in phone.text(f"/send/{again}")
    assert len(data_keys(session)) == 2

    # Also when another folder is typed: they stay where they are, stored once.
    other = arrived(phone, tmp_path, into="Trip")
    assert "They stay in the folder where they are." in phone.text(f"/send/{other}")
    phone.form(f"/send/{other}/archive", shown=phone.shown(other))
    assert len(data_keys(session)) == 2

    # The phone sees them, with a preview from the computer.
    assert "2 photos and videos" in phone.text("/photos")


def test_what_another_computer_deleted_is_not_called_archived(
    root: Path, session: boto3.Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    phone = Phone(root, ready(session))
    number = arrived(phone, tmp_path)
    phone.form(f"/send/{number}/archive", shown=phone.shown(number))

    def offline(*_: Any) -> sync.SyncResult:
        raise sync.SyncError("no connection")

    monkeypatch.setattr(sync, "sync", offline)
    again = arrived(phone, tmp_path)
    html = phone.client.get(f"/send/{again}").text
    assert 'class="success"' not in html
    text = words(html)
    assert "2 files were in Deep Archive when this computer last looked, today" in text
    assert "keep them on your phone" in text
    assert BUCKET not in html
    # With a new one among them, too.
    phone.send(new := phone.begin(), "IMG_0.jpg", (tmp_path / "in" / "0.jpg").read_bytes())
    phone.send(new, "new.jpg", photo(tmp_path / "new.jpg", (70, 70)).read_bytes())
    phone.form(f"/send/{new}/done", into="iPhone")
    assert "1 file was in Deep Archive when this computer last looked" in phone.text(f"/send/{new}")
    sync.state_path().write_text("{}")
    assert "as far as this computer knows" in phone.text(f"/send/{new}")


def test_the_numbers_add_up(root: Path, session: boto3.Session, tmp_path: Path) -> None:
    phone = Phone(root, ready(session))
    old = photo(tmp_path / "old.jpg", (90, 90)).read_bytes()
    first = phone.begin()
    phone.send(first, "old.jpg", old)
    phone.form(f"/send/{first}/done", into="iPhone")
    phone.form(f"/send/{first}/archive", shown=phone.shown(first))

    number = phone.begin()
    new = photo(tmp_path / "new.jpg", (80, 80)).read_bytes()
    for name, body in (("old.jpg", old), ("1.jpg", new), ("2.jpg", new), ("gone.jpg", b"x")):
        phone.send(number, name, body)
    next(root.rglob("gone.jpg")).unlink()
    phone.form(f"/send/{number}/done", into="iPhone", unsent="3")
    text = phone.text(f"/send/{number}")
    for part in (
        "4 files on the computer",
        "3 other files you chose are not on the computer",
        "Archive 1 file in iPhone?",
        "1 file was in Deep Archive already",
        "1 file came twice, and is stored once",
        "1 file could not be read",
    ):
        assert part in text
    phone.form(f"/send/{number}/archive", shown=phone.shown(number))
    text = phone.text(f"/send/{number}")
    for part in (
        "1 file in Deep Archive",
        "1 file was in Deep Archive already",
        "1 file came twice, and is stored once",
        "1 file could not be archived",
        "3 other files",
    ):
        assert part in text


def test_the_page_says_when_the_computer_is_gone(phone: Phone, tmp_path: Path) -> None:
    html = phone.client.get(f"/send/{arrived(phone, tmp_path)}").text
    assert '<script src="/static/phone-live.js" defer>' in html
    assert re.search(r'id="no-answer" role="alert" hidden>The computer does not answer', html)


def test_the_folder_field_of_the_phone(root: Path, session: boto3.Session, tmp_path: Path) -> None:
    phone = Phone(root, ready(session))
    first = phone.client.get("/", headers={"user-agent": "iPhone"}).text
    assert 'name="into" type="text" value="iPhone"' in first
    assert "keep_name" not in first  # photos are in no folder there
    assert ">Save them in this IceDepot folder</label>" in first
    assert "Will be saved in <strong>iPhone</strong>" in first
    number = arrived(phone, tmp_path, into=" photo/mobile/ ")
    phone.form(f"/send/{number}/archive", shown=phone.shown(number))
    assert data_keys(session) == ["data/photo/mobile/IMG_0.jpg", "data/photo/mobile/IMG_1.jpg"]
    # The next photos go there too, unless another folder is typed.
    assert 'value="photo/mobile"' in phone.client.get("/").text
    found = phone.client.get("/folders?typed=mob").json()
    assert [one["path"] for one in found["folders"]] == ["photo/mobile"]
    line = phone.client.get("/folders?typed=photo/mobile").json()["line"]
    assert (line["shown"], line["new"]) == ("photo / mobile", False)
    assert "Folder photo/mobile" in phone.text("/photo?id=1")


def test_a_second_press_is_no_second_review(phone: Phone, tmp_path: Path) -> None:
    number = arrived(phone, tmp_path)
    phone.form(f"/send/{number}/done", into="Other")
    assert len(phone.runner.reviews()) == 1
    assert phone.send(number, "late.jpg", b"1").status_code == 409


def test_rules_do_not_leave_out_what_was_sent(
    phone: Phone, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from icedepot.core import rules

    config.save(config.Settings(leave_out=rules.checked(["*.jpg"], [], "", "")))
    number = arrived(phone, tmp_path)
    assert "Archive 2 files" in phone.text(f"/send/{number}")


def test_not_signed_in_to_aws(root: Path, tmp_path: Path) -> None:
    phone = Phone(root, fakes.overview(auth.SignIn.NOT_SIGNED_IN))
    number = arrived(phone, tmp_path)
    phone.form(f"/send/{number}/archive", shown=phone.shown(number))
    text = phone.text(f"/send/{number}")
    assert "Open IceDepot on the computer" in text
    assert "aws" not in text.lower()
    assert "Not archived yet" in phone.text("/")
    # Trying again asks for the same upload.
    phone.form(f"/send/{number}/archive", shown=phone.shown(number))
    assert "Open IceDepot on the computer" in phone.text(f"/send/{number}")


def test_while_the_computer_works(root: Path, tmp_path: Path) -> None:
    later: list[Any] = []
    phone = Phone(root, start=later.append)
    number = arrived(phone, tmp_path)
    page = phone.client.get(f"/send/{number}").text
    assert "The computer looks at the files." in page
    assert 'hx-trigger="every 2s"' in page
    assert "The computer looks at the files." in phone.text(f"/send/{number}/live")
    later.pop(0)()
    part = phone.client.get(f"/send/{number}/live").text
    assert "Archive 2 files" in words(part)
    assert "hx-get" not in part  # it waits for the person now
    assert "Waits for your answer" in phone.text("/")
    phone.form(f"/send/{number}/archive", shown=phone.shown(number))
    text = phone.text(f"/send/{number}")
    assert "Waiting for its turn to upload." in text
    assert "You can close this page" in text


def test_taken_off_the_list_on_the_computer(phone: Phone, tmp_path: Path) -> None:
    number = arrived(phone, tmp_path)
    phone.runner.remove(phone.runner.reviews()[0].id)
    assert "no longer in the list on the computer" in phone.text(f"/send/{number}")
    assert "Taken off the list" in phone.text("/")


def test_stopped_on_the_computer(root: Path, tmp_path: Path) -> None:
    later: list[Any] = []
    phone = Phone(root, start=later.append)
    number = arrived(phone, tmp_path)
    phone.runner.reviews()[0].job.stop()
    later.pop(0)()
    assert "This was stopped on the computer." in phone.text(f"/send/{number}")
    phone.form(f"/send/{number}/archive")
    later.pop(0)()
    assert "Archive 2 files" in phone.text(f"/send/{number}")


def test_no_page_names_a_folder_a_bucket_or_an_account(
    session: boto3.Session, root: Path, tmp_path: Path
) -> None:
    phone = Phone(root, ready(session))
    number = arrived(phone, tmp_path)
    pages = [phone.client.get(f"/send/{number}").text]
    phone.form(f"/send/{number}/archive", shown=phone.shown(number))
    with catalog.open_catalog() as cat:
        found = cat.query("SELECT id FROM objects LIMIT 1")[0][0]
    for path in (f"/send/{number}", f"/send/{number}/live", "/", "/photos", f"/photo?id={found}"):
        pages.append(phone.client.get(path).text)
    for page in pages:
        for private in (str(tmp_path), str(root), "Pictures", BUCKET, "123456789012", "arn:"):
            assert private not in page


# --- Looking ------------------------------------------------------------------------------


def test_the_archive_on_the_phone(phone: Phone) -> None:
    with catalog.open_catalog() as cat:
        found = sample(cat)
        ids = dict(cat.query("SELECT rel_path, id FROM objects"))
    assert found
    html = phone.client.get("/photos").text
    assert "July 2019" in html
    assert "IMG_1.jpg" in html
    assert ".txt" not in html
    text = phone.text(f"/photo?id={ids['Koh Samui/IMG_1.jpg']}")
    assert "IMG_1.jpg" in text
    assert "photos-2019" in text
    others = [path for path in ids if media.kind_of(path) not in web_phone.KINDS]
    assert others
    for path in others:
        assert phone.client.get(f"/photo?id={ids[path]}").status_code == 404


@pytest.mark.parametrize("wrong", ["", "0", "999", "abc", "-1", "9" * 40, "²"])
def test_a_photo_that_is_not_there(phone: Phone, wrong: str) -> None:
    assert phone.client.get(f"/photo?id={wrong}").status_code == 404


@pytest.mark.parametrize("wrong", ["", "0", "abc", "-1", "9", "9" * 12])
def test_a_page_that_is_not_there(phone: Phone, wrong: str) -> None:
    assert "No photos here yet" in phone.text(f"/photos?page={wrong}")


def test_a_long_archive_has_pages(phone: Phone, monkeypatch: pytest.MonkeyPatch) -> None:
    from icedepot.core import browse

    monkeypatch.setattr(browse, "PAGE_SIZE", 1)
    with catalog.open_catalog() as cat:
        sample(cat)
    first = phone.client.get("/photos").text
    assert "/photos?page=2" in first
    assert "Newer" not in first
    assert "Newer" in phone.client.get("/photos?page=2").text


def test_an_archive_that_cannot_be_read(phone: Phone) -> None:
    path = catalog.catalog_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not a catalog" * 1000)
    for url in ("/photos", "/photo?id=1"):
        answer = phone.client.get(url)
        assert answer.status_code == 503
        assert "Open IceDepot on the computer" in answer.text


def test_the_time_of_a_sending_is_local(phone: Phone) -> None:
    number = phone.begin()
    phone.send(number, "a.jpg", b"1")
    assert re.search(rf"1 file, {datetime.now():%H}:\d\d", phone.text("/"))
    assert "not looked at yet" in phone.text("/")
