# SPDX-License-Identifier: Apache-2.0
"""The setup page and the template download: specs/aws-setup-stack."""

import html
import re

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from icedepot import setup_guide
from icedepot.core import config
from icedepot.core.auth import SignIn
from icedepot.web import guide
from icedepot.web.app import create_app
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes
from tests.unit.web.conftest import PORT
from tests.unit.web.test_shell import own


def test_setup_page_lists_the_steps(authed: TestClient) -> None:
    response = authed.get("/setup")
    assert response.status_code == 200
    text = own(response.text)
    for step in setup_guide.steps():
        assert str(escape(step.title)) in text
        assert str(escape(step.detail)) in text
    assert "`" not in text
    assert 'href="/setup/icedepot-setup.yaml"' in text
    assert re.findall(r"<script[^>]*>[^<]", text) == []
    for url in re.findall(r'(?:src|href)\s*=\s*"([^"]*)"', text):
        assert url.startswith(("/", "#")) or url in (
            setup_guide.AWS_PLANS,
            setup_guide.AWS_SIGN_UP,
        ), url


@pytest.mark.parametrize("state", list(SignIn))
def test_the_free_plan_warning_comes_before_the_steps(state: SignIn) -> None:
    client, _ = browser(state)
    text = html.unescape(client.get("/setup").text)
    assert text.index(setup_guide.FREE_PLAN_TITLE) < text.index('<ol class="phases">')
    assert setup_guide.FREE_PLAN in text
    assert setup_guide.NEW_ACCOUNT in text
    for link in (setup_guide.AWS_PLANS, setup_guide.AWS_SIGN_UP):
        assert f'href="{link}"' in text


def test_free_plan_warning_says_when_who_and_what_to_do() -> None:
    for words in (
        "after 6 months, or sooner when its credits are used up",
        "deletes everything in it 90 days later",
        "with your account email (the root user, not your IceDepot user)",
        "first page shows the days left",
        "upgrade to the paid plan before you archive anything",
        "created before 15 July 2025",
        "cannot see which plan",
    ):
        assert words in setup_guide.FREE_PLAN
    assert '"Sign up for AWS (advanced)", and choose the paid plan' in setup_guide.NEW_ACCOUNT
    assert "does not work in an account made with AWS's newer" in setup_guide.NEW_ACCOUNT


def test_mfa_step_says_what_needs_it() -> None:
    [step] = [s for s in setup_guide.steps() if "MFA" in s.title]
    assert "delete from the archive" in step.detail
    assert "bucket settings" in step.detail
    assert '"aws login" again' in step.detail
    assert f"MFA in the last {setup_guide.ADMIN_MFA_MAX_AGE_HOURS} hours" in step.detail


def test_root_assigns_the_first_mfa_device() -> None:
    # The IceDepot user can only change MFA devices with a recent MFA sign-in, so root adds the
    # first one, in the same root sign-in that creates the stack.
    titles = [s.title for s in setup_guide.steps()]
    mfa = _index("MFA")
    assert _index("Create the stack") < mfa < _index("Sign out of root")
    [step] = [s for s in setup_guide.steps() if s.title == titles[mfa]]
    for words in ("root user", "IAM", '"Users"', '"Security credentials"', '"Assign MFA device"'):
        assert words in step.detail
    assert f"within {setup_guide.MFA_CHANGE_MAX_AGE_MINUTES} minutes of a sign-in with MFA" in (
        step.detail
    )
    assert "sign in as root and assign it the same way" in step.detail


def test_first_sign_in_asks_for_the_mfa_code() -> None:
    [step] = [s for s in setup_guide.steps() if "Sign out of root" in s.title]
    assert "code from your authenticator app" in step.detail
    assert "new password" in step.detail


def _index(word: str) -> int:
    [index] = [i for i, s in enumerate(setup_guide.steps()) if word in s.title]
    return index


def _form_step() -> setup_guide.Step:
    [step] = [s for s in setup_guide.steps() if s.title == "Fill in the form"]
    return step


def test_form_step_names_the_sign_in_days_field() -> None:
    step = _form_step()
    assert "SignInDays at 90" in step.detail
    assert "up to 90 days" in step.detail
    assert "0 keeps AWS's default of 12 hours" in step.detail


