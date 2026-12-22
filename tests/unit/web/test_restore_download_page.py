# SPDX-License-Identifier: Apache-2.0
"""Downloads from the basket page and free-download mode on the Restore page:
specs/restore-downloads. A temporary catalog, temporary folders and moto only."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable, Iterator
from html import unescape
from pathlib import Path
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient

from icedepot.core import catalog, cost, download, restore
from icedepot.web import restore as restore_pages
from icedepot.web.app import create_app
from tests.s3_checksums import BUCKET, REGION, make_bucket
from tests.unit.web.test_restore_page import Page, seen, signed_in

REAL_ROOTS = restore_pages.download_roots
FILES = {"a.jpg": b"first photo", "day 2/b.jpg": b"second photo, longer"}


@pytest.fixture
def session() -> Iterator[boto3.Session]:
    from moto import mock_aws

    with mock_aws():
        boto_session = boto3.Session(region_name=REGION)
        s3 = boto_session.client("s3")
        make_bucket(s3)
        with catalog.open_catalog() as cat:
            cat.start_batch("b1", "Pictures", "trip", bucket=BUCKET)
            for rel, body in FILES.items():
                key = f"data/trip/{rel}"
                s3.put_object(Bucket=BUCKET, Key=key, Body=body, StorageClass="DEEP_ARCHIVE")
                cat.add_object(
                    bucket=BUCKET,
                    key=key,
                    collection="trip",
                    rel_path=rel,
                    size=len(body),
                    sha256=hashlib.sha256(body).hexdigest(),
                    mtime_ns=0,
                    status=catalog.STATUS_VERIFIED,
                )
        yield boto_session


@pytest.fixture(autouse=True)
def at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run downloads in the request, so tests see their result."""
    monkeypatch.setattr(restore_pages, "start_thread", lambda work: work())


