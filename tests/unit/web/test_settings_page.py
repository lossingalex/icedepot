# SPDX-License-Identifier: Apache-2.0
"""The Settings page: specs/settings-page. Temporary folders only, and no AWS call."""

from __future__ import annotations

import os
import re
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from icedepot.core import config, preview_cache, rules, status
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE
from tests.unit.web.test_shell import browser, words


def no_aws() -> status.Overview:
    raise AssertionError("The Settings page asked AWS")


@pytest.fixture(autouse=True)
def small_gigabytes(monkeypatch: pytest.MonkeyPatch) -> None:
    """A "GB" of the limit is one million bytes here, so the tests need no real room."""
    monkeypatch.setattr(preview_cache, "GB", 10**6)


@pytest.fixture
def page() -> TestClient:
    return browser(no_aws)


def saved_previews(*sizes: int) -> list[Path]:
    """Saved copies in the app data folder, the first one looked at longest ago."""
    paths = []
    for number, size in enumerate(sizes):
        sha = f"{number:02x}" * 32
        path = preview_cache.cache_root() / sha[:2] / sha / "s256.webp"
        path.parent.mkdir(parents=True)
        path.write_bytes(bytes(size))
        os.utime(path, (1e9 + number, 1e9 + number))
        paths.append(path)
    return paths


def send(page: TestClient, limit: str, csrf: str | None = None) -> tuple[int, str]:
    token = page.cookies[TOKEN_COOKIE]
    answer = page.post(
        "/settings/previews", data={"limit": limit, "csrf": csrf or csrf_token(token)}
    )
    return answer.status_code, words(answer.text)


def test_shows_the_room_taken_the_limit_and_the_folder(page: TestClient) -> None:
    saved_previews(1_200_000)
    html = page.get("/settings").text
    text = words(html)
    assert "1.2 MB of 5 GB used" in text
    assert str(preview_cache.cache_root()) in text
    assert "Your own files and your archive are never touched." in text
    assert re.search(r'<progress max="5000000" value="1200000"', html)
    assert re.search(r'<input type="number"[^>]* min="1" max="1000"[^>]* value="5"', html)


def test_nothing_saved_yet(page: TestClient) -> None:
    assert "0 bytes of 5 GB used" in words(page.get("/settings").text)
    assert not preview_cache.cache_root().exists()  # looking makes no folder


def test_a_new_limit_is_kept_with_the_other_settings(page: TestClient) -> None:
    config.save(config.Settings(region="eu-west-3", setup_done=("email",)))
    code, text = send(page, "20")
    assert code == 200 and "Saved." in text and "of 20 GB used" in text
    assert config.load() == config.Settings("eu-west-3", None, ("email",), 20)


def test_a_smaller_limit_makes_room_at_once(page: TestClient) -> None:
    oldest, middle, newest = saved_previews(2 * 10**6, 10**6, 10**6)
    _, text = send(page, "2")
    assert "1.0 MB of 2 GB used" in text and "still removing" not in text
    assert not oldest.exists() and not middle.exists() and newest.exists()


def test_removing_many_copies_does_not_hold_the_page(
    page: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        preview_cache.Keeper, "make_room_soon", lambda self, limit, seconds: seconds > 60
    )
    code, text = send(page, "2")
    assert code == 200
    assert "Saved. IceDepot is still removing older pictures. Look again in a moment." in text
    assert config.load().preview_limit == 2


@pytest.mark.parametrize("limit", ["", "0", "1001", "five", "1.5", '"><b>'])
def test_a_limit_that_is_not_possible(page: TestClient, limit: str) -> None:
    (copy,) = saved_previews(6 * 10**6)
    code, text = send(page, limit)
    assert code == 400
    assert "The limit must be a whole number of GB, from 1 to 1,000." in text
    assert "<b>" not in text
    assert config.load().preview_limit == 5
    assert copy.exists()