def test_no_root_console_step_for_the_sign_in_duration() -> None:
    # The stack sets it now: no step opens IAM Users as root to change it.
    for step in setup_guide.steps():
        assert "Sign-in duration" not in step.detail, step.title
        assert "Still as root" not in step.detail, step.title


def test_form_step_explains_the_choice() -> None:
    detail = _form_step().detail
    assert "Console sign-ins are not affected" in detail
    assert "only for sign-ins made after it is set" in detail
    assert "a copy on another computer may give the same access" in detail
    assert "shared computer choose fewer days" in detail


def test_form_step_warns_about_boxes_filled_in_by_the_browser() -> None:
    detail = _form_step().detail
    warning = detail.index("look at the user name and the password again")
    assert "a browser or a password manager can fill them in by itself" in detail
    assert warning < detail.index('Choose "Next"')


def test_the_box_for_iam_resources_is_on_the_page_before_the_last() -> None:
    [step] = [s for s in setup_guide.steps() if "submit" in s.title]
    words = ('"Configure stack options"', '"I acknowledge', '"Next"', "last page", '"Submit"')
    places = [step.detail.index(word) for word in words]
    assert places == sorted(places)
    assert _form_step().detail.endswith('Choose "Next".')


def test_the_user_name_is_checked_before_an_update_is_submitted() -> None:
    steps = setup_guide.update_steps()
    assert "still be the name you sign in to IceDepot with" in setup_guide.KEEP_USER_NAME
    assert "browser or a password manager" in setup_guide.KEEP_USER_NAME
    submit = next(i for i, step in enumerate(steps) if "submit" in step)
    assert steps.index(setup_guide.KEEP_USER_NAME) == submit - 1
    assert "AWS makes a new user and yours stops working" in setup_guide.KEEP_USER_NAME
    # Nothing can fill in AWS's last page: it names the answers that stay the same.
    assert 'UserName must say "Use existing value"' in steps[submit]
    # The words of AWS's form are the ones of the template.
    assert f'UserName: {{ default: "{setup_guide.USER_NAME_LABEL}" }}'.encode() in (
        setup_guide.template_bytes()
    )


def test_a_setup_that_is_there_is_updated_not_created_again() -> None:
    client, _ = browser(SignIn.READY)
    text = html.unescape(client.get("/setup").text)
    assert "Do not create it again" in text and setup_guide.KEEP_USER_NAME in text
    assert f'href="{guide.UPDATE_SETUP}"' in text
    client, csrf = browser(SignIn.NOT_SIGNED_IN)
    assert "Do not create it again" not in client.get("/setup").text
    client.post("/setup/mark", data={"csrf": csrf, "phase": "stack", "done": "1"})
    assert "Do not create it again" in client.get("/setup").text


def test_a_setup_that_is_not_found_may_have_another_user_name() -> None:
    client, _ = browser(SignIn.SETUP_MISSING)
    text = html.unescape(client.get("/setup").text)
    assert "do not create the stack again" in text and "Do not create it again" not in text
    assert f'href="{guide.USER_NAME_CHANGED}"' in text


def test_template_download_is_the_packaged_file(authed: TestClient) -> None:
    response = authed.get("/setup/icedepot-setup.yaml")
    assert response.status_code == 200
    assert response.content == setup_guide.template_bytes()
    assert "attachment" in response.headers["content-disposition"]
    assert "icedepot-setup.yaml" in response.headers["content-disposition"]


def test_setup_pages_need_the_launch_token(client: TestClient) -> None:
    for path in ("/setup", "/setup/icedepot-setup.yaml"):
        assert client.get(path).status_code in {401, 403}


def browser(state: SignIn, mfa: bool | None = None) -> tuple[TestClient, str]:
    settings = ServerSettings(port=PORT)
    app = create_app(settings, overview=fakes.overview(state), mfa_on=lambda connection: mfa)
    client = TestClient(app, base_url=f"http://127.0.0.1:{PORT}", follow_redirects=False)
    client.cookies.set(TOKEN_COOKIE, settings.token)
    return client, csrf_token(settings.token)


