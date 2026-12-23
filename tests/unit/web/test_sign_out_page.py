# SPDX-License-Identifier: Apache-2.0
"""The sign-out page (specs/aws-sign-in), with a stand-in for the AWS CLI and moto for the work
that a sign-out stops."""

from __future__ import annotations

import dataclasses
import html
import re
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from icedepot.core import (
    archive,
    archive_delete,
    archive_job,
    auth,
    aws_login,
    catalog,
    config,
    marker,
    place_delete,
    status,
    sync,
)
from icedepot.web import delete_places, previews, shell, sign_in, sign_out
from icedepot.web import runner as web_runner
from icedepot.web.app import create_app
from icedepot.web.archive import ArchiveRunner
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from icedepot.web.sign_out import SignOutDesk, Step
from tests import fakes
from tests.aws_cli import NEW, OLD, said, signed_in, stand_in, token_file, wait_for
from tests.s3_checksums import BUCKET, REGION, emulate_checksums, make_bucket
from tests.unit.web import test_sign_in_page
from tests.unit.web.conftest import PORT
from tests.unit.web.test_archive_page import data_keys, new_job, write

log = test_sign_in_page.log  # the AWS settings of each test, and the notes of the stand-in
READY = fakes.overview(auth.SignIn.READY, fakes.all_ok())


class Page(test_sign_in_page.Page):
    """A browser tab. AWS answers "signed in" as long as the sign-in's file is there."""

    def __init__(self, cli: aws_login.Cli | None, **options: Any) -> None:
        super().__init__(cli, **options)
        self.out: SignOutDesk = self.app.state.sign_out_desk
        self.out._find_cli = lambda: cli

    def overview(self) -> status.Overview:
        self.looks += 1
        return READY() if token_file(NEW).exists() else fakes.overview()()

    def press(self) -> str:
        answer = self.post("/sign-out")
        assert answer.status_code == 303
        return str(answer.headers["location"])

    def ended(self) -> str:
        """Press the button and wait for the end. The page then."""
        where = self.press()
        wait_for(lambda: (attempt := self.out.view()) is not None and attempt.over)
        return self.text(where)


@pytest.fixture
def page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Page:
    signed_in(monkeypatch)
    return Page(stand_in(tmp_path, "works"))


def with_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str) -> Page:
    signed_in(monkeypatch)
    return Page(stand_in(tmp_path, mode))


def words(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text))


# --- The page -------------------------------------------------------------------------


def test_the_page_says_what_changes(page: Page, log: Path) -> None:
    text = words(page.text("/sign-out"))
    assert "Signed in as icedepot (AWS account 123456789012)" in text
    assert "removes the AWS sign-in from this computer" in text
    assert "AWS itself is not told" in text and "up to 90 days" in text
    assert f"list-sessions --status ACTIVE --principal-arn {NEW}" in text
    assert "aws logout Copy" in text
    assert "is under way" not in text and "Stop and sign out" not in text
    assert said(log) == []  # nothing runs before the button is pressed


def test_signs_out(page: Page, log: Path) -> None:
    page.client.get("/")
    assert "Signed in as icedepot" in page.text("/about")
    text = page.ended()
    assert "You are signed out" in text and "AWS itself is not told" in text
    assert "hx-get" not in text  # nothing more to wait for
    assert not token_file(NEW).exists()
    assert [run["arguments"] for run in said(log)] == [
        ["logout", "--profile=default", "--color", "off"]
    ]
    about = page.text("/about")  # every page knows, and none offers it any more
    assert "Not signed in" in about and 'href="/sign-out"' not in about
    assert "nothing to sign out of" in page.text("/sign-out")
    assert page.press() == "/sign-out"  # an old tab: nothing happens
    assert len(said(log)) == 1


def test_the_ways_to_it(page: Page) -> None:
    page.client.get("/")
    link = '<a id="sign-out-link" class="minor" href="/sign-out">'
    assert link in page.text("/about")
    health_page = page.text("/health")
    assert health_page.count('href="/sign-out"') == 2  # the menu and the card
    assert 'href="/sign-out">Sign out</a> to remove' in page.text("/sign-in")
    assert re.search(r'href="/health" aria-current="true"', page.text("/sign-out"))


