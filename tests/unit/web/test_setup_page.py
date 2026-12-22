# SPDX-License-Identifier: Apache-2.0
"""The setup page and the template download: specs/aws-setup-stack."""

import re

from fastapi.testclient import TestClient
from markupsafe import escape

from icedepot import setup_guide


def test_setup_page_lists_the_steps(authed: TestClient) -> None:
    response = authed.get("/setup")
    assert response.status_code == 200
    text = response.text
    for step in setup_guide.steps():
        assert str(escape(step.title)) in text
        assert str(escape(step.detail)) in text
    assert "`" not in text
    assert 'href="/setup/icedepot-setup.yaml"' in text
    assert "<script" not in text.lower()
    for url in re.findall(r'(?:src|href)\s*=\s*"([^"]*)"', text):
        assert url.startswith(("/", "#")) or url.startswith("https://console.aws.amazon.com"), url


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


def test_template_download_is_the_packaged_file(authed: TestClient) -> None:
    response = authed.get("/setup/icedepot-setup.yaml")
    assert response.status_code == 200
    assert response.content == setup_guide.template_bytes()
    assert "attachment" in response.headers["content-disposition"]
    assert "icedepot-setup.yaml" in response.headers["content-disposition"]


def test_setup_pages_need_the_launch_token(client: TestClient) -> None:
    for path in ("/setup", "/setup/icedepot-setup.yaml"):
        assert client.get(path).status_code in {401, 403}