def states(html: str) -> list[tuple[str, str]]:
    """The look and the word of each phase."""
    found = re.findall(
        r'<li class="(\w+)">\s*<details( open)?>.*?<span class="hint">([^<]+)<', html, re.S
    )
    assert [bool(opened) for _, opened, _ in found] == [look == "on" for look, _, _ in found]
    return [(look, word) for look, _, word in found]


def test_phases_hold_every_step_once_in_order() -> None:
    phases = setup_guide.phases(SignIn.NOT_SIGNED_IN)
    assert [step for phase in phases for step in phase.steps] == setup_guide.steps()
    assert [phase.first for phase in phases] == [1, 7, 8, 9]


def test_phases_of_a_new_person() -> None:
    client, _ = browser(SignIn.NOT_SIGNED_IN)
    assert states(client.get("/setup").text) == [
        ("on", "To do"),
        ("later", "To do"),
        ("later", "To do"),
        ("later", "Not signed in yet"),
    ]


def test_what_icedepot_finds_is_done() -> None:
    client, _ = browser(SignIn.READY, mfa=True)
    html = client.get("/setup").text
    assert states(html) == [
        ("done", "Found"),
        ("on", "To do"),
        ("done", "Found"),
        ("done", "Found"),
    ]
    assert "Your archive is set up" not in html


def test_the_person_marks_what_icedepot_cannot_see() -> None:
    client, csrf = browser(SignIn.READY, mfa=True)
    response = client.post("/setup/mark", data={"csrf": csrf, "phase": "email", "done": "1"})
    assert response.status_code == 303
    assert response.headers["location"] == "/setup"
    html = client.get("/setup").text
    assert states(html)[1] == ("done", "Marked as done")
    assert "Your archive is set up" in html
    # The account is there: only what can still happen to it is said.
    assert "Do not archive in an account" in html and "No AWS account yet?" not in html
    client.post("/setup/mark", data={"csrf": csrf, "phase": "email", "done": "0"})
    assert states(client.get("/setup").text)[1] == ("on", "To do")


def test_what_icedepot_does_not_find_wins_over_the_mark() -> None:
    client, csrf = browser(SignIn.SETUP_MISSING, mfa=False)
    for phase in ("stack", "mfa"):
        client.post("/setup/mark", data={"csrf": csrf, "phase": phase, "done": "1"})
    html = client.get("/setup").text
    assert states(html) == [
        ("on", "Not found yet"),
        ("later", "To do"),
        ("later", "Not found yet"),
        ("done", "Found"),
    ]


def test_a_mark_keeps_the_other_settings() -> None:
    config.save(config.Settings(region="eu-west-3", account_id="123456789012"))
    client, csrf = browser(SignIn.NOT_SIGNED_IN)
    client.post("/setup/mark", data={"csrf": csrf, "phase": "stack", "done": "1"})
    assert config.load() == config.Settings("eu-west-3", "123456789012", ("stack",))


def test_marks_are_refused_without_the_token_or_for_other_steps() -> None:
    client, csrf = browser(SignIn.NOT_SIGNED_IN)
    assert client.post("/setup/mark", data={"csrf": "no", "phase": "email"}).status_code == 403
    for phase in ("sign-in", "", "other"):
        data = {"csrf": csrf, "phase": phase, "done": "1"}
        assert client.post("/setup/mark", data=data).status_code == 400
    assert config.load().setup_done == ()


def test_settings_that_cannot_be_read_do_not_break_the_page() -> None:
    folder = config.data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / config.CONFIG_FILE).write_text("region = [broken", encoding="utf-8")
    client, csrf = browser(SignIn.NOT_SIGNED_IN)
    response = client.post("/setup/mark", data={"csrf": csrf, "phase": "email", "done": "1"})
    assert response.headers["location"] == "/setup?not_saved=1"
    assert "That could not be saved" in client.get("/setup?not_saved=1").text


@pytest.mark.parametrize("state", [SignIn.ROOT, SignIn.OFFLINE])
def test_root_and_offline_are_said(state: SignIn) -> None:
    client, _ = browser(state)
    text = client.get("/setup").text
    assert ("root user. Use it only" in text) == (state is SignIn.ROOT)
    assert ("AWS cannot be reached" in text) == (state is SignIn.OFFLINE)