@pytest.fixture(autouse=True)
def roots(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> str:
    """Let the page write into the test's temporary folder only."""
    root = os.path.realpath(tmp_path) + os.sep
    monkeypatch.setattr(restore_pages, "download_roots", lambda: (root,))
    return root


def requested(page: Page, free_only: bool = False) -> Any:
    keys = [f"data/trip/{rel}" for rel in FILES]
    with catalog.open_read_only() as cat, restore.open_store() as store:
        store.add_keys(cat, BUCKET, keys)
    data = {"tier": "Bulk", "days": "7", "seen": seen(page)}
    if free_only:
        data["free_only"] = "yes"
    return page.post("/restore/request", data)


def basket_id() -> str:
    with restore.open_store() as store:
        return store.requested(BUCKET)[0].id


def test_download_from_the_basket_page(session: boto3.Session, tmp_path: Path) -> None:
    page = Page(signed_in(session), system="linux")
    assert requested(page).status_code == 303
    one = basket_id()
    page.post(f"/restore/{one}/check", {})
    shown = unescape(page.client.get(f"/restore/{one}").text)
    assert "Download and verify" in shown
    assert str(download.default_folder(one)) in shown
    answer = page.post(f"/restore/{one}/download", {"folder": str(tmp_path / "back")})
    assert answer.status_code == 303
    for rel, body in FILES.items():
        assert (tmp_path / "back" / "trip" / rel).read_bytes() == body
    shown = unescape(page.client.get(f"/restore/{one}").text)
    assert "2 files downloaded and verified" in shown
    assert str(tmp_path / "back" / "trip" / "a.jpg") in shown
    assert "All 2 files are downloaded and verified" in shown
    assert "show-folder" not in shown  # not offered on Linux
    assert page.post(f"/restore/{one}/show-folder", {}).status_code == 404


def test_show_the_downloaded_files(session: boto3.Session, tmp_path: Path) -> None:
    page = Page(signed_in(session))
    opened: list[tuple[Path, str]] = []
    answer = [True, False]

    def show(folder: Path, system: str) -> bool:
        opened.append((folder, system))
        return answer.pop(0)

    app = create_app(page.settings, overview=signed_in(session), system="darwin", show_folder=show)
    cookies = page.client.cookies
    page.client = TestClient(app, base_url=page.client.base_url, follow_redirects=False)
    page.client.cookies = cookies
    requested(page)
    one = basket_id()
    assert page.post(f"/restore/{one}/show-folder", {}).headers["location"].endswith("?shown=no")
    page.post(f"/restore/{one}/download", {"folder": str(tmp_path / "back")})
    assert "Show in Finder" in page.client.get(f"/restore/{one}").text
    assert page.client.post(f"/restore/{one}/show-folder", data={}).status_code == 403
    # The folder comes from the records; one sent by the browser is ignored.
    shown = page.post(f"/restore/{one}/show-folder", {"folder": "/etc"})
    assert shown.headers["location"] == f"/restore/{one}"
    assert opened == [(tmp_path / "back" / "trip", "darwin")]
    failed = page.post(f"/restore/{one}/show-folder", {})
    assert failed.headers["location"] == f"/restore/{one}?shown=no"
    assert "could not be shown" in page.client.get(failed.headers["location"]).text


def test_download_form_needs_the_token(session: boto3.Session, tmp_path: Path) -> None:
    page = Page(signed_in(session))
    requested(page)
    one = basket_id()
    answer = page.client.post(f"/restore/{one}/download", data={"folder": str(tmp_path)})
    assert answer.status_code == 403
    assert not (tmp_path / "trip").exists()


def test_download_form_checks_the_folder(session: boto3.Session) -> None:
    page = Page(signed_in(session))
    requested(page)
    one = basket_id()
    answer = page.post(f"/restore/{one}/download", {"folder": ""})
    assert "Give+a+folder" in answer.headers["location"]
    answer = page.post(f"/restore/{one}/download", {"folder": "relative/path"})
    assert "full+path" in answer.headers["location"]
    answer = page.post("/restore/not-an-id/download", {"folder": str(Path.home())})
    assert answer.status_code == 404


def test_download_problem_is_shown(session: boto3.Session, tmp_path: Path) -> None:
    page = Page(signed_in(session))
    requested(page)
    one = basket_id()
    taken = tmp_path / "file"
    taken.write_bytes(b"")
    page.post(f"/restore/{one}/download", {"folder": str(taken)})
    shown = unescape(page.client.get(f"/restore/{one}").text)
    assert "cannot be made" in shown


def test_download_while_signed_out(session: boto3.Session, tmp_path: Path) -> None:
    page = Page(signed_in(session))
    requested(page)
    one = basket_id()
    signed_out = Page()
    signed_out.post(f"/restore/{one}/download", {"folder": str(tmp_path)})
    assert "Sign in first" in unescape(signed_out.client.get(f"/restore/{one}").text)


def test_one_download_at_a_time() -> None:
    held: list[Callable[[], None]] = []
    runner = restore_pages.DownloadRunner(start=held.append)

    def work(job: restore_pages.DownloadJob) -> str:
        return "done"

    assert runner.run("b1", work)
    assert runner.busy()
    assert not runner.run("b2", work)
    assert runner.job_for("b2") is None
    held.pop()()
    job = runner.job_for("b1")
    assert job is not None and job.error == "done" and not job.running

    def broken(job: restore_pages.DownloadJob) -> str:
        raise RuntimeError("boom")

    assert runner.run("b3", broken)
    held.pop()()
    job = runner.job_for("b3")
    assert job is not None and "unexpected error" in (job.error or "")


def test_running_download_refreshes_the_page(
    session: boto3.Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held: list[Callable[[], None]] = []
    monkeypatch.setattr(restore_pages, "start_thread", held.append)
    page = Page(signed_in(session))
    requested(page)
    one = basket_id()
    page.post(f"/restore/{one}/check", {})
    page.post(f"/restore/{one}/download", {"folder": str(tmp_path)})
    shown = unescape(page.client.get(f"/restore/{one}").text)
    assert '<noscript><meta http-equiv="refresh" content="3"></noscript>' in shown
    assert "0 of 0 files" in shown
    live = page.client.get(f"/restore/{one}/live")
    assert live.text.count('<div class="live"') == 1 and "<html" not in live.text
    assert f'hx-get="/restore/{one}/live"' in live.text
    again = page.post(f"/restore/{one}/download", {"folder": str(tmp_path)})
    assert "already+running" in again.headers["location"]
    held.pop()()
    assert page.client.get(f"/restore/{one}/live").headers["hx-refresh"] == "true"
    shown = unescape(page.client.get(f"/restore/{one}").text)
    assert "http-equiv" not in shown
    assert "2 files downloaded and verified" in shown


def test_free_download_mode_on_the_restore_page(
    session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cost, "free_download_bytes", lambda: len(FILES["a.jpg"]) + 1)
    page = Page(signed_in(session))
    with catalog.open_read_only() as cat, restore.open_store() as store:
        store.add_keys(cat, BUCKET, ["data/trip/a.jpg"])
    shown = unescape(page.client.get("/restore").text)
    assert "Free-download mode" in shown
    assert "Free downloads left this month" in shown
    assert "Counting only IceDepot's downloads on this computer" in shown
    answer = requested(page, free_only=True)
    assert answer.status_code == 303
    assert "moved=1" in answer.headers["location"]
    shown = unescape(page.client.get(answer.headers["location"]).text)
    assert "1 file kept in the restore basket for next month" in shown
    answer = requested(page, free_only=True)
    assert answer.status_code == 400
    assert "Nothing fits" in unescape(answer.text)


def test_download_folder_must_be_in_home_or_another_drive(
    session: boto3.Session, tmp_path: Path
) -> None:
    page = Page(signed_in(session))
    requested(page)
    one = basket_id()
    for folder in (tmp_path.parent / "elsewhere", f"{tmp_path}{os.sep}..{os.sep}escaped"):
        answer = page.post(f"/restore/{one}/download", {"folder": str(folder)})
        assert "another+drive" in answer.headers["location"]
    assert not (tmp_path.parent / "elsewhere").exists()
    assert not (tmp_path.parent / "escaped").exists()
    with restore.open_store() as store:
        assert not store.downloads(one)


def test_home_folder_is_a_download_root() -> None:
    home = os.path.realpath(os.path.expanduser("~")).rstrip(os.sep) + os.sep
    assert home in REAL_ROOTS()
    assert all(root.endswith(os.sep) for root in REAL_ROOTS())


def test_download_that_ends_while_the_page_is_made(
    session: boto3.Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page read the records just before the end: it follows on, so the end is shown."""
    held: list[Callable[[], None]] = []
    monkeypatch.setattr(restore_pages, "start_thread", held.append)
    page = Page(signed_in(session))
    requested(page)
    one = basket_id()
    page.post(f"/restore/{one}/check", {})
    page.post(f"/restore/{one}/download", {"folder": str(tmp_path / "back")})
    read = restore.Store.downloads

    def then_it_ends(store: restore.Store, basket: str) -> Any:
        records = read(store, basket)
        if held:
            held.pop()()
        return records

    monkeypatch.setattr(restore.Store, "downloads", then_it_ends)
    assert 'id="restore-live"' in page.client.get(f"/restore/{one}").text
    assert page.client.get(f"/restore/{one}/live").headers["hx-refresh"] == "true"
    shown = unescape(page.client.get(f"/restore/{one}").text)
    assert "All 2 files are downloaded and verified" in shown
