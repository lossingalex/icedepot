# SPDX-License-Identifier: Apache-2.0
"""Moving files and folders on the pages (specs/move-files). moto and temporary folders only."""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from icedepot.core import auth, catalog, config, moves, places, sync
from icedepot.web import archive as web_archive
from icedepot.web import move as move_page
from icedepot.web import shown
from icedepot.web.app import create_app
from icedepot.web.catalog_sync import CatalogSyncer
from icedepot.web.delete import NO_CATALOG, NOT_SIGNED_IN
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import browse_fixtures as bf
from tests import fakes
from tests.unit.web.conftest import PORT
from tests.unit.web.test_shell import own

REGION = "eu-west-3"
BUCKET = f"icedepot-123456789012-{REGION}"
FILES = ("Samui/IMG_1.jpg", "Samui/beach/IMG_2.jpg", "Samui/beach/IMG_3.jpg", "notes.txt")
SAMUI = "/browse?collection=trips&path=Samui"


def words(text: str) -> str:
    """The text of a page, without its tags."""
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)))


class Page:
    """A signed-in browser tab. ``synced`` counts the syncs that moves asked for."""

    def __init__(self, connect: Any = None) -> None:
        self.synced: list[str] = []
        settings = ServerSettings(port=PORT)
        overview = fakes.overview()

        def run(_connection: auth.Connection, bucket: str) -> sync.SyncResult:
            self.synced.append(bucket)
            return sync.SyncResult(sync.Action.UP_TO_DATE, bucket)

        runner = web_archive.ArchiveRunner(overview, start=lambda work: work())
        app = create_app(
            settings,
            overview=overview,
            runner=runner,
            syncer=CatalogSyncer(runner, run),
            connect=connect or (lambda: auth.connect(settings=config.Settings(region=REGION))),
        )
        self.client = TestClient(app, base_url=f"http://127.0.0.1:{PORT}", follow_redirects=False)
        self.client.cookies.set(TOKEN_COOKIE, settings.token)
        self.csrf = csrf_token(settings.token)

    def get(self, path: str, code: int = 200) -> str:
        answer = self.client.get(path)
        assert answer.status_code == code, answer.text
        return str(answer.text)

    def post(self, path: str, **fields: Any) -> Any:
        return self.client.post(path, data={"csrf": self.csrf, **fields})

    def move(self, **fields: Any) -> str:
        """Move, and the page it goes to."""
        answer = self.post("/move/run", **fields)
        assert answer.status_code == 303, words(answer.text)
        return str(answer.headers["location"])