def test_the_live_part_brings_the_menu(page: Page) -> None:
    where = page.press()
    wait_for(lambda: page.out.view().over)  # type: ignore[union-attr]
    live = page.text(where.replace("?", "/live?") + "&mark=stopping")
    assert "You are signed out" in live and 'id="health-side"' in live and 'id="run-pill"' in live
    assert '<span id="sign-out-link" hidden hx-swap-oob="true">' in live
    again = page.client.get(where.replace("?", "/live?") + "&mark=over")
    assert again.text == "" and again.headers["hx-reswap"] == "none"
    assert page.client.get("/sign-out/live?run=9").headers["hx-refresh"] == "true"


def test_no_sign_out_without_the_token_of_the_page(page: Page) -> None:
    assert page.client.post("/sign-out", data={"csrf": "wrong"}).status_code == 403
    assert token_file(NEW).exists() and page.out.view() is None


def test_other_profiles_are_named_and_stay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    signed_in(
        monkeypatch,
        *("[profile work]", f"login_session = {NEW}", "[profile other]", f"login_session = {OLD}"),
    )
    token_file(OLD).touch()
    page = Page(stand_in(tmp_path, "works"))
    text = words(page.text("/sign-out"))
    assert 'So is the profile "work" : AWS keeps' in text.replace('"work":', '"work" :')
    assert '"other"' not in text
    page.ended()
    assert token_file(OLD).exists()


@pytest.mark.parametrize("line", ["aws_access_key_id = AKIAFAKE", "sso_account_id = 1"])
def test_other_kinds_of_sign_in_are_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, log: Path, line: str
) -> None:
    token = signed_in(monkeypatch, line)
    page = Page(stand_in(tmp_path, "works"))
    text = page.text("/sign-out")
    assert "is set up another way" in text and "<form" not in text and "AKIAFAKE" not in text
    assert page.press() == "/sign-out"
    assert token.exists() and said(log) == []


# --- When it does not work --------------------------------------------------------------


def test_a_logout_that_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text = with_mode(tmp_path, monkeypatch, "logout fails").ended()
    assert "Signing out did not work" in text and "You are signed out" not in text
    assert "aws logout" in text


def test_without_a_usable_aws_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    signed_in(monkeypatch)
    count = auth._sign_outs.count()
    old = Page(stand_in(tmp_path, "works", (2, 31, 0))).ended()
    assert "You are still signed in" in old and "version 2.31.0" in old
    assert '<a class="button" href="/sign-out">' in old  # check again, on this page
    assert "does not start" in Page(None).ended()
    monkeypatch.setattr(aws_login, "places", lambda system="linux": [])
    assert "did not find it" in Page(None).ended()
    assert auth._sign_outs.count() == count and token_file(NEW).exists()  # nothing changed


def test_an_unexpected_error(page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object) -> bool:
        raise RuntimeError("no")

    monkeypatch.setattr(aws_login, "sign_out", broken)
    assert "Signing out did not work" in page.ended()
    assert page.desk.hold()  # signing in works again
    assert not page.out._runner.busy


# --- One at a time ---------------------------------------------------------------------


def test_two_tabs_and_a_sign_in_meanwhile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, log: Path
) -> None:
    page = with_mode(tmp_path, monkeypatch, "logout slowly")
    assert page.press() == page.press() == "/sign-out?run=1"
    answer = page.post("/sign-in", region="eu-west-3")
    assert answer.headers["location"] == "/sign-out"
    assert "this computer…" in page.text("/sign-out") or "Stopping" in page.text("/sign-out")
    wait_for(lambda: page.out.view().over)  # type: ignore[union-attr]
    assert len(said(log)) == 1
    assert page.begin() == "/sign-in?run=1"
    page.desk.close()


def test_no_sign_out_during_a_sign_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    page = with_mode(tmp_path, monkeypatch, "waits")
    page.begin()
    page.until(lambda attempt: attempt.page)
    assert "A sign-in is under way" in page.text("/sign-out")
    assert page.press() == "/sign-out"
    assert token_file(NEW).exists()
    page.desk.close()


# --- Work under way --------------------------------------------------------------------


