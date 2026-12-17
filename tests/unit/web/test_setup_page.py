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


def test_template_download_is_the_packaged_file(authed: TestClient) -> None:
    response = authed.get("/setup/icedepot-setup.yaml")
    assert response.status_code == 200
    assert response.content == setup_guide.template_bytes()
    assert "attachment" in response.headers["content-disposition"]
    assert "icedepot-setup.yaml" in response.headers["content-disposition"]


def test_setup_pages_need_the_launch_token(client: TestClient) -> None:
    for path in ("/setup", "/setup/icedepot-setup.yaml"):
        assert client.get(path).status_code in {401, 403}