@pytest.fixture
def s3(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        client.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        with catalog.open_catalog() as cat:
            for path in FILES:
                bf.add(cat, path, collection="trips", bucket=BUCKET)
            bf.add(cat, "IMG_1.jpg", collection="phone", bucket=BUCKET)
        yield client


def reference(key: str) -> str:
    with catalog.open_read_only() as cat:
        found = cat.object_by_key(key, BUCKET)
        assert found is not None
        return shown.reference(found)


def object_id(key: str) -> int:
    with catalog.open_read_only() as cat:
        found = cat.object_by_key(key, BUCKET)
        assert found is not None
        return found.id


def where() -> dict[str, str]:
    """Where each file is shown, by its key without ``data/``."""
    with catalog.open_read_only() as cat:
        rows = cat.query("SELECT key, place_collection, place_path FROM objects ORDER BY key")
        return {str(key).removeprefix("data/"): places.join(*place) for key, *place in rows}


UNMOVED = {f"trips/{path}": f"trips/{path}" for path in FILES} | {
    "phone/IMG_1.jpg": "phone/IMG_1.jpg"
}


def records(s3: Any) -> list[str]:
    answer = s3.list_objects_v2(Bucket=BUCKET, Prefix=moves.PREFIX)
    return [found["Key"] for found in answer.get("Contents", [])]


# --- choosing the folder ---------------------------------------------------------------


def test_page_of_a_folder(s3: Any) -> None:
    page = Page()
    text = page.get("/move?collection=trips&path=Samui&back=" + "/browse?collection=trips")
    assert "<h1>Move Samui</h1>" in text and "3 files" in words(text)
    assert '<input type="hidden" name="folder" value="trips/Samui">' in text
    # The tree opens where the folder is, with its own folders to choose from.
    assert '<input type="radio" name="to" value="trips" checked>' in text
    assert '<input type="radio" name="to" value="phone">' in text
    assert '<input type="radio" name="to" value="/" required>' in text
    assert '<input type="radio" name="to" value="trips/Samui" disabled>' in text  # itself
    assert 'value="/browse?collection=trips"' in text
    assert "Nothing changes in Deep Archive or on your computer." in words(text)
    assert "Put back" not in text  # nothing of it was moved yet
    assert 'aria-current="page"' in text  # Folders, in the menu
    assert where() == UNMOVED and records(s3) == []


def test_page_of_one_file(s3: Any) -> None:
    text = Page().get(f"/move?id={object_id('data/trips/Samui/IMG_1.jpg')}")
    assert "<h1>Move IMG_1.jpg</h1>" in text
    assert '<input type="radio" name="to" value="trips/Samui" checked>' in text
    assert 'name="to" value="/" required>' in text  # for a new folder at the top


def test_page_of_ticked_files(s3: Any) -> None:
    files = [reference(f"data/trips/{path}") for path in FILES[:3]]
    answer = Page().post("/move", file=files, back=SAMUI)
    assert answer.status_code == 200
    assert "<h1>Move 3 files</h1>" in answer.text
    assert "IMG_1.jpg, IMG_2.jpg, IMG_3.jpg" in words(answer.text)
    assert answer.text.count('<input type="hidden" name="file"') == 3
    assert where() == UNMOVED


def test_many_ticked_files_are_not_all_named(s3: Any) -> None:
    with catalog.open_catalog() as cat:
        for number in range(8):
            bf.add(cat, f"many/{number}.txt", collection="trips", bucket=BUCKET)
    files = [reference(f"data/trips/many/{number}.txt") for number in range(8)]
    text = words(Page().post("/move", file=files).text)
    assert "0.txt, 1.txt, 2.txt, 3.txt, 4.txt and 3 more" in text


def test_a_branch_of_the_choices(s3: Any) -> None:
    text = Page().get("/browse/tree?collection=trips&pick=1")
    assert '<input type="radio" name="to" value="trips/Samui">' in text
    assert "path=Samui&amp;pick=1" in text and "<a " not in text


@pytest.mark.parametrize(
    ("address", "code", "why"),
    [
        ("/move", 400, moves.Why.NOTHING),
        ("/move?id=99999", 400, moves.Why.NOTHING),
        ("/move?id=x", 400, moves.Why.NOTHING),
        ("/move?collection=nothing", 400, moves.Why.GONE),
    ],
)
def test_nothing_to_choose(s3: Any, address: str, code: int, why: moves.Why) -> None:
    text = Page().get(address, code)
    assert why.value in words(text) and "<h1>Move</h1>" in text
    assert "/move/run" not in text


def test_a_catalog_that_cannot_be_read(s3: Any) -> None:
    page = Page()
    catalog.catalog_path().write_bytes(b"not a catalog" * 100)
    for address in ("/move?collection=trips", "/move?id=1"):
        assert NO_CATALOG in words(page.get(address, 503))


def test_a_name_is_never_markup(s3: Any) -> None:
    with catalog.open_catalog() as cat:
        bf.add(cat, "<b>x</b>/a.txt", collection="trips", bucket=BUCKET)
    page = Page()
    back = "/browse?collection=trips"
    text = page.get("/move?collection=trips&path=%3Cb%3Ex%3C/b%3E")
    assert "&lt;b&gt;x&lt;/b&gt;" in text and "<b>x</b>" not in text
    after = page.get(page.move(folder="trips/<b>x</b>", to="phone", back=back))
    assert "<b>x</b>" not in after


# --- moving ----------------------------------------------------------------------------


def test_move_a_folder_into_a_new_one(s3: Any) -> None:
    page = Page()
    back = "/browse?collection=trips"
    address = page.move(folder="trips/Samui", to="phone", new="Family/2019", back=back)
    assert urlsplit(address).path == "/browse"
    assert parse_qs(urlsplit(address).query)["collection"] == ["trips"]
    assert where()["trips/Samui/beach/IMG_2.jpg"] == "phone/Family/2019/Samui/beach/IMG_2.jpg"
    assert where()["trips/notes.txt"] == "trips/notes.txt"
    assert len(records(s3)) == 1
    assert page.synced == [BUCKET]
    text = page.get(address)
    assert "3 files moved to phone/Family/2019 ." in words(text)
    assert 'href="/browse?collection=phone&amp;path=Family%2F2019"' in text
    assert 'action="/move/undo"' in text
    # Said once: the address of another page does not carry it on.
    assert "moved to" not in words(page.get(back))


def test_move_ticked_files_with_a_taken_name(s3: Any) -> None:
    page = Page()
    address = page.move(file=reference("data/trips/Samui/IMG_1.jpg"), to="phone", back=SAMUI)
    assert where()["trips/Samui/IMG_1.jpg"] == "phone/IMG_1 (2).jpg"
    text = words(page.get(address))
    assert "1 file moved to phone ." in text
    assert "A name was taken there, so 1 file got a number." in text


def test_a_folder_to_the_top(s3: Any) -> None:
    page = Page()
    address = page.move(folder="trips/Samui", to="/", back=SAMUI)
    assert where()["trips/Samui/IMG_1.jpg"] == "Samui/IMG_1.jpg"
    # The folder of the page is empty now, so it goes where the files went.
    assert address.startswith("/browse?moved=")
    assert "3 files moved to All folders ." in words(page.get(address))


def test_a_folder_whose_name_starts_and_ends_with_a_space(s3: Any) -> None:
    with catalog.open_catalog() as cat:
        bf.add(cat, " odd /a.txt", collection="trips", bucket=BUCKET)
    page = Page()
    text = page.get("/move?collection=trips&path=+odd+")
    assert '<input type="hidden" name="folder" value="trips/ odd ">' in text
    page.move(folder="trips/Samui", to="trips/ odd ")
    page.move(file=reference("data/trips/notes.txt"), to="trips", new=" odd ")
    page.move(folder="trips/ odd ", to="phone")
    assert where()["trips/ odd /a.txt"] == "phone/ odd /a.txt"
    assert where()["trips/Samui/IMG_1.jpg"] == "phone/ odd /Samui/IMG_1.jpg"
    assert where()["trips/notes.txt"] == "phone/ odd /notes.txt"


def test_the_last_file_of_a_folder(s3: Any) -> None:
    address = Page().move(
        file=reference("data/phone/IMG_1.jpg"),
        to="trips/Samui/beach",
        back="/browse?collection=phone",
    )
    query = parse_qs(urlsplit(address).query)
    assert (query["collection"], query["path"]) == (["trips"], ["Samui/beach"])


def test_the_page_after_a_move_from_the_library(s3: Any) -> None:
    page = Page()
    back = "/library?type=photo&moved=old&added=3"
    address = page.move(file=reference("data/phone/IMG_1.jpg"), to="trips", back=back)
    query = parse_qs(urlsplit(address).query)
    assert urlsplit(address).path == "/library" and query["type"] == ["photo"]
    assert query["moved"] != ["old"] and "added" not in query
    assert "1 file moved to trips ." in words(page.get(address))


@pytest.mark.parametrize("back", ["https://example.com/", "//example.com", "javascript:alert(1)"])
def test_back_is_a_page_of_icedepot(s3: Any, back: str) -> None:
    address = Page().move(folder="trips/Samui", to="phone", back=back)
    assert address.startswith("/browse?moved=")


def test_undo(s3: Any) -> None:
    page = Page()
    text = page.get(page.move(folder="trips/Samui", to="/", back=SAMUI))
    fields = dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)">', text))
    answer = page.post("/move/undo", move=fields["move"], back=SAMUI)
    assert answer.status_code == 303
    assert where() == UNMOVED
    assert len(records(s3)) == 2  # records are only added
    after = page.get(answer.headers["location"])
    assert "Undone: 3 files back where they were." in words(after)
    assert 'action="/move/undo"' not in after
    # Not twice, with the old form or with the new move.
    again = page.post("/move/undo", move=fields["move"], back=SAMUI)
    assert again.status_code == 409 and move_page.UNDO_GONE in words(again.text)
    assert len(records(s3)) == 2


