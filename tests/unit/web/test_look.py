# SPDX-License-Identifier: Apache-2.0
"""The overview and the health page fill in as AWS answers: specs/home-page, specs/bucket-health."""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from icedepot.core import auth, status
from icedepot.web import look
from icedepot.web.app import create_app
from icedepot.web.catalog_sync import CatalogSyncer
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes
from tests.unit.web.conftest import PORT
from tests.unit.web.test_shell import own

READY = fakes.overview(auth.SignIn.READY, fakes.all_ok())()
SIGNED_OUT = fakes.overview()()


class Aws:
    """An AWS that answers one step each time the test says so."""

    def __init__(self, *answers: status.Overview | Exception) -> None:
        self.answers = answers
        self.looks = 0
        self.work: Callable[[], None] | None = None
        self.now = 0.0
        self._go = threading.Semaphore(0)
        self._did = threading.Semaphore(0)

    def steps(self) -> Iterator[status.Overview]:
        self.looks += 1
        for answer in self.answers:
            self._go.acquire()
            if isinstance(answer, Exception):
                raise answer
            yield answer
            self._did.release()
        self._go.acquire()

    def start(self, work: Callable[[], None]) -> None:
        def run() -> None:
            work()
            self._did.release()

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()

    def answer(self, times: int = 1) -> None:
        for _ in range(times):
            self._go.release()
            assert self._did.acquire(timeout=10)


STEPS = (status.Overview(READY.connection), READY)


class Page:
    def __init__(self, aws: Aws, **options: Any) -> None:
        settings = ServerSettings(port=PORT)
        app = create_app(
            settings,
            overview=lambda: pytest.fail("asked AWS while the page waits"),
            steps=aws.steps,
            start_look=aws.start,
            mfa_on=lambda _: True,
            **options,
        )
        self.client = TestClient(app, base_url=f"http://127.0.0.1:{PORT}")
        self.client.cookies.set(TOKEN_COOKIE, settings.token)

    def get(self, path: str) -> Any:
        response = self.client.get(path)
        assert response.status_code == 200, response.text
        return response


def poll_of(html: str) -> str:
    """The address the page asks for more, or "" when it does not."""
    found = re.search(r'id="aws-poll" hidden hx-get="([^"]+)"', html)
    return found.group(1).replace("&amp;", "&") if found else ""


def swapped(html: str) -> set[str]:
    return set(re.findall(r'id="([\w-]+)"[^>]* hx-swap-oob="true"', html))