class Uploading:
    """A server with real sessions on moto, whose first upload of a file waits for the test."""

    def __init__(self, tmp_path: Path, wait_seconds: float, held: str = "data/") -> None:
        self.begun, self.go_on = threading.Event(), threading.Event()
        self.held = held
        make_bucket(boto3.client("s3", region_name=REGION))
        self.connection = auth.connect(settings=config.Settings(region=REGION))
        session = self.connection.session
        assert session is not None
        emulate_checksums(session)
        session.events.register("before-parameter-build.s3.PutObject", self._hold)
        self.gone = False
        self.runner = ArchiveRunner(self.overview, new_job=new_job)
        self.desk = SignOutDesk(
            sign_in.SignInDesk(),
            self.runner,
            self._after,
            find_cli=lambda: stand_in(tmp_path, "works"),
            wait_seconds=wait_seconds,
        )
        for name in ("one", "two"):
            for file in ("a.jpg", "b.jpg"):
                write(tmp_path / name / file, f"{name}{file}".encode())
            self.runner.plan(tmp_path / name, None)
        wait_for(lambda: all(one.job.view().can_upload for one in self.runner.reviews()))
        self.first, self.second = self.runner.reviews()
        for one in self.runner.reviews():
            assert self.runner.upload(one.id, one.job.view().shown)
        assert self.begun.wait(20)

    def _hold(self, params: dict[str, Any], **_: Any) -> None:
        if str(params.get("Key")).startswith(self.held):
            self.begun.set()
            assert self.go_on.wait(20)

    def _after(self) -> None:
        self.gone = True

    def overview(self) -> status.Overview:
        if self.gone:
            return fakes.overview()()
        return status.Overview(self.connection, fakes.all_ok())

    def step(self) -> Step | None:
        attempt = self.desk.view()
        return attempt.step if attempt is not None else None

    def lock(self) -> marker.Lock | None:
        return marker.load(boto3.client("s3", region_name=REGION), BUCKET).marker.lock


@pytest.fixture
def cloud(
    monkeypatch: pytest.MonkeyPatch, log: Path, tmp_path: Path
) -> Iterator[pytest.MonkeyPatch]:
    signed_in(monkeypatch)
    # moto needs keys of its own; the profile is what the sign-out reads.
    monkeypatch.setattr(aws_login, "_other_kind", lambda values: "")
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    with mock_aws():
        yield monkeypatch


def test_an_upload_ends_its_file_first(cloud: pytest.MonkeyPatch, tmp_path: Path) -> None:
    server = Uploading(tmp_path, wait_seconds=60)
    server.desk.begin()
    wait_for(lambda: server.first.job.view().stop_requested)
    assert server.step() is Step.STOPPING and token_file(NEW).exists()
    server.go_on.set()
    wait_for(lambda: server.step() is Step.OVER)
    assert not token_file(NEW).exists()
    assert server.runner.wait(20)
    assert data_keys(boto3.Session(region_name=REGION)) == ["data/one/a.jpg"]
    state = server.first.job.view()
    assert state.phase is archive_job.Phase.STOPPED and not state.lock_left
    assert server.lock() is None  # given back before the sign-out
    assert server.second.job.view().phase is archive_job.Phase.PLANNED  # it did not start
    assert "so the next ones wait" in server.runner.paused_by


def test_a_very_large_file_is_cut_short(cloud: pytest.MonkeyPatch, tmp_path: Path) -> None:
    server = Uploading(tmp_path, wait_seconds=0.2)
    server.desk.begin()
    wait_for(lambda: server.lock() is None)
    assert server.first.job.view().running  # the lock was given back for it
    server.go_on.set()
    wait_for(lambda: server.step() is Step.OVER)
    assert not token_file(NEW).exists()
    assert server.runner.wait(20)
    assert data_keys(boto3.Session(region_name=REGION)) == []  # its keys no longer work
    assert server.first.job.view().phase is archive_job.Phase.STOPPED