def test_undo_after_the_files_moved_on(s3: Any) -> None:
    page = Page()
    text = page.get(page.move(folder="trips/Samui", to="phone", back=SAMUI))
    move = re.search(r'name="move" value="(\w+)"', text)
    assert move is not None
    with catalog.open_catalog() as cat:
        cat.set_places(BUCKET, [("data/trips/Samui/IMG_1.jpg", "elsewhere", "a.jpg")])
    answer = page.post("/move/undo", move=move[1], back="/browse")
    assert answer.status_code == 409
    assert moves.Why.CHANGED.value in words(answer.text)
    assert where()["trips/Samui/beach/IMG_2.jpg"] == "phone/Samui/beach/IMG_2.jpg"


def test_put_back_where_archived_from(s3: Any) -> None:
    page = Page()
    page.move(folder="trips/Samui", to="phone", back="/browse")
    text = page.get("/move?collection=phone&path=Samui")
    assert "3 files were moved before." in words(text)
    address = page.move(folder="phone/Samui", to="phone", home="yes", back="/browse")
    assert where() == UNMOVED
    assert "3 files back in the folder they were archived from." in words(page.get(address))


# --- refusals ----------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/move", "/move/run", "/move/undo"])
def test_a_form_of_another_site_is_refused(s3: Any, path: str) -> None:
    page = Page()
    answer = page.client.post(path, data={"folder": "trips/Samui", "to": "phone", "csrf": "x"})
    assert answer.status_code == 403
    assert where() == UNMOVED and records(s3) == []


