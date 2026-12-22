# SPDX-License-Identifier: Apache-2.0
"""The lock sign and the unlock page: specs/bucket-files, specs/web-design. moto only."""

from __future__ import annotations

import html
import json
import re
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from icedepot.core import auth, bucket_files, config, marker, status
from icedepot.web.app import create_app
from icedepot.web.lock import READ_AGAIN_SECONDS, LockWatch
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes
from tests.s3_checksums import BUCKET, REGION, make_bucket
from tests.unit.web.conftest import PORT


def lock(minutes: float = 10, lock_id: str = "0badf00d", device: str = "laptop") -> marker.Lock:
    expires = datetime.now(UTC) + timedelta(minutes=minutes)
    since = expires - timedelta(minutes=45)
    return marker.Lock(lock_id, device, marker.format_time(since), marker.format_time(expires))


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        yield client


def put(s3: Any, found: marker.Lock | None) -> None:
    body = marker.Marker(catalog=CATALOG, lock=found).to_bytes()
    s3.put_object(Bucket=BUCKET, Key=bucket_files.MARKER_KEY, Body=body)


CATALOG = marker.CatalogInfo(3, "_catalog/k", "studio", "2026-01-01T00:00:00Z")


def stored(s3: Any) -> dict[str, Any]:
    body = s3.get_object(Bucket=BUCKET, Key=bucket_files.MARKER_KEY)["Body"].read()
    document: dict[str, Any] = json.loads(body)
    return document


def with_lock(found: marker.Lock | None) -> status.Overview:
    ready = fakes.overview(auth.SignIn.READY, fakes.all_ok())()
    return status.Overview(ready.connection, ready.results, lock=found)


def moto_connect() -> auth.Connection:
    return auth.connect(settings=config.Settings(region=REGION))


class Page:
    def __init__(
        self,
        found: marker.Lock | None = None,
        connect: Callable[[], auth.Connection] = moto_connect,
    ) -> None:
        settings = ServerSettings(port=PORT)
        app = create_app(settings, overview=lambda: with_lock(found), connect=connect)
        self.client = TestClient(app, base_url=f"http://127.0.0.1:{PORT}", follow_redirects=False)
        self.client.cookies.set(TOKEN_COOKIE, settings.token)
        self.csrf = csrf_token(settings.token)

    def text(self, path: str) -> str:
        return self.client.get(path).text

    def form(self) -> dict[str, str]:
        pairs = re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', self.text("/unlock"))
        return {name: html.unescape(value) for name, value in pairs}

    def send(self, form: dict[str, str], **more: str) -> Any:
        return self.client.post("/unlock", data={**form, **more})


def signed(text: str) -> bool:
    """Whether the frame shows the lock sign."""
    return 'class="lock-sign" href="/unlock"' in text


def test_every_page_shows_the_lock_of_another_run() -> None:
    page = Page(lock())
    assert not signed(page.text("/library"))  # nothing asked yet, and nothing waited for
    page.text("/")
    for path in ("/library", "/archive", "/health", "/nowhere-at-all"):
        text = page.client.get(path, headers={"accept": "text/html"}).text
        assert signed(text), path
        assert re.search(r"<strong>Archive locked</strong> by laptop", text)


def test_no_sign_without_a_lock_that_holds() -> None:
    for found in (None, lock(-1)):
        page = Page(found)
        assert not signed(page.text("/"))
        assert '<span id="lock-sign" hidden' in page.text("/library")


def test_no_sign_for_the_work_of_this_app(s3: Any) -> None:
    held = marker.acquire(s3, BUCKET)
    page = Page(held.lock)
    assert not signed(page.text("/"))
    text = page.text("/unlock")
    assert "This IceDepot holds the lock itself" in text
    assert "<form" not in text
    answer = page.send(
        {"csrf": page.csrf, "lock": held.lock.id, "expires": held.lock.expires, "sure": "on"}
    )
    assert answer.status_code == 409
    assert stored(s3)["lock"]["id"] == held.lock.id


def test_unlock(s3: Any) -> None:
    found = lock()
    put(s3, found)
    page = Page(found)
    assert signed(page.text("/"))
    text = page.text("/unlock")
    assert re.search(r"<dt>Locked by</dt><dd>laptop</dd>", text)
    assert "5 min ago" in text  # its last sign of life
    assert "Only do this when IceDepot is not working on laptop." in text
    form = page.form()
    assert (form["lock"], form["expires"]) == (found.id, found.expires)

    unsure = page.send(form)
    assert unsure.status_code == 400 and "tick the box to confirm" in unsure.text
    assert stored(s3)["lock"] is not None

    done = page.send(form, sure="on")
    assert done.status_code == 200 and "The archive is not locked any more." in done.text
    assert not signed(done.text)
    assert stored(s3)["lock"] is None
    assert stored(s3)["catalog"] == vars(CATALOG)
    assert page.send(form, sure="on").status_code == 200  # gone already: nothing to refuse