@pytest.fixture(autouse=True)
def no_sync(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(CatalogSyncer, "start_when_old", lambda *_: None)


def test_health_opens_at_once_and_fills_in() -> None:
    aws = Aws(*STEPS)
    page = Page(aws)
    html = own(page.get("/health").text)
    assert "Checking your AWS sign-in" in html and "Checking the bucket" in html
    assert "Sync now" not in html
    assert '<noscript><meta http-equiv="refresh" content="0;url=/health?wait=1"></noscript>' in html

    nothing_new = page.get(poll_of(html))
    assert nothing_new.text == "" and nothing_new.headers["HX-Reswap"] == "none"

    aws.answer()  # the sign-in
    html = page.get(poll_of(html)).text
    assert fakes.ACCOUNT in html and "Checking the bucket" in html
    assert "Checking your AWS sign-in" not in html
    assert "Sync now" in html and "Run the audit" in html

    aws.answer()  # the bucket
    html = page.get(poll_of(html)).text
    assert "Your bucket is healthy." in html and "Checking the bucket" not in html
    assert "Run the audit" not in html  # sent once: a ticked box stays ticked
    assert "Asking AWS about your sign-in" in html

    aws.answer()  # its duration and MFA
    html = page.get(poll_of(html)).text
    assert "<dt>MFA </dt><dd>On</dd>" in own(html)
    assert poll_of(html) == ""
    assert {"health-side", "health-top", "health-lede"} <= swapped(html)
    assert "Archive healthy" in html
    assert aws.looks == 1


def test_overview_opens_at_once_and_fills_in() -> None:
    aws = Aws(*STEPS)
    page = Page(aws)
    html = page.get("/").text
    assert "Checking the bucket…" in html and "Getting started" in html
    assert "IceDepot checks your AWS sign-in" in html
    assert "Set up your archive" not in html
    aws.answer()
    # The sign-in leads to a bucket whose records the page does not show yet.
    assert page.get(poll_of(html)).headers["HX-Refresh"] == "true"
    html = page.get("/").text
    assert "Checking the bucket…" in html and "Take a few photos to try it" in html
    aws.answer(2)
    html = page.get(poll_of(html)).text
    assert "2 of 2 bucket checks pass" in html
    assert poll_of(html) == ""
    assert aws.looks == 1


def test_signed_out_overview_does_not_load_again() -> None:
    aws = Aws(SIGNED_OUT)
    page = Page(aws)
    html = page.get("/").text
    aws.answer(2)
    answer = page.get(poll_of(html))
    assert "HX-Refresh" not in answer.headers
    assert "You are not signed in to AWS." in answer.text and "Set up your archive" in answer.text
    assert "The bucket is checked when you are signed in" in answer.text
    assert poll_of(answer.text) == ""


def test_a_part_that_fails_says_so_and_the_rest_stays() -> None:
    aws = Aws(STEPS[0], RuntimeError("boom"))
    page = Page(aws)
    html = page.get("/health").text
    aws.answer(2)
    html = page.get(poll_of(html)).text
    assert "AWS could not be asked: unexpected error (RuntimeError)" in html
    assert "The bucket could not be checked." in html
    assert fakes.ACCOUNT in html
    assert "boom" not in html
    assert poll_of(html) == ""


def test_a_slow_aws_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    aws = Aws(*STEPS)
    page = Page(aws)
    html = page.get("/health").text
    monkeypatch.setattr(look, "LATE_SECONDS", 0.0)
    late = page.get(poll_of(html)).text
    assert "AWS takes longer than usual" in late
    assert page.get(poll_of(late)).headers["HX-Reswap"] == "none"
    aws.answer(3)
    assert "Your bucket is healthy." in page.get(poll_of(late)).text


@pytest.mark.parametrize("path", ["/", "/health"])
def test_without_javascript_the_page_waits_for_everything(path: str) -> None:
    aws = Aws(*STEPS)
    page = Page(aws)
    for _ in range(3):
        aws._go.release()
    html = page.get(f"{path}?wait=1").text
    assert "Checking" not in html and poll_of(html) == ""
    assert 'content="0;url=' not in html
    assert "bucket checks pass" in html or "Your bucket is healthy." in html


# The look itself


def new_look(aws: Aws) -> look.Look:
    kept: list[status.Overview] = []
    return look.Look(aws.steps, lambda _: None, kept.append, start=aws.start, clock=lambda: aws.now)


def test_a_ready_answer_is_shown_again_for_a_minute() -> None:
    aws = Aws(READY)
    one = new_look(aws)
    one.open()
    one.open()  # joins the look under way
    aws.answer(2)
    assert one.open().step == look.COMPLETE
    assert aws.looks == 1
    assert not one.open(again=True).over
    aws.answer(2)
    assert aws.looks == 2
    aws.now = look.FRESH_SECONDS + 1
    assert not one.open().over
    aws.answer(2)
    assert aws.looks == 3


def test_a_signed_out_answer_is_never_kept() -> None:
    aws = Aws(SIGNED_OUT)
    one = new_look(aws)
    one.open()
    aws.answer(2)
    assert not one.open().over  # the person may have signed in since
    aws.answer(2)
    assert aws.looks == 2


def test_before_any_look_nothing_is_asked() -> None:
    aws = Aws(READY)
    assert new_look(aws).now().over
    assert aws.looks == 0


def test_folders_and_archive_open_without_aws() -> None:
    aws = Aws()
    page = Page(aws)
    for path in ("/library", "/browse", "/archive", "/restore"):
        page.get(path)
    assert aws.looks == 0


def test_renew_does_not_take_the_answer_of_an_earlier_look() -> None:
    works: list[Callable[[], None]] = []
    answers = iter([fakes.overview(), fakes.overview(auth.SignIn.READY, fakes.all_ok())])
    aws = look.Look(
        lambda: iter([next(answers)()]), lambda _: None, lambda _: None, start=works.append
    )
    aws.open()
    started = threading.Event()

    def start(work: Callable[[], None]) -> None:
        started.set()
        work()

    aws._start = start
    seen: list[look.Seen] = []
    renewing = threading.Thread(target=lambda: seen.append(aws.renew()))
    renewing.start()
    assert not started.wait(0.1)  # the first look is still under way
    works[0]()
    renewing.join(10)
    assert seen[0].signed_in and started.is_set()


def test_the_end_of_a_look_is_not_the_end_of_the_next_one() -> None:
    aws = Aws(READY)
    one = new_look(aws)
    one.open()
    first = one._ended
    aws.answer(2)
    one.open(again=True)
    first.set()
    assert first.is_set() and not one._ended.is_set()
