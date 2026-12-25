# SPDX-License-Identifier: Apache-2.0
"""The catalog sync line and the Sync now button of the health page: specs/catalog-sync."""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import partial
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from icedepot.core import auth, marker, sync
from icedepot.core import status as core_status
from icedepot.web import archive as web_archive
from icedepot.web import human
from icedepot.web.app import create_app
from icedepot.web.catalog_sync import CatalogSyncer
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, make_bucket
from tests.unit.web.conftest import PORT
from tests.unit.web.test_shell import own

UP_TO_DATE = sync.SyncResult(sync.Action.UP_TO_DATE, BUCKET)


def at_once(work: Any) -> None:
    work()


class Page:
    """A signed-in browser tab on a server whose runs happen at once."""

    def __init__(self, overview: Any, run: Any | None = None, start: Any = at_once) -> None:
        self.settings = ServerSettings(port=PORT)
        self.runner = web_archive.ArchiveRunner(overview, start=start)
        self.syncer = CatalogSyncer(self.runner, run)
        app = create_app(self.settings, overview=overview, runner=self.runner, syncer=self.syncer)
        self.client = TestClient(app, base_url=f"http://127.0.0.1:{PORT}", follow_redirects=False)
        self.client.cookies.set(TOKEN_COOKIE, self.settings.token)
        self.csrf = csrf_token(self.settings.token)

    def text(self, path: str = "/health") -> str:
        response = self.client.get(path)
        assert response.status_code == 200
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", own(response.text)))

    def sync_now(self, csrf: str | None = None, origin: str | None = None) -> Any:
        headers = {} if origin is None else {"origin": origin}
        data = {"csrf": self.csrf if csrf is None else csrf}
        return self.client.post("/catalog/sync", data=data, headers=headers)


class Calls:
    def __init__(self, result: sync.SyncResult | Exception = UP_TO_DATE) -> None:
        self.result = result
        self.count = 0

    def __call__(self, connection: auth.Connection, bucket: str) -> sync.SyncResult:
        self.count += 1
        assert bucket.startswith("icedepot-")
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.mark.parametrize("path", ["/", "/health"])
def test_either_page_syncs_once_at_the_start(path: str) -> None:
    calls = Calls()
    page = Page(fakes.overview(auth.SignIn.READY, fakes.all_ok()), calls)
    assert "Catalog up to date with the bucket." in page.text(path)
    page.text()
    assert calls.count == 1


class Clock:
    now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


def connected() -> auth.Connection:
    return fakes.overview(auth.SignIn.READY, fakes.all_ok())().connection


def syncer_of(
    run: Any, start: Any = at_once, clock: Any = None, look: Any = lambda *_: False
) -> CatalogSyncer:
    """``look`` finds something new in the bucket, unless it is given."""
    runner = web_archive.ArchiveRunner(fakes.overview(), start=start)
    return CatalogSyncer(runner, run, clock or Clock(), look)


@pytest.mark.parametrize("result", [UP_TO_DATE, sync.SyncError("no answer")])
def test_a_page_syncs_again_when_the_last_sync_is_old(result: Any) -> None:
    clock, calls = Clock(), Calls(result)
    syncer = syncer_of(calls, clock=clock)
    for seconds, count in ((0, 1), (599, 1), (1, 2), (0, 2), (600, 3), (-7200, 4), (1, 4)):
        clock.now += seconds
        syncer.start_when_old(connected())
        assert calls.count == count


def test_refresh_says_whether_the_catalog_matches_the_bucket() -> None:
    calls = Calls(sync.SyncResult(sync.Action.UP_TO_DATE, str(connected().bucket)))
    syncer = syncer_of(calls)
    assert syncer.refresh(connected()) and syncer.refresh(connected())
    assert calls.count == 2
    for not_synced in (
        sync.SyncError("no answer"),
        RuntimeError("boom"),
        sync.SyncResult(sync.Action.BUSY, str(connected().bucket)),
        sync.SyncResult(sync.Action.UP_TO_DATE, BUCKET),
    ):
        calls.result = not_synced
        assert not syncer.refresh(connected())
    assert not syncer.refresh(fakes.overview()().connection)  # signed out