@pytest.mark.parametrize(
    ("now", "says"),
    [
        (lock(14), "it was renewed since this page was shown"),
        (lock(12, "cafecafe", "studio"), "another run has taken a new one"),
    ],
)
def test_only_the_lock_shown_is_removed(s3: Any, now: marker.Lock, says: str) -> None:
    put(s3, lock(10))
    page = Page()
    form = page.form()
    put(s3, now)
    refused = page.send(form, sure="on")
    assert refused.status_code == 409 and says in refused.text
    assert f"IceDepot is not working on {now.device}" in refused.text  # the lock of now
    assert f'name="expires" value="{now.expires}"' in refused.text
    assert signed(refused.text)
    assert stored(s3)["lock"]["id"] == now.id


def test_a_lock_of_this_computer_says_so(s3: Any) -> None:
    put(s3, lock(device=marker.device_name()))
    assert "this computer: an IceDepot that was stopped" in Page().text("/unlock")


def test_nothing_to_unlock(s3: Any) -> None:
    page = Page()
    assert "The archive is not locked. There is nothing to do." in page.text("/unlock")
    put(s3, lock(-3))
    text = page.text("/unlock")
    assert "The next archive run replaces it." in text and "<form" not in text


def test_the_lock_cannot_be_read(s3: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key=bucket_files.MARKER_KEY, Body=b"{bad")
    assert "Run icedepot unlock in a terminal" in Page().text("/unlock")
    newer = json.dumps({"icedepot": marker.KIND, "layout_version": 99}).encode()
    s3.put_object(Bucket=BUCKET, Key=bucket_files.MARKER_KEY, Body=newer)
    page = Page()
    assert "The lock could not be read." in page.text("/unlock")
    refused = page.send({"csrf": page.csrf, "lock": "a", "expires": "b", "sure": "on"})
    assert refused.status_code == 500 and "The lock was not removed." in refused.text
    for state, says in (
        (auth.SignIn.NOT_SIGNED_IN, "Not signed in, so"),
        (auth.SignIn.OFFLINE, "AWS cannot be reached"),
        (auth.SignIn.ROOT, "signed in as the root user"),
        (auth.SignIn.SETUP_MISSING, "setup is not done"),
    ):
        signed_out = Page(connect=lambda state=state: auth.Connection(state, REGION))  # type: ignore[misc]
        assert says in signed_out.text("/unlock")
    assert signed_out.send({"csrf": signed_out.csrf, "sure": "on"}).status_code == 409


def test_unlock_needs_the_form_of_the_page(s3: Any) -> None:
    put(s3, lock())
    page = Page()
    refused = page.send({**page.form(), "csrf": "wrong"}, sure="on")
    assert refused.status_code == 403
    assert stored(s3)["lock"] is not None


def test_a_name_from_the_bucket_is_only_text(s3: Any) -> None:
    put(s3, lock(device="<script>x</script>"))
    assert "<script>x" not in Page().text("/unlock")


class Watch:
    """A LockWatch with a clock and a bucket the test sets."""

    def __init__(self, bucket: marker.Lock | Exception | None) -> None:
        self.now, self.reads, self.bucket = 0.0, 0, bucket
        self.work: list[Callable[[], None]] = []
        self.watch = LockWatch(self.read, start=self.work.append, clock=lambda: self.now)

    def read(self, _: auth.Connection) -> marker.Lock | None:
        self.reads += 1
        if isinstance(self.bucket, Exception):
            raise self.bucket
        return self.bucket


def test_an_old_sign_is_read_again_in_the_background() -> None:
    found = lock()
    at = Watch(found)
    assert at.watch.sign() is None and not at.work  # no sign-in known: nothing to ask
    at.watch.keep(with_lock(None))
    assert at.watch.sign() is None and not at.work  # just read
    at.now = READ_AGAIN_SECONDS
    assert at.watch.sign() is None and at.watch.sign() is None
    assert len(at.work) == 1  # one read at a time, and no page waited
    at.work.pop()()
    assert at.watch.sign() == found and at.reads == 1

    at.now, at.bucket = at.now + READ_AGAIN_SECONDS, RuntimeError("no network")
    assert at.watch.sign() == found
    at.work.pop()()
    assert at.watch.sign() == found and not at.work  # kept, and not asked at each page


def test_a_read_that_began_before_an_unlock_does_not_bring_the_lock_back() -> None:
    found = lock()
    at = Watch(found)
    at.watch.keep(with_lock(found))
    at.watch.removed(found.id)
    at.watch.saw(found)
    assert at.watch.sign() is None
    another = lock(lock_id="another")
    at.watch.saw(another)
    assert at.watch.sign() == another


def test_signed_out_asks_nothing() -> None:
    at = Watch(lock())
    at.watch.keep(fakes.overview()())
    at.now = READ_AGAIN_SECONDS * 5
    assert at.watch.sign() is None and not at.work
