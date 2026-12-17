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
        assert url.startswith("/") or url.startswith("https://console.aws.amazon.com"), url


def test_mfa_step_says_what_needs_it() -> None:
    [step] = [s for s in setup_guide.steps() if "MFA" in s.title]
    assert "delete from the archive" in step.detail
    assert "bucket settings" in step.detail
    assert '"aws login" again' in step.detail
    assert f"MFA in the last {setup_guide.ADMIN_MFA_MAX_AGE_HOURS} hours" in step.detail


def _index(word: str) -> int:
    [index] = [i for i, s in enumerate(setup_guide.steps()) if word in s.title]
    return index


def test_sign_in_duration_step_comes_before_leaving_root() -> None:
    duration = _index("90 days")
    assert _index("Allow the sign-in user") < duration < _index("Sign out of root")
    assert duration < _index("Sign in for IceDepot")


def test_sign_in_duration_step_names_the_console_controls() -> None:
    [step] = [s for s in setup_guide.steps() if "90 days" in s.title]
    for name in ('"Users"', '"Summary"', '"Edit"', '"Sign-in duration"', '"Save changes"'):
        assert name in step.detail
    assert "Still as root" in step.detail
    assert "90 days" in step.detail
    assert '"Custom duration"' in step.detail


def test_sign_in_duration_step_explains_the_choice() -> None:
    [step] = [s for s in setup_guide.steps() if "90 days" in s.title]
    assert "Console sign-ins are not affected" in step.detail
    assert "only for sign-ins made after the change" in step.detail
    assert "a copy on another computer may give the same access" in step.detail
    assert "shared computer choose a shorter duration" in step.detail
    assert "You can skip this step; sign-ins then last 12 hours" in step.detail


def test_template_download_is_the_packaged_file(authed: TestClient) -> None:
    response = authed.get("/setup/icedepot-setup.yaml")
    assert response.status_code == 200
    assert response.content == setup_guide.template_bytes()
    assert "attachment" in response.headers["content-disposition"]
    assert "icedepot-setup.yaml" in response.headers["content-disposition"]


def test_setup_pages_need_the_launch_token(client: TestClient) -> None:
    for path in ("/setup", "/setup/icedepot-setup.yaml"):
        assert client.get(path).status_code in {401, 403}
