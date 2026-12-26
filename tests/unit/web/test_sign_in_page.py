# SPDX-License-Identifier: Apache-2.0
"""The sign-in page (specs/aws-sign-in), with a stand-in for the AWS CLI. No AWS call."""

from __future__ import annotations

import html
import os
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from icedepot.core import auth, aws_login, config
from icedepot.core.aws_login import Problem
from icedepot.web import guide, sign_in
from icedepot.web.app import create_app
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from icedepot.web.sign_in import SignInDesk, Step
from tests import fakes
from tests.aws_cli import NEW, OLD, PAGE, alive, said, stand_in, token_file, wait_for
from tests.unit.web.conftest import PORT

READY = fakes.overview(auth.SignIn.READY, fakes.all_ok())


@pytest.fixture(autouse=True)
def log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in [name for name in os.environ if name.startswith("AWS_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "aws-config"))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "aws-credentials"))
    monkeypatch.setenv("AWS_LOGIN_CACHE_DIRECTORY", str(tmp_path / "aws-login"))
    monkeypatch.setattr(aws_login, "places", lambda system="linux": ["/usr/local/bin/aws"])
    path = tmp_path / "cli.log"
    monkeypatch.setenv("ICEDEPOT_TEST_CLI_LOG", str(path))
    return path


class Page:
    def __init__(
        self,
        cli: aws_login.Cli | None,
        after: auth.Connection | None = None,
        system: str = "linux",
        find_cli: Callable[[], aws_login.Cli | None] | None = None,
    ) -> None:
        settings = ServerSettings(port=PORT)
        self.looks = 0
        self.signed_in = False
        self.after = after or READY().connection
        self.desk = SignInDesk(lambda: self.after, find_cli=find_cli or (lambda: cli))
        self.app = create_app(settings, overview=self.overview, desk=self.desk, system=system)
        self.client = TestClient(
            self.app, base_url=f"http://127.0.0.1:{PORT}", follow_redirects=False
        )
        self.client.cookies.set(TOKEN_COOKIE, settings.token)
        self.csrf = csrf_token(settings.token)

    def overview(self) -> Any:
        self.looks += 1
        return READY() if self.signed_in else fakes.overview()()

    def text(self, path: str = "/sign-in") -> str:
        return html.unescape(self.client.get(path).text)

    def post(self, path: str = "/sign-in", **fields: str) -> Any:
        return self.client.post(path, data={"csrf": self.csrf, **fields})

    def begin(self, region: str = "eu-west-3") -> str:
        answer = self.post(region=region)
        assert answer.status_code == 303
        return str(answer.headers["location"])

    def until(self, ready: Callable[[sign_in.Attempt], object]) -> None:
        def check() -> object:
            attempt = self.desk.view()
            return attempt is not None and ready(attempt)

        wait_for(check)

    def over(self, region: str = "eu-west-3") -> str:
        """Sign in and wait for the end. The page then."""
        where = self.begin(region)
        self.until(lambda attempt: attempt.over)
        return self.text(where)


@pytest.fixture
def made(tmp_path: Path) -> Iterator[Any]:
    pages: list[Page] = []

    def make(mode: str = "works", **options: Any) -> Page:
        pages.append(Page(stand_in(tmp_path, mode), **options))
        return pages[-1]

    yield make
    for page in pages:
        page.desk.close()


def test_the_list_has_the_known_region_chosen(made: Any) -> None:
    text = made().text()
    assert '<option value="">Choose a region</option>' in text and " selected" not in text
    config.save(config.Settings(region="eu-west-3"))
    text = made().text()
    assert '<option value="eu-west-3" selected>Europe (Paris) (eu-west-3)</option>' in text
    assert "Choose a region" not in text and "the region IceDepot uses now" in text


def test_signs_in(made: Any, log: Path) -> None:
    page = made()
    text = page.over()
    assert "You are signed in" in text and "As icedepot, in account 123456789012" in text
    assert "hx-get" not in text  # nothing more to wait for
    assert config.load().region == "eu-west-3"
    assert page.looks == 1  # the overview and the health page ask AWS again
    assert said(log)[0]["arguments"] == ["login", "--region", "eu-west-3", "--color", "off"]
    # A page opened later starts again, and only the address of the attempt shows its end.
    assert "You are signed in</h2>" not in page.text()
    assert "Region of your archive" in page.text()


def test_the_frame_says_so_too(made: Any) -> None:
    page = made()
    page.client.get("/")
    assert "Not signed in" in page.text()
    page.signed_in = True
    where = page.begin()
    page.until(lambda attempt: attempt.over)
    live = page.text(f"/sign-in/live{where.removeprefix('/sign-in')}&mark=browser")
    assert 'id="health-side"' in live and "Signed in as icedepot" in live


def test_waiting_for_the_browser(made: Any) -> None:
    page = made("waits")
    where = page.begin()
    page.until(lambda attempt: attempt.page)
    text = page.text(where)
    assert "Waiting for you to sign in on AWS's page" in text
    assert f'<a href="{PAGE}" target="_blank" rel="noopener noreferrer">' in text
    assert guide.USER_NAME_CHANGED in text  # AWS says why it refuses on its own page only
    assert '<noscript><meta http-equiv="refresh"' in text
    [live] = re.findall(r'hx-get="([^"]+)"', text)
    same = page.client.get(live)
    assert same.text == "" and same.headers["hx-reswap"] == "none"
    assert "Region: Europe (Paris) (eu-west-3). To choose another one, cancel first." in text
    # Another tab, or a second press, joins the sign-in under way.
    assert "Waiting for you to sign in" in page.text()
    assert page.begin("us-east-1") == where
    page.post("/sign-in/cancel", run="1")
    page.until(lambda attempt: attempt.over)
    ended = page.client.get(live).text
    assert "The sign-in was cancelled. Nothing was changed." in ended
    assert ended.lstrip().startswith("<div id=") and "<html" not in ended
    assert config.load().region is None and page.looks == 0


@pytest.mark.parametrize("keep", [True, False])
def test_asks_before_it_replaces_another_sign_in(
    made: Any, log: Path, tmp_path: Path, keep: bool
) -> None:
    (tmp_path / "aws-config").write_text(f"[default]\nlogin_session = {OLD}\n", encoding="utf-8")
    page = made("replaces")
    assert "was last signed in as someone (AWS account 123456789012)" in page.text()
    where = page.begin()
    page.until(lambda attempt: attempt.question)
    text = page.text(where)
    assert "Replace the sign-in of this computer?" in text
    page.post("/sign-in/answer", run="1", old=OLD, new=OLD, replace="yes")  # not what is asked
    page.post("/sign-in/answer", run="2", old=OLD, new=NEW, replace="yes")  # another attempt
    page.post("/sign-in/answer", run="1", old=OLD, new=NEW)
    assert page.desk.view().question
    page.post("/sign-in/answer", run="1", old=OLD, new=NEW, replace="no" if keep else "yes")
    page.until(lambda attempt: attempt.over)
    text = page.text(where)
    assert ("The old sign-in was kept" if keep else "You are signed in") in text
    assert said(log)[1] == {"answer": "n\n" if keep else "y\n"}
    assert config.load().region == (None if keep else "eu-west-3")


def test_the_page_says_that_the_answer_is_saved(made: Any) -> None:
    page = made("replaces slowly")
    where = page.begin()
    page.until(lambda attempt: attempt.question)
    [live] = re.findall(r'hx-get="([^"]+)"', page.text(where))
    page.post("/sign-in/answer", run="1", old=OLD, new=NEW, replace="yes")
    text = page.client.get(live).text  # something new to show
    assert "Saving your answer" in text and "No page opened?" not in text
    page.until(lambda attempt: attempt.over)
    assert "You are signed in" in page.text(where)


@pytest.mark.parametrize(
    ("mode", "message"),
    [("fails", "The sign-in did not work"), ("unknown", "The sign-in did not work")],
)
def test_it_did_not_work(made: Any, mode: str, message: str) -> None:
    page = made(mode)
    text = page.over()
    assert message in text and "Try again" in text
    assert "AccessDenied" not in text and guide.USER_NAME_CHANGED in text
    assert config.load().region is None


def test_nobody_signed_in(made: Any) -> None:
    page = made()
    page.desk._attempt = sign_in.Attempt(1, "eu-west-3", Step.OVER, problem=Problem.TIMED_OUT)
    text = page.text("/sign-in?run=1")
    assert "Nobody signed in for 10 minutes" in text and guide.USER_NAME_CHANGED in text


INSTALL = {
    "darwin": "https://awscli.amazonaws.com/AWSCLIV2.pkg",
    "win32": "https://awscli.amazonaws.com/AWSCLIV2.msi",
    "linux": "curl -fsSL https://awscli.amazonaws.com/v2/install.sh | bash",
}


@pytest.mark.parametrize("system", list(INSTALL))
def test_no_aws_cli(system: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aws_login, "places", lambda system="linux": [])
    page = Page(None, system=system)
    for text in (page.text(), page.over()):
        assert "did not find it on this computer" in text and "Check again" in text
        assert [name for name, step in INSTALL.items() if step in text] == [system]


@pytest.mark.parametrize("system", list(INSTALL))
def test_an_aws_cli_that_says_nothing(system: str) -> None:
    text = Page(None, system=system).over()
    assert "There is an AWS CLI on this computer" in text and INSTALL[system] in text


def test_a_profile_that_does_not_exist_yet(
    made: Any, log: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_PROFILE", "icedepot")
    aws_login.regions.cache_clear()
    page = made()
    assert "Region of your archive" in page.text()
    assert "You are signed in" in page.over()


def test_an_older_aws_cli_signs_in_where_it_will_be_renewed(
    tmp_path: Path, log: Path, made: Any
) -> None:
    (tmp_path / "aws-config").write_text("[default]\nregion = us-east-1\n", encoding="utf-8")
    page = Page(stand_in(tmp_path, "works", (2, 38, 0)))
    page.over()
    assert said(log)[0]["arguments"] == ["login", "--region", "us-east-1", "--color", "off"]
    assert config.load().region == "eu-west-3"


@pytest.mark.parametrize("system", list(INSTALL))
def test_an_old_aws_cli(tmp_path: Path, log: Path, system: str) -> None:
    page = Page(stand_in(tmp_path, "works", (2, 31, 39)), system=system)
    text = page.over()
    assert "is version 2.31.39. Signing in needs 2.32 or newer" in text
    assert INSTALL[system] in text
    assert not said(log)  # never started


def test_another_way_to_sign_in_is_left_alone(made: Any, log: Path, tmp_path: Path) -> None:
    keys = "[default]\naws_access_key_id = SECRET1\naws_secret_access_key = SECRET2\n"
    (tmp_path / "aws-credentials").write_text(keys, encoding="utf-8")
    text = made().over()
    assert "Nothing was changed." in text and "another way: access key" in text
    assert "SECRET" not in text
    assert not said(log)


@pytest.mark.parametrize(
    ("state", "message"),
    [
        (auth.SignIn.ROOT, "You are signed in as the root user"),
        (auth.SignIn.SETUP_MISSING, "the IceDepot setup is not done in this account yet"),
        (auth.SignIn.OFFLINE, "AWS cannot be reached to check it"),
        (auth.SignIn.NOT_SIGNED_IN, "IceDepot cannot use it"),
    ],
)
def test_signed_in_but_not_ready(made: Any, state: auth.SignIn, message: str) -> None:
    text = made(after=fakes.overview(state)().connection).over()
    assert message in text and "You are signed in</h2>" not in text
    assert (guide.USER_NAME_CHANGED in text) == (state is auth.SignIn.SETUP_MISSING)


def test_a_sign_in_that_cannot_be_used_says_why(made: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The AWS CLI signed in, but IceDepot finds nobody, such as with an odd profile name."""
    page = made(after=auth.Connection(auth.SignIn.NOT_SIGNED_IN, "eu-west-3", detail="Odd name."))
    where = page.begin()
    page.until(lambda attempt: attempt.over)
    token_file(NEW).unlink()
    text = page.text(where)
    assert "IceDepot cannot use it" in text and "Odd name." in text and "Try again" in text


@pytest.mark.parametrize("region", ["", "mars-1", "eu-west-3 --debug", "cn-north-1"])
def test_only_a_region_of_the_list(made: Any, region: str) -> None:
    page = made()
    answer = page.post(region=region)
    assert answer.status_code == 400
    assert "Choose the region of your archive in the list." in answer.text
    assert page.desk.view() is None


@pytest.mark.parametrize("path", ["/sign-in", "/sign-in/answer", "/sign-in/cancel"])
def test_forms_need_their_token(made: Any, path: str) -> None:
    page = made()
    assert page.post(path, csrf="wrong", region="eu-west-3").status_code == 403
    assert page.desk.view() is None
    assert page.post(path, region="", run="x").status_code in (303, 400)


def test_a_page_of_an_earlier_server_loads_again(made: Any) -> None:
    answer = made().client.get("/sign-in/live?run=7&mark=browser")
    assert answer.headers["hx-refresh"] == "true" and answer.text == ""


def test_the_settings_cannot_be_saved(made: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def save(_: str) -> None:
        raise OSError("full")

    monkeypatch.setattr(aws_login, "keep_region", save)
    text = made().over()
    assert "You are signed in" in text and "The region could not be saved" in text


def test_an_error_of_its_own_ends_the_wait() -> None:
    def broken() -> None:
        raise RuntimeError("odd")

    assert "The sign-in did not work" in Page(None, find_cli=broken).over()


def test_cancel_before_the_command_starts(tmp_path: Path, log: Path) -> None:
    page: Page

    def find() -> aws_login.Cli:
        page.desk.cancel(1)
        return stand_in(tmp_path, "works")

    page = Page(None, find_cli=find)
    assert "The sign-in was cancelled" in page.over()
    assert not said(log)


def test_the_server_stops_the_command_with_itself(made: Any, log: Path) -> None:
    page = made("waits")
    with page.client:
        page.begin()
        page.until(lambda attempt: attempt.page)
    found = page.desk.view()
    assert found.step is Step.OVER and found.problem is aws_login.Problem.CANCELLED
    assert not alive(int(str(said(log)[0]["pid"])))
    assert page.desk.begin("eu-west-3").over  # nothing starts any more


def test_who_is_signed_in_now() -> None:
    settings = ServerSettings(port=PORT)
    app = create_app(settings, READY)
    client = TestClient(app, base_url=f"http://127.0.0.1:{PORT}")
    client.cookies.set(TOKEN_COOKIE, settings.token)
    assert "You are signed in as" not in client.get("/sign-in").text  # nothing asked yet
    client.get("/")
    signed_in = "You are signed in as <strong>icedepot</strong>"
    wait_for(lambda: signed_in in client.get("/sign-in").text)
    # An upload found out since that the sign-in has ended: the menu and this page say the same.
    app.state.shell.overview.keep(fakes.overview()())
    assert signed_in not in client.get("/sign-in").text