def test_settings_that_cannot_be_read(page: TestClient) -> None:
    config.data_dir().mkdir(parents=True)
    file = config.data_dir() / config.CONFIG_FILE
    file.write_text("region = [broken", encoding="utf-8")
    answer = page.get("/settings")
    assert answer.status_code == 500
    assert "cannot be read or written" in words(answer.text)
    # Only the switch for a phone is left: it is kept in memory, not in the settings.
    assert re.findall(r' action="([^"]*)"', answer.text) == ["/settings/phone"]
    assert send(page, "20")[0] == 500
    assert file.read_text(encoding="utf-8") == "region = [broken"


def test_settings_that_cannot_be_written(page: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(settings: config.Settings) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(config, "save", full)
    (copy,) = saved_previews(4 * 10**6)
    code, text = send(page, "2")
    assert code == 500 and "nothing was changed" in text and "disk full" not in text
    assert copy.exists()


def test_the_form_needs_its_token(page: TestClient) -> None:
    code, _ = send(page, "2", csrf="wrong")
    assert code == 403
    assert config.load().preview_limit == 5


def test_a_phone_reaches_the_page_from_the_top_bar(page: TestClient) -> None:
    html = page.get("/settings").text
    assert re.search(r'<a class="top-settings" href="/settings" aria-current="page">', html)


def send_rules(page: TestClient, csrf: str | None = None, **fields: object) -> tuple[int, str]:
    data = {"csrf": csrf or csrf_token(page.cookies[TOKEN_COOKIE]), **fields}
    answer = page.post("/settings/leave-out", data=data)
    return answer.status_code, answer.text


def test_no_rules_yet(page: TestClient) -> None:
    html = page.get("/settings").text
    assert re.search(r"<textarea[^>]*>\s*</textarea>", html)
    assert 'name="type"' in html and '" checked>' not in html
    assert "<code>.DS_Store</code>" in html
    assert "They are not in the archive, so they are never called safe to delete" in words(html)


def test_rules_are_kept_with_the_other_settings(page: TestClient) -> None:
    before = config.Settings("eu-west-3", None, ("email",), 20)
    config.save(before)
    names = "*.bak\r\n\r\n<b>*\r\n"
    code, html = send_rules(
        page, names=names, type=["video", "pdf"], smaller_than="10 kb", larger_than=""
    )
    assert code == 200 and "Saved." in words(html)
    chosen = rules.checked(["*.bak", "<b>*"], ["video", "pdf"], "10KB")
    assert config.load() == replace(before, leave_out=chosen)
    assert "*.bak\n&lt;b&gt;*</textarea>" in html
    assert re.findall(r'name="type" value="(\w+)" checked', html) == ["video", "pdf"]
    assert 'name="smaller_than" size="10" value="10 KB"' in html
    # The limit on the previews leaves them alone, and an empty form takes them away.
    assert send(page, "30")[0] == 200
    assert config.load().leave_out == chosen
    assert send_rules(page)[0] == 200
    assert config.load() == replace(before, preview_limit_gb=30)


@pytest.mark.parametrize(
    "wrong", [{"larger_than": "big"}, {"names": "a/b"}, {"names": "*"}, {"type": ["film"]}]
)
def test_rules_that_make_no_sense(page: TestClient, wrong: dict[str, object]) -> None:
    before = config.Settings(leave_out=rules.checked(["*.old"]))
    config.save(before)
    fields = {"names": "*.bak", "type": ["video"], "larger_than": "4 GB", **wrong}
    code, html = send_rules(page, **fields)
    assert code == 400 and 'role="alert"' in html and "Saved." not in words(html)
    assert f"{fields['names']}</textarea>" in html  # still as it was written
    assert f'value="{fields["larger_than"]}"' in html
    assert config.load() == before


def test_rules_that_cannot_be_written(page: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(settings: config.Settings) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(config, "save", full)
    code, html = send_rules(page, names="*.bak")
    assert code == 500 and "nothing was changed" in html and "disk full" not in html
    assert "*.bak</textarea>" in html


def test_the_rules_need_their_token(page: TestClient) -> None:
    assert send_rules(page, csrf="wrong", names="*.bak")[0] == 403
    assert not config.load().leave_out