def test_needs_the_session(client: TestClient) -> None:
    assert client.get("/move?collection=trips").status_code == 403
    assert client.post("/move/run", data={"folder": "trips"}).status_code == 403


def test_not_signed_in(s3: Any) -> None:
    page = Page(connect=lambda: auth.Connection(auth.SignIn.NOT_SIGNED_IN, REGION))
    answer = page.post("/move/run", folder="trips/Samui", to="phone", new="Family")
    assert answer.status_code == 409
    assert NOT_SIGNED_IN in words(answer.text) and 'href="/sign-in"' in answer.text
    # What was chosen is still there, to send again after the sign-in.
    assert '<input type="hidden" name="folder" value="trips/Samui">' in answer.text
    assert '<input type="radio" name="to" value="phone" checked>' in answer.text
    assert 'value="Family"' in answer.text
    assert where() == UNMOVED


@pytest.mark.parametrize(
    ("to", "chosen"),
    [("trips/Samui/beach", "trips/Samui/beach"), ("no/such", "phone"), ("/", "phone")],
)
def test_after_a_refusal_one_folder_is_always_chosen(s3: Any, to: str, chosen: str) -> None:
    """Else the same button would do something else than the page shows."""
    file = reference("data/phone/IMG_1.jpg")
    text = Page().post("/move/run", file=file, to=to, new="a\\b").text
    assert re.findall(r'name="to" value="([^"]*)"[^>]* checked', text) == [chosen]


def test_undo_needs_a_sign_in(s3: Any) -> None:
    ready = [True]

    def connect() -> auth.Connection:
        if ready[0]:
            return auth.connect(settings=config.Settings(region=REGION))
        return auth.Connection(auth.SignIn.NOT_SIGNED_IN, REGION)

    page = Page(connect=connect)
    text = page.get(page.move(folder="trips/Samui", to="phone", back="/browse"))
    move = re.search(r'name="move" value="(\w+)"', text)
    assert move is not None
    ready[0] = False
    answer = page.post("/move/undo", move=move[1], back="/browse")
    assert answer.status_code == 409 and 'href="/sign-in"' in answer.text