def test_refresh_does_not_wait_for_an_upload_or_a_slow_sync() -> None:
    held: list[Any] = []
    calls = Calls()
    syncer = syncer_of(calls, start=held.append)
    assert not syncer.refresh(connected(), 0.01)  # it goes on
    held.pop()()
    assert calls.count == 1 and syncer.view().line == "Catalog up to date with the bucket."
    assert syncer._runner._claim()
    assert not syncer.refresh(connected())
    assert calls.count == 1


def test_refresh_syncs_only_when_something_is_new() -> None:
    """So it also answers while another folder uploads, and at once for a large archive."""
    calls = Calls()
    syncer = syncer_of(calls, look=lambda *_: True)
    assert syncer._runner._claim()
    assert syncer.refresh(connected()) and calls.count == 0
    assert not syncer.refresh(fakes.overview()().connection)  # signed out


def test_refresh_when_the_look_fails_or_takes_too_long() -> None:
    def fails(*_: object) -> bool:
        raise sync.SyncError("no answer")

    calls = Calls()
    assert not syncer_of(calls, look=fails).refresh(connected())
    answer = threading.Event()
    assert not syncer_of(calls, look=lambda *_: answer.wait(5)).refresh(connected(), 0.01)
    answer.set()
    assert calls.count == 0


def test_refresh_does_not_trust_a_sync_that_began_before() -> None:
    """It may have looked at the bucket before the other computer deleted a file."""
    looking, look_again, count = threading.Event(), threading.Event(), [0]

    def run(connection: auth.Connection, bucket: str) -> sync.SyncResult:
        count[0] += 1
        looking.set()
        assert look_again.wait(5)
        return sync.SyncResult(sync.Action.UP_TO_DATE, bucket)

    syncer = syncer_of(run, start=lambda work: threading.Thread(target=work).start())
    connection = connected()
    assert syncer.start(connection) and looking.wait(5)
    answers: list[bool] = []
    asked = threading.Thread(target=lambda: answers.append(syncer.refresh(connection)))
    asked.start()
    for _ in range(500):
        if syncer._again:
            break
        time.sleep(0.01)
    look_again.set()
    asked.join(5)
    assert answers == [True] and count == [2]


def test_signed_out_page_does_not_sync() -> None:
    calls = Calls()
    page = Page(fakes.overview(), calls)
    text = page.text()
    assert calls.count == 0
    assert "Sync now" not in text


def test_sync_now_runs_again_and_returns_to_the_health_page() -> None:
    calls = Calls()
    page = Page(fakes.overview(auth.SignIn.READY, fakes.all_ok()), calls)
    html = page.client.get("/health").text
    assert 'action="/catalog/sync"' in html
    assert f'name="csrf" value="{page.csrf}"' in html
    response = page.sync_now()
    assert response.status_code == 303
    assert response.headers["location"] == "/health#catalog"
    assert calls.count == 2


def test_sync_now_without_csrf_is_refused() -> None:
    calls = Calls()
    page = Page(fakes.overview(auth.SignIn.READY, fakes.all_ok()), calls)
    page.text()
    assert page.sync_now(csrf="wrong").status_code == 403
    assert page.client.post("/catalog/sync", data={}).status_code == 403
    assert calls.count == 1