def test_work_that_never_ends_does_not_hold_the_sign_out(
    cloud: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cloud.setattr(sign_out, "CUT_SECONDS", 0.2)
    server = Uploading(tmp_path, wait_seconds=0.2)
    server.desk.begin()
    wait_for(lambda: server.step() is Step.OVER)
    assert not token_file(NEW).exists() and server.first.job.view().running
    server.go_on.set()
    assert server.runner.wait(20)


def test_the_records_of_a_cut_upload_come_with_the_next(
    cloud: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The first file is archived, the second one is cut."""
    server = Uploading(tmp_path, wait_seconds=0.2, held="data/one/b.jpg")
    server.desk.begin()
    wait_for(lambda: server.lock() is None)
    server.go_on.set()
    wait_for(lambda: server.step() is Step.OVER)
    assert server.runner.wait(20)
    result = server.first.job.view().result
    assert result is not None and result.manifest_error == "You signed out of AWS"
    assert data_keys(boto3.Session(region_name=REGION)) == ["data/one/a.jpg"]
    s3 = boto3.client("s3", region_name=REGION)
    with catalog.open_catalog() as cat:
        recovered = archive.finish_unfinished(s3, BUCKET, cat)
    assert recovered.batches == (result.batch_id,) and recovered.manifests


def test_the_button_ends_the_keys_in_memory(cloud: pytest.MonkeyPatch, tmp_path: Path) -> None:
    server = Uploading(tmp_path, wait_seconds=60)
    cloud.setattr(server.desk, "_find_cli", lambda: stand_in(tmp_path, "logout slowly"))
    before = server.connection.client("s3")
    server.go_on.set()
    server.desk.begin()
    wait_for(lambda: server.step() is Step.REMOVING)
    meanwhile = auth.connect(settings=config.Settings(region=REGION))
    assert server.step() is Step.REMOVING
    assert meanwhile.state is auth.SignIn.NOT_SIGNED_IN  # the sign-in is on its way out
    wait_for(lambda: server.step() is Step.OVER)
    with pytest.raises(auth.SignedOut):
        before.list_objects_v2(Bucket=BUCKET)
    assert server.runner.wait(20)


class Deleting:
    """A delete under way, as the delete page starts it: outside the runner, with the lock."""

    def __init__(self, tmp_path: Path, wait_seconds: float) -> None:
        self.server = Uploading(tmp_path, wait_seconds=60)
        self.server.go_on.set()
        assert self.server.runner.wait(20)
        self.server.desk._wait_seconds = wait_seconds
        with catalog.open_catalog() as cat:
            self.plan = archive_delete.plan(cat, BUCKET, ["data/one/a.jpg"])
        self.begun, self.go_on = threading.Event(), threading.Event()
        self.admin = auth.admin_client(self.server.connection)
        self.admin.meta.events.register("before-parameter-build.s3.DeleteObjects", self._hold)
        self.s3 = self.server.connection.client("s3")
        self.outcomes: list[archive_delete.Outcome] = []
        self.thread = threading.Thread(target=self._run)
        self.thread.start()
        assert self.begun.wait(20)

    def _hold(self, **_: Any) -> None:
        self.begun.set()
        assert self.go_on.wait(20)

    def _run(self) -> None:
        self.outcomes.append(
            archive_delete.run(self.plan, s3=self.s3, admin_s3=self.admin, confirmed=True)
        )

    def end(self) -> archive_delete.Outcome:
        self.go_on.set()
        wait_for(lambda: self.server.step() is Step.OVER)
        self.thread.join(20)
        assert not token_file(NEW).exists() and self.server.lock() is None
        [outcome] = self.outcomes
        return outcome


def test_a_delete_ends_first(cloud: pytest.MonkeyPatch, tmp_path: Path, page: Page) -> None:
    delete = Deleting(tmp_path, wait_seconds=60)
    assert "deleting from the archive" in page.text("/sign-out")
    delete.server.desk.begin()
    time.sleep(0.3)
    assert delete.server.step() is Step.STOPPING and token_file(NEW).exists()
    outcome = delete.end()
    assert outcome.result.deleted and not outcome.result.failed and outcome.saved is not None
    keys = data_keys(boto3.Session(region_name=REGION))
    assert "data/one/a.jpg" not in keys and "data/one/b.jpg" in keys


def test_the_delete_of_a_folder_stops_after_the_files_under_way(
    cloud: pytest.MonkeyPatch, tmp_path: Path, page: Page
) -> None:
    server = Uploading(tmp_path, wait_seconds=60)
    server.go_on.set()
    assert server.runner.wait(20)
    deleter = delete_places.Deleter(server.runner)
    server.desk._stop_delete = deleter.stop
    with catalog.open_catalog() as cat:
        wanted = place_delete.plan(cat, BUCKET, folders=[("one", "")])
    begun, go_on = threading.Event(), threading.Event()

    def hold(**_: Any) -> None:
        begun.set()
        assert go_on.wait(20)

    admin = auth.admin_client(server.connection)
    admin.meta.events.register("before-parameter-build.s3.DeleteObjects", hold)
    assert deleter.start(delete_places.RunView("one", wanted, "/browse"), server.connection, admin)
    assert begun.wait(20)
    server.desk.begin()
    wait_for(lambda: (view := deleter.view()) is not None and view.stopping)
    assert server.step() is Step.STOPPING and token_file(NEW).exists()
    go_on.set()
    wait_for(lambda: server.step() is Step.OVER)
    assert not token_file(NEW).exists() and server.lock() is None
    view = deleter.view()
    assert view is not None and view.outcome is not None and view.outcome.stopped
    assert view.outcome.deleted == 1
    with catalog.open_catalog() as cat:
        left = cat.object_by_key("data/one/b.jpg", BUCKET)
        assert left is not None and left.status == catalog.STATUS_VERIFIED
    assert page.out._stop_delete.__name__ == "stop"  # the app connects the two


def test_a_delete_that_takes_too_long_gives_the_lock_back(
    cloud: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    delete = Deleting(tmp_path, wait_seconds=0.2)
    delete.server.desk.begin()
    wait_for(lambda: delete.server.lock() is None)
    assert delete.thread.is_alive()
    assert delete.end().result.failed
    assert "data/one/a.jpg" in data_keys(boto3.Session(region_name=REGION))


def test_a_sync_that_takes_too_long_gives_the_lock_back(
    cloud: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    server = Uploading(tmp_path, wait_seconds=60)
    server.go_on.set()
    assert server.runner.wait(20)
    server.desk._wait_seconds = 0.2
    with catalog.open_catalog() as cat:  # something new to save
        cat.set_places(BUCKET, [("data/one/a.jpg", "elsewhere", "a.jpg")], {})
    begun, go_on = threading.Event(), threading.Event()
    s3 = server.connection.client("s3")

    def hold(params: dict[str, Any], **_: Any) -> None:
        if str(params["Key"]).startswith("_catalog/"):
            begun.set()
            assert go_on.wait(20)

    s3.meta.events.register("before-parameter-build.s3.PutObject", hold)

    def save() -> None:
        with pytest.raises(sync.SyncError, match="You signed out of AWS"):
            sync.sync(s3, BUCKET)

    assert server.runner.run_other(save) and begun.wait(20)
    assert server.lock() is not None
    server.desk.begin()
    wait_for(lambda: server.lock() is None)
    go_on.set()
    wait_for(lambda: server.step() is Step.OVER)
    assert server.runner.wait(20) and not token_file(NEW).exists()


def test_a_folder_that_waits_for_an_audit(cloud: pytest.MonkeyPatch, tmp_path: Path) -> None:
    runner = ArchiveRunner(fakes.overview(), new_job=new_job)
    write(tmp_path / "one" / "a.jpg", b"a")
    runner.plan(tmp_path / "one", None)
    [review] = runner.reviews()
    wait_for(lambda: review.job.view().can_upload)
    begun, go_on = threading.Event(), threading.Event()

    def audit() -> None:
        begun.set()
        assert go_on.wait(20)

    assert runner.run_other(audit) and begun.wait(20)
    assert runner.upload(review.id, review.job.view().shown)
    runner.hold_uploads(sign_out.HELD)
    assert not runner.alone(lambda: None)
    go_on.set()
    assert runner.wait(20)
    assert runner.alone(lambda: None)
    assert review.job.view().phase is archive_job.Phase.PLANNED
    assert runner.paused_by == sign_out.HELD


def test_icedepot_stops_during_a_sign_out(cloud: pytest.MonkeyPatch, tmp_path: Path) -> None:
    server = Uploading(tmp_path, wait_seconds=60)
    server.desk.begin()
    wait_for(lambda: server.first.job.view().stop_requested)
    server.desk.close()
    assert not token_file(NEW).exists()  # done at once
    assert server.desk.begin() is None
    server.runner.stop()
    server.go_on.set()
    assert server.runner.wait(20)
    assert server.lock() is None  # the upload could still give it back


def test_the_page_names_the_work_it_stops(
    page: Page, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner: ArchiveRunner = page.out._runner
    monkeypatch.setattr(web_runner.ArchiveRunner, "writing", property(lambda self: True))
    text = page.text("/sign-out")
    assert (
        "syncing the catalog, running an audit or deleting" in text and "Stop and sign out" in text
    )
    write(tmp_path / "Tom & Ann" / "a.jpg", b"a")
    number = runner.plan(tmp_path / "Tom & Ann", None)
    monkeypatch.setattr(runner, "uploading", lambda asked: asked == number)
    raw = page.client.get("/sign-out").text
    assert "<strong>Tom &amp; Ann</strong>" in raw
    assert "syncing the catalog" not in html.unescape(raw)


def test_no_button_when_signed_out(page: Page) -> None:
    """The card on the health page shows its button only to somebody signed in."""
    token_file(NEW).unlink()
    assert 'href="/sign-out"' not in page.text("/health")


# --- What was true before -----------------------------------------------------------------


def test_old_addresses_say_what_is_so_now(page: Page) -> None:
    token_file(NEW).unlink()
    first = page.begin()
    page.until(lambda attempt: attempt.over)
    assert "You are signed in</h2>" in page.text(first)
    assert "You are signed out" in page.ended()
    assert "You are signed in</h2>" not in page.text(first)
    out = "/sign-out?run=1"
    assert "You are signed out" in page.text(out)
    page.begin()
    page.until(lambda attempt: attempt.over)
    assert "You are signed out" not in page.text(out) and "Signed in as" in page.text(out)
    live = page.client.get("/sign-out/live?run=1&mark=removing")
    assert live.headers["hx-refresh"] == "true"


def test_an_answer_from_before_does_not_come_back(page: Page) -> None:
    """A look at AWS that began before the sign-out is answered after it."""
    overview = shell.LastOverview(page.overview)
    before = dataclasses.replace(READY().connection, made=auth._sign_outs.count())
    late = status.Overview(before, fakes.all_ok())
    overview.keep(late)
    assert overview.last is late
    page.ended()
    now = overview()
    overview.keep(late)
    assert overview.last is now and now.connection.state is auth.SignIn.NOT_SIGNED_IN


def test_offline_the_way_out_stays(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Offline(Page):
        def overview(self) -> status.Overview:
            return status.Overview(auth.Connection(auth.SignIn.OFFLINE, REGION), [])

    signed_in(monkeypatch)
    page = Offline(stand_in(tmp_path, "works"))
    page.client.get("/")
    text = page.text("/health")
    assert "cannot check who is signed in" in text and "Not signed in to your" not in text
    assert "AWS not reached" in text and text.count('href="/sign-out"') == 2


def test_the_previews_and_the_end_of_the_server(
    page: Page, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Previews sign in again after a sign-out, and a server that stops ends a sign-out first."""
    settings, source = ServerSettings(port=PORT), previews.PreviewSource()
    forgotten: list[bool] = []
    monkeypatch.setattr(source, "forget", lambda: forgotten.append(True))
    cli = stand_in(tmp_path, "logout slowly")
    app = create_app(settings, overview=page.overview, preview_source=source, find_cli=lambda: cli)
    with TestClient(app, base_url=f"http://127.0.0.1:{PORT}") as client:
        client.cookies.set(TOKEN_COOKIE, settings.token)
        desk: SignOutDesk = app.state.sign_out_desk
        assert desk.begin() is not None
        wait_for(lambda: desk.view().step is Step.REMOVING)  # type: ignore[union-attr]
        assert not forgotten
    assert desk.view().over and not token_file(NEW).exists()  # type: ignore[union-attr]
    assert forgotten == [True]