def test_files_of_another_bucket(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    page = Page(connect=lambda: auth.connect(settings=config.Settings(region="us-east-1")))
    answer = page.post("/move/run", folder="trips/Samui", to="phone")
    assert answer.status_code == 409
    assert move_page.OTHER_BUCKET in words(answer.text)
    assert where() == UNMOVED and page.synced == []


def test_a_file_that_is_not_what_was_shown(s3: Any) -> None:
    other = reference("data/phone/IMG_1.jpg").replace("size=1000", "size=7")
    answer = Page().post("/move/run", file=other, to="trips")
    assert answer.status_code == 409
    assert moves.Why.CHANGED.value in words(answer.text)
    assert where() == UNMOVED


@pytest.mark.parametrize(
    ("fields", "why"),
    [
        ({"folder": "trips/Samui", "to": "trips/Samui/beach"}, moves.Why.INTO_ITSELF),
        ({"folder": "trips/Samui", "to": "trips"}, moves.Why.THERE_ALREADY),
        ({"folder": "trips/Samui", "to": "phone", "new": "a\\b"}, moves.Why.BAD_NAME),
        ({"folder": "trips/Samui", "to": "phone", "new": "x" * 1100}, moves.Why.TOO_LONG),
        ({"folder": "trips/nothing", "to": "phone"}, moves.Why.GONE),
        ({"to": "phone"}, moves.Why.NOTHING),
        ({"folder": "trips/Samui", "to": ""}, moves.Why.NOT_CHOSEN),
    ],
)
def test_refused_moves(s3: Any, fields: dict[str, str], why: moves.Why) -> None:
    answer = Page().post("/move/run", **fields)
    assert answer.status_code == 409
    assert why.value in words(answer.text)
    assert where() == UNMOVED and records(s3) == []


def test_files_go_to_a_new_folder_at_the_top(s3: Any) -> None:
    page = Page()
    page.move(file=reference("data/phone/IMG_1.jpg"), to="/", new="Best of")
    assert where()["phone/IMG_1.jpg"] == "Best of/IMG_1.jpg"


def test_move_this_folder_comes_back_to_it(s3: Any) -> None:
    page = Page()
    link = re.search(r'href="(/move[^"]*)"', page.get(SAMUI))
    assert link is not None
    text = page.get(html.unescape(link[1]))
    assert f'<input type="hidden" name="back" value="{html.escape(SAMUI)}">' in text
    assert f'<a class="button quiet" href="{html.escape(SAMUI)}">Cancel</a>' in text
    assert f'id="page-back" href="{html.escape(SAMUI)}"' in text
    # The page itself is gone after the move: the folder it went to is shown.
    address = page.move(folder="trips/Samui", to="phone", back=SAMUI)
    assert address.startswith("/browse?collection=phone")


def test_the_delete_page_says_where_a_moved_file_is_shown(s3: Any) -> None:
    page = Page()
    page.move(file=reference("data/phone/IMG_1.jpg"), to="trips")
    text = words(page.get(f"/delete?id={object_id('data/phone/IMG_1.jpg')}"))
    assert "IceDepot shows it as trips/IMG_1.jpg" in text


def test_a_file_cannot_go_to_the_top(s3: Any) -> None:
    answer = Page().post("/move/run", file=reference("data/phone/IMG_1.jpg"), to="/")
    assert answer.status_code == 409
    assert moves.Why.NO_FOLDER.value in words(answer.text)


def test_an_error_shows_no_text_of_its_own(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_args: Any, **_kwargs: Any) -> Any:
        raise moves.MoveError(moves.Why.NOT_RECORDED, "secret detail")

    monkeypatch.setattr(moves, "run", broken)
    answer = Page().post("/move/run", folder="trips/Samui", to="phone")
    assert answer.status_code == 409
    assert moves.Why.NOT_RECORDED.value in words(answer.text)
    assert "secret detail" not in answer.text


def test_a_catalog_that_cannot_be_opened(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_args: Any, **_kwargs: Any) -> Any:
        raise catalog.CatalogError("secret detail")

    page = Page()
    monkeypatch.setattr(moves, "run", broken)
    answer = page.post("/move/run", folder="trips/Samui", to="phone")
    assert answer.status_code == 409
    assert NO_CATALOG in words(answer.text) and "secret detail" not in answer.text


# --- the other pages -------------------------------------------------------------------


def test_folders_page_explains_moving(s3: Any) -> None:
    page = Page()
    first = page.get("/browse")
    assert "Drag files or folders to sort them." in words(first)
    assert "Your files in Deep Archive don\u2019t change." in words(first)
    for text in (first, page.get("/browse?collection=trips")):
        assert "Moving only changes where IceDepot shows a file." in text  # in the help
        assert '<script src="/static/move.js" defer></script>' in text
        assert "data-move hidden" in text
    assert 'href="/move?collection=trips&amp;' in page.get("/browse?collection=trips")


def test_ticked_files_can_be_moved_from_each_grid(s3: Any) -> None:
    page = Page()
    for address in ("/browse?collection=trips", "/library"):
        assert 'formaction="/move"' in page.get(address)


def test_viewer_says_where_a_file_was_archived_from(s3: Any) -> None:
    page = Page()
    address = f"/file?id={object_id('data/phone/IMG_1.jpg')}"
    before = words(page.get(address))
    assert "Archived as" not in before
    page.move(file=reference("data/phone/IMG_1.jpg"), to="trips/Samui/beach", back="/browse")
    after = page.get(address)
    assert "Archived as phone/IMG_1.jpg" in words(after)
    assert 'href="/move?id=' in after


def test_moved_files_are_listed_and_found_in_their_new_folder(s3: Any) -> None:
    page = Page()
    page.move(folder="trips/Samui", to="phone", new="Family", back="/browse")
    assert "Samui" not in words(page.get("/browse?collection=trips"))
    assert "IMG_1.jpg" in page.get("/browse?collection=phone&path=Family/Samui")
    answer = page.client.get("/api/search?q=family")
    assert len(json.loads(answer.text)["items"]) == 3


# --- the sync after a move ----------------------------------------------------------------


def test_a_move_during_a_sync_syncs_once_more(s3: Any) -> None:
    connection = auth.connect(settings=config.Settings(region=REGION))
    runs: list[int] = []

    def run(_connection: auth.Connection, bucket: str) -> sync.SyncResult:
        runs.append(1)
        if len(runs) == 1:
            syncer.after_change(connection)  # moved while the sync was running
            syncer.after_change(connection)
        return sync.SyncResult(sync.Action.UP_TO_DATE, bucket)

    syncer = CatalogSyncer(
        web_archive.ArchiveRunner(fakes.overview(), start=lambda work: work()), run
    )
    syncer.after_change(connection)
    assert len(runs) == 2
    assert not syncer.view().running


def test_a_sync_during_an_upload_waits(s3: Any) -> None:
    """The upload saves the catalog in the bucket when it ends."""
    connection = auth.connect(settings=config.Settings(region=REGION))
    runs: list[int] = []
    held: list[Any] = []

    def run(_connection: auth.Connection, bucket: str) -> sync.SyncResult:
        runs.append(1)
        return sync.SyncResult(sync.Action.UP_TO_DATE, bucket)

    runner = web_archive.ArchiveRunner(fakes.overview(), start=held.append)
    syncer = CatalogSyncer(runner, run)
    assert runner.run_other(lambda: None)  # it holds the catalog, like an upload
    syncer.after_change(connection)
    assert runs == [] and not syncer.view().running


# Empty folders


def new_folder(page: Page, name: str, inside: str = "", back: str = "/browse") -> str:
    answer = page.post("/move/new", **{"in": inside, "name": name, "back": back})
    assert answer.status_code == 303, words(answer.text)
    return str(answer.headers["location"])


def test_make_an_empty_folder_and_undo(s3: Any) -> None:
    page = Page()
    assert 'action="/move/new"' in page.get("/browse")
    assert '<input type="hidden" name="in" value="trips/Samui">' in page.get(SAMUI)
    url = new_folder(page, "2026", "trips/Samui", SAMUI)
    assert url.startswith(SAMUI) and page.synced == [BUCKET]
    text = page.get(url)
    assert "New folder: trips/Samui/2026 ." in words(text)
    assert "<strong>2026</strong>" in text and '<span class="hint">Empty</span>' in text
    empty = own(page.get(f"{SAMUI}%2F2026"))
    assert "This folder is empty" in empty and "Remove this folder" in empty
    assert "<p>Empty</p>" in empty and "to the restore basket" not in empty
    assert "Remove this folder" not in text
    answer = page.post("/move/undo", move=parse_qs(urlsplit(url).query)["moved"][0], back=url)
    assert answer.status_code == 303
    after = page.get(answer.headers["location"])
    assert "Undone: the new folder is gone." in words(after)
    assert "<strong>2026</strong>" not in after


def test_an_empty_folder_in_the_tree_display(s3: Any) -> None:
    page = Page()
    new_folder(page, "Family/2026")
    page.client.cookies.set("icedepot_folders", "tree")
    text = page.get("/browse")
    assert '<strong class="name">Family</strong> <span class="hint">Empty</span>' in text
    assert "This folder is empty" in page.get("/browse?collection=Family&path=2026")
    assert "This folder is empty" not in page.get("/browse?collection=Family")
    assert "Family" not in page.get("/library")


def test_fill_move_and_remove_an_empty_folder(s3: Any) -> None:
    page = Page()
    new_folder(page, "Family")
    form = words(page.get("/move?collection=Family&back=/browse"))
    assert "Move Family" in form and form.count("0 files") == 1  # in the tree, not the title
    url = page.move(folder="Family", to="trips", back="/browse")
    assert "Empty folder moved to trips ." in words(page.get(url))
    page.move(file=reference("data/phone/IMG_1.jpg"), to="trips/Family", back="/browse")
    assert where()["phone/IMG_1.jpg"] == "trips/Family/IMG_1.jpg"
    answer = page.post("/move/remove", folder="trips/Family", back="/browse")
    assert answer.status_code == 409
    assert moves.Why.NOT_EMPTY.value in words(answer.text)
    page.move(folder="trips/Family", home="yes", back="/browse")
    here = "/browse?collection=trips&path=Family"
    answer = page.post("/move/remove", folder="trips/Family", back=here)
    url = answer.headers["location"]
    assert url.startswith("/browse?collection=trips&moved=")
    text = page.get(url)
    assert "The empty folder trips/Family is removed." in words(text)
    answer = page.post("/move/undo", move=parse_qs(urlsplit(url).query)["moved"][0], back=url)
    text = page.get(answer.headers["location"])
    assert "Undone: the folder is back." in words(text) and "<strong>Family</strong>" in text


@pytest.mark.parametrize(
    ("name", "why"),
    [
        ("", moves.Why.NO_NAME),
        ("samui", moves.Why.THERE),
        ("..", moves.Why.BAD_NAME),
        ("notes.txt", moves.Why.A_FILE),
    ],
)
def test_a_folder_that_cannot_be_made(s3: Any, name: str, why: moves.Why) -> None:
    page = Page()
    answer = page.post("/move/new", **{"in": "trips", "name": name, "back": "/browse"})
    assert answer.status_code == 409 and why.value in words(answer.text)
    assert "<h1>New folder</h1>" in answer.text
    assert f'name="name" value="{name}"' in answer.text  # kept, to change it
    assert 'name="in" value="trips"' in answer.text and page.synced == []


def test_a_new_folder_needs_a_sign_in_and_this_page(s3: Any) -> None:
    page = Page(connect=lambda: auth.Connection(auth.SignIn.NOT_SIGNED_IN, REGION))
    answer = page.post("/move/new", name="Family")
    assert answer.status_code == 409 and 'href="/sign-in"' in answer.text
    assert NOT_SIGNED_IN in words(answer.text)
    for path in ("/move/new", "/move/remove"):
        assert page.client.post(path, data={"csrf": "no", "name": "x"}).status_code == 403


def test_a_folder_name_is_never_markup(s3: Any) -> None:
    page = Page()
    url = new_folder(page, "<i>x<")
    text = page.get(url)
    assert "<i>" not in text and "&lt;i&gt;x&lt;" in text
    answer = page.post("/move/new", name='"><i>/..')
    assert answer.status_code == 409 and "<i>" not in answer.text


def test_folder_catalog_cannot_be_read(s3: Any) -> None:
    page = Page()
    catalog.catalog_path().write_bytes(b"not a catalog at all")
    answer = page.post("/move/new", name="x")
    assert answer.status_code == 409 and NO_CATALOG in words(answer.text)


# --- several folders at once -----------------------------------------------------------


def test_folders_and_a_file_move_together(s3: Any) -> None:
    page = Page()
    with catalog.open_catalog() as cat:
        bf.add(cat, "Alps/IMG_9.jpg", collection="trips", bucket=BUCKET)
    ticked = {
        "folder": ["trips/Samui", "trips/Alps", "trips/Alps"],
        "file": [reference("data/trips/notes.txt")],
        "back": "/browse?collection=trips",
    }
    before = where()
    answer = page.post("/move", **ticked)
    text = words(answer.text)
    assert answer.status_code == 200 and where() == before
    assert "Move 2 folders and 1 file 5 files" in text and "Samui, Alps, notes.txt" in text
    assert re.findall(r'type="hidden" name="folder" value="([^"]*)"', answer.text) == [
        "trips/Samui",
        "trips/Alps",
    ]
    url = page.move(**ticked, to="phone")
    assert "5 files moved to phone ." in words(page.get(url))
    now = where()
    assert now["trips/Samui/beach/IMG_2.jpg"] == "phone/Samui/beach/IMG_2.jpg"
    assert now["trips/Alps/IMG_9.jpg"] == "phone/Alps/IMG_9.jpg"
    assert now["trips/notes.txt"] == "phone/notes.txt"
    assert len(records(s3)) == 1  # one move, so one undo
    page.post("/move/undo", move=parse_qs(urlsplit(url).query)["moved"][0], back=url)
    assert where() == before


def test_a_folder_does_not_move_into_another_ticked_one(s3: Any) -> None:
    page = Page()
    answer = page.post("/move/run", folder=["trips", "phone"], to="phone", back="/browse")
    assert answer.status_code == 409 and moves.Why.INTO_ITSELF.value in words(answer.text)
    assert "Move 2 folders" in words(answer.text)
    assert records(s3) == [] and where() == UNMOVED


def test_a_page_that_goes_with_its_empty_folders_leads_to_the_one_above(s3: Any) -> None:
    """The folder of the page was there only through the empty ones in it."""
    page = Page()
    for name in ("Later", "Sort"):
        page.post("/move/new", **{"in": "trips/Samui", "name": name, "back": "/browse"})
    inside = [reference(f"data/{key}") for key in UNMOVED if key.startswith("trips/Samui/")]
    page.move(file=inside, to="phone", back="/browse")
    here = "/browse?collection=trips&path=Samui"
    assert page.client.get(here).status_code == 200
    both = ["trips/Samui/Later", "trips/Samui/Sort"]
    url = page.post("/move/remove", folder=both, back=here).headers["location"]
    assert url.startswith("/browse?collection=trips&moved=")
    text = page.get(url)
    assert "The empty folders are removed." in words(text) and "Undo" in words(text)
    answer = page.post("/move/undo", move=parse_qs(urlsplit(url).query)["moved"][0], back=url)
    assert "Undone: the folders are back." in words(page.get(answer.headers["location"]))
    assert page.client.get(here).status_code == 200


def test_empty_folders_move_and_go_together(s3: Any) -> None:
    page = Page()
    for name in ("Family", "Work"):
        new_folder(page, name)
    form = page.post("/move", folder=["Family", "Work"], back="/browse")
    assert "<h1>Move 2 folders</h1>" in form.text
    url = page.move(folder=["Family", "Work"], to="trips", back="/browse")
    assert "Empty folders moved to trips ." in words(page.get(url))
    both = ["trips/Family", "trips/Work"]
    answer = page.post("/move/remove", folder=both, back="/browse?collection=trips")
    url = answer.headers["location"]
    assert "The empty folders are removed." in words(page.get(url))
    answer = page.post("/move/undo", move=parse_qs(urlsplit(url).query)["moved"][0], back=url)
    assert "Undone: the folders are back." in words(page.get(answer.headers["location"]))
    answer = page.post("/move/remove", folder=[*both, "trips/Samui"], back="/browse")
    assert answer.status_code == 409 and moves.Why.NOT_EMPTY.value in words(answer.text)
    with catalog.open_read_only() as cat:
        assert len(cat.folders(BUCKET)) == 2