@pytest.mark.parametrize("origin", [f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"])
def test_sync_now_from_the_page_with_its_origin_runs(origin: str) -> None:
    # Browsers send the page's own origin on a form POST under Referrer-Policy: same-origin.
    calls = Calls()
    page = Page(fakes.overview(auth.SignIn.READY, fakes.all_ok()), calls)
    assert page.client.get("/health").headers["referrer-policy"] == "same-origin"
    response = page.sync_now(origin=origin)
    assert response.status_code == 303
    assert calls.count == 2


def test_sync_now_with_an_opaque_origin_is_refused() -> None:
    calls = Calls()
    page = Page(fakes.overview(auth.SignIn.READY, fakes.all_ok()), calls)
    page.text()
    response = page.sync_now(origin="null")
    assert response.status_code == 403
    assert response.text == "Cross-origin request refused.\n"
    assert calls.count == 1


def test_sync_error_is_shown_as_a_problem() -> None:
    page = Page(
        fakes.overview(auth.SignIn.READY, fakes.all_ok()),
        Calls(sync.SyncError("the bucket could not be read")),
    )
    assert "The catalog was not synced: the bucket could not be read." in page.text()


def test_unexpected_error_is_shown_and_the_runner_is_free() -> None:
    page = Page(fakes.overview(auth.SignIn.READY, fakes.all_ok()), Calls(RuntimeError("boom")))
    assert "unexpected error (RuntimeError)" in page.text()
    assert not page.runner.busy


def test_a_downloaded_catalog_says_when_in_local_words(monkeypatch: pytest.MonkeyPatch) -> None:
    saved = datetime(2026, 12, 22, 21, 35).astimezone()
    result = sync.SyncResult(
        sync.Action.DOWNLOADED,
        BUCKET,
        device="laptop",
        saved_at=marker.format_time(saved.astimezone(UTC)),
        objects=3,
    )
    page = Page(fakes.overview(auth.SignIn.READY, fakes.all_ok()), Calls(result))

    # One sync, looked at on three days.
    when = human.when
    for day, words in ((22, "today"), (23, "yesterday"), (26, "on Tue 22 Dec")):
        now = datetime(2026, 12, day, 23, 0).astimezone()
        monkeypatch.setattr(human, "when", partial(when, now=now))
        assert f"Downloaded the catalog saved by laptop {words}, 21:35 (3 objects)." in page.text()


def test_busy_lock_is_shown_as_a_problem() -> None:
    lock = marker.Lock("id", "laptop", "2026-12-17T10:00:00Z", "2026-12-17T10:15:00Z")
    busy = sync.SyncResult(sync.Action.BUSY, BUCKET, lock=lock)
    page = Page(fakes.overview(auth.SignIn.READY, fakes.all_ok()), Calls(busy))
    html = page.client.get("/health").text
    assert "catalog-sync problem" in html
    assert "archive is in use by laptop" in html


def test_sync_waits_while_another_run_is_under_way() -> None:
    held: list[Any] = []
    calls = Calls()
    page = Page(fakes.overview(auth.SignIn.READY, fakes.all_ok()), calls, start=held.append)
    text = page.text()
    assert "Syncing the catalog with the bucket" in text
    assert "Sync now" not in text
    for path in ("/", "/health"):  # both pages follow the sync, with and without JavaScript
        html = page.client.get(path).text
        assert '<noscript><meta http-equiv="refresh" content="3"></noscript>' in html
        assert 'hx-get="/health/live"' in html
    assert page.sync_now().status_code == 303  # refused quietly: a run is under way
    held.pop()()
    assert calls.count == 1
    assert "Catalog up to date with the bucket." in page.text()
    assert 'http-equiv="refresh"' not in page.client.get("/health").text


@pytest.fixture
def session() -> Iterator[boto3.Session]:
    with mock_aws():
        boto_session = boto3.Session(region_name=REGION)
        make_bucket(boto_session.client("s3"))
        yield boto_session


def test_real_sync_with_an_empty_bucket(session: boto3.Session) -> None:
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/x")
    connection = auth.Connection(auth.SignIn.READY, REGION, identity, session=session)
    overview = core_status.Overview(connection, fakes.all_ok())
    page = Page(lambda: overview)
    assert "No catalog in the bucket or on this computer yet: nothing to sync." in page.text()
