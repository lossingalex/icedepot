# SPDX-License-Identifier: Apache-2.0
"""Choosing how long a sign-in lets the person delete, on the Settings page and in a terminal:
specs/delete-sign-in. Moto only."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli.main import app as cli_app
from icedepot.core import auth, config, delete_limit
from icedepot.core.auth import SignIn
from icedepot.web import delete_limit as page
from icedepot.web import guide
from icedepot.web.app import create_app
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes
from tests.unit.web.conftest import PORT
from tests.unit.web.test_shell import words

REGION = "eu-west-3"
URL = "/settings/delete-sign-in"
USER = auth.Identity("123456789012", "arn:aws:iam::123456789012:user/icedepot")
PART = {"HX-Request": "true"}

Connect = Callable[[], auth.Connection]


@pytest.fixture
def iam() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("iam", region_name=REGION)
        client.create_user(UserName="icedepot")
        client.create_login_profile(UserName="icedepot", Password="made-up-1")
        yield client


def signed_in() -> auth.Connection:
    return replace(auth.connect(settings=config.Settings(region=REGION)), identity=USER)


class Refusing:
    """The sign-in session, with AWS refusing some calls."""

    def __init__(self, session: Any, *names: str) -> None:
        self._session, self._names = session, names

    def client(self, *args: Any, **more: Any) -> Any:
        real = self._session.client(*args, **more)

        def refuse(params: Any, model: Any, **_: Any) -> None:
            if model.name in self._names:
                raise ClientError({"Error": {"Code": "AccessDenied"}}, model.name)

        real.meta.events.register("provide-client-params.iam", refuse)
        return real


def refused(*names: str) -> Connect:
    def connect() -> auth.Connection:
        real = signed_in()
        return replace(real, sign_in_session=Refusing(real.sign_in_session, *names))  # type: ignore[arg-type]

    return connect


def browser(connect: Connect, mfa: bool | None = True) -> TestClient:
    settings = ServerSettings(port=PORT)
    client = TestClient(
        create_app(settings, fakes.overview(), connect=connect, mfa_on=lambda _: mfa),
        base_url=f"http://127.0.0.1:{PORT}",
    )
    client.cookies.set(TOKEN_COOKIE, settings.token)
    return client


def save(client: TestClient, choice: str, **more: Any) -> Any:
    form = {"choice": choice, "csrf": csrf_token(client.cookies[TOKEN_COOKIE])}
    return client.post(URL, data=form, **more)


def ticked(html: str) -> list[str]:
    return re.findall(r'type="radio" name="choice" value="([^"]+)" checked', html)


def kept(iam: Any) -> list[str]:
    return [t["Value"] for t in iam.list_user_tags(UserName="icedepot")["Tags"]]


# --- the page ---------------------------------------------------------------------------------


def test_the_settings_page_loads_this_part_later_and_asks_aws_nothing() -> None:
    def no_aws() -> auth.Connection:
        raise AssertionError("The Settings page asked AWS")

    html = browser(no_aws).get("/settings").text
    assert f'hx-get="{URL}" hx-trigger="load"' in html
    assert f'<a href="{URL}">See and change it</a>' in html  # without JavaScript


def test_one_day_unless_chosen(iam: Any) -> None:
    client = browser(signed_in)
    html = client.get(URL).text
    assert "Now: 1 day (24 hours)" in words(html)
    assert ticked(html) == ["1"]
    assert re.findall(r'name="choice" value="([^"]+)"', html) == list(delete_limit.CHOICES)
    # AWS's default sign-in of 12 hours is over before the day is.
    assert "Your sign-in itself ends after 12 hours" in words(html)
    assert "aws-access.md#how-long-a-sign-in-lasts" in html
    part = client.get(URL, headers=PART).text
    assert "<html" not in part and "<h1" not in part and ticked(part) == ["1"]


def test_save_a_choice(iam: Any) -> None:
    client = browser(signed_in)
    answer = save(client, "7", headers=PART)
    assert answer.status_code == 200 and "<html" not in answer.text
    assert "Saved: 7 days." in words(answer.text) and "Now: 7 days" in words(answer.text)
    assert kept(iam) == ["7"]
    text = words(save(client, "session").text)
    assert "Saved: as long as you are signed in." in text
    assert "Your sign-in lasts up to 12 hours" in text
    assert ticked(client.get(URL).text) == ["session"]


def test_an_older_sign_in_must_sign_in_again(iam: Any) -> None:
    answer = save(browser(refused("TagUser")), "30")
    assert answer.status_code == 409
    text = words(answer.text)
    assert "from the last 15 minutes. Sign in again, then save" in text
    assert "Now: 1 day (24 hours)" in text and "Saved" not in text
    assert '<a class="button secondary" href="/sign-in">Sign in again</a>' in answer.text
    assert ticked(answer.text) == ["30"]  # what they wanted
    assert kept(iam) == []


def test_an_old_setup_gets_the_steps(iam: Any) -> None:
    client = browser(refused("ListUserTags"))
    html = client.get(URL).text
    text = words(html)
    assert "MFA in the last 12 hours" in text and "Replace existing template" in text
    assert 'href="/setup/icedepot-setup.yaml" download' in html
    assert "A browser or a password manager can put another one there" in text
    assert f'href="{guide.USER_NAME_CHANGED}"' in html
    assert "<form" not in html.partition("<main")[2].partition("</main>")[0]
    assert save(client, "7").status_code == 409
    assert kept(iam) == []


@pytest.mark.parametrize(
    ("state", "text"),
    [
        (SignIn.OFFLINE, page.OFFLINE),
        (SignIn.NOT_SIGNED_IN, page.NOT_SIGNED_IN),
        (SignIn.ROOT, page.NOT_SIGNED_IN),
        (SignIn.SETUP_MISSING, page.NOT_SIGNED_IN),
    ],
)
def test_without_a_sign_in(state: SignIn, text: str) -> None:
    client = browser(lambda: auth.Connection(state, REGION, USER))
    html = client.get(URL).text
    assert text in html and not ticked(html)
    assert save(client, "7").status_code == 409


def test_aws_says_nothing_useful(iam: Any) -> None:
    def role() -> auth.Connection:
        return replace(signed_in(), identity=auth.Identity("123456789012", "arn:aws:sts::1:x/y"))

    assert page.NOT_READ in browser(role).get(URL).text


def test_without_mfa_it_says_that_nothing_can_be_deleted(iam: Any) -> None:
    assert "AWS refuses every delete" in words(browser(signed_in, mfa=False).get(URL).text)


def test_not_a_choice_and_other_sites(iam: Any) -> None:
    client = browser(signed_in)
    answer = save(client, "3650")
    assert answer.status_code == 400 and delete_limit.NOT_A_CHOICE in answer.text
    assert client.post(URL, data={"choice": "7", "csrf": "wrong"}).status_code == 403
    assert kept(iam) == []


# --- the command ------------------------------------------------------------------------------


def command(monkeypatch: pytest.MonkeyPatch, connect: Connect, *args: str) -> tuple[int, str]:
    from icedepot.cli import delete_sign_in

    def run(choice: str | None) -> int:
        return real(choice, connect)

    real = delete_sign_in.run_delete_sign_in
    # A context, not undo(): that would also take back the made-up AWS keys of tests/conftest.py.
    with monkeypatch.context() as patch:
        patch.setattr(delete_sign_in, "run_delete_sign_in", run)
        result = CliRunner().invoke(cli_app, ["delete-sign-in", *args])
    return result.exit_code, result.output


def test_the_command_shows_and_changes(iam: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    code, text = command(monkeypatch, signed_in)
    assert code == 0 and "Deleting needs a sign-in with MFA in the last 24 hours." in text
    code, text = command(monkeypatch, signed_in, "session")
    assert code == 0 and "Saved" in text and "needs a sign-in made with MFA." in text
    assert "sign-in lasts up to 12 hours" in text
    assert kept(iam) == ["session"]


def test_the_command_refused(iam: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    code, text = command(monkeypatch, signed_in, "3650")
    assert code == 1 and "Choose one of" in text
    code, text = command(monkeypatch, refused("TagUser"), "7")
    assert code == 1 and "last 15 minutes" in text
    code, text = command(monkeypatch, refused("ListUserTags"), "7")
    assert code == 1 and "icedepot setup aws" in text and "last 12 hours" in text
    assert "password manager" in text
    assert command(monkeypatch, refused("ListUserTags"))[0] == 0
    code, text = command(monkeypatch, lambda: auth.Connection(SignIn.NOT_SIGNED_IN, REGION))
    assert code == 1 and "Not signed in to AWS." in text
    root = replace(signed_in(), identity=auth.Identity("1" * 12, "arn:aws:sts::1:x/y"))
    code, text = command(monkeypatch, lambda: root)
    assert code == 1 and "did not say" in text
    assert kept(iam) == []
