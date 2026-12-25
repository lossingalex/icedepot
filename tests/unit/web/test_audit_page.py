# SPDX-License-Identifier: Apache-2.0
"""The audit of the health page: specs/integrity-audit."""

from __future__ import annotations

import re
from typing import Any

import pytest
from fastapi.testclient import TestClient

from icedepot.core import audit, auth, catalog
from icedepot.web import archive as web_archive
from icedepot.web.app import create_app
from icedepot.web.audit import Auditor
from icedepot.web.security import csrf_token
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes
from tests.s3_checksums import BUCKET
from tests.unit.web.conftest import PORT


def at_once(work: Any) -> None:
    work()


def never(work: Any) -> None:
    """A run that never ends during the test."""


class Calls:
    def __init__(self, result: audit.AuditResult | Exception | None = None) -> None:
        self.result = result if result is not None else audit.AuditResult(BUCKET)
        self.checks: list[bool] = []

    def __call__(
        self, connection: auth.Connection, bucket: str, check_objects: bool
    ) -> audit.AuditResult:
        assert bucket == connection.bucket
        self.checks.append(check_objects)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class Page:
    def __init__(self, overview: Any, calls: Calls, start: Any = at_once) -> None:
        self.settings = ServerSettings(port=PORT)
        self.runner = web_archive.ArchiveRunner(overview, start=start)
        self.auditor = Auditor(self.runner, calls)
        app = create_app(self.settings, overview=overview, runner=self.runner, auditor=self.auditor)
        self.client = TestClient(app, base_url=f"http://127.0.0.1:{PORT}", follow_redirects=False)
        self.client.cookies.set(TOKEN_COOKIE, self.settings.token)
        self.csrf = csrf_token(self.settings.token)

    def html(self, path: str = "/health") -> str:
        response = self.client.get(path)
        assert response.status_code == 200
        return response.text

    def text(self, path: str = "/health") -> str:
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", self.html(path)))

    def run(self, **fields: str) -> Any:
        return self.client.post("/audit", data={"csrf": self.csrf, **fields})


def signed_in() -> Any:
    return fakes.overview(auth.SignIn.READY, fakes.all_ok())


def test_the_overview_links_to_the_audit_and_the_old_address_leads_there() -> None:
    page = Page(signed_in(), Calls())
    assert 'href="/health#audit"' in page.html("/")
    response = page.client.get("/audit")
    assert response.status_code == 303
    assert response.headers["location"] == "/health#audit"


def test_the_overview_says_how_the_audit_went() -> None:
    page = Page(signed_in(), Calls())
    assert "No audit since IceDepot started" in page.text("/")
    page.run()
    assert "Audit clean, just now" in page.text("/")
    problem = audit.AuditResult(
        BUCKET, findings=[audit.Finding(audit.NOT_IN_CATALOG, "data/x", "")]
    )
    page = Page(signed_in(), Calls(problem))
    page.run()
    assert "The audit found problems, just now" in page.text("/")
    page = Page(signed_in(), Calls(audit.AuditError("no")))
    page.run()
    assert "The last audit could not run" in page.text("/")


def test_live_part_reloads_the_page_when_the_audit_ends() -> None:
    held: list[Any] = []
    page = Page(signed_in(), Calls(), start=held.append)
    page.run()
    assert 'hx-get="/health/live"' in page.html()
    assert "hx-refresh" not in page.client.get("/health/live").headers
    held.pop()()
    assert page.client.get("/health/live").headers["hx-refresh"] == "true"
    page.html()
    held.pop()()  # the first sync, which waited for the audit
    assert 'hx-get="/health/live"' not in page.html()


def test_signed_out_page_offers_no_button() -> None:
    page = Page(fakes.overview(), Calls())
    text = page.text()
    assert "Sign in to AWS to audit your archive." in text
    assert "Run the audit" not in text


def test_run_shows_a_clean_result() -> None:
    calls = Calls()
    page = Page(signed_in(), calls)
    assert "Last result" not in page.text()
    response = page.run()
    assert response.status_code == 303
    assert response.headers["location"] == "/health#audit"
    assert calls.checks == [False]
    text = page.text()
    assert "No problem found: the bucket, the catalog and the manifests agree." in text
    assert "Run the audit" in text


def test_object_check_box() -> None:
    calls = Calls()
    page = Page(signed_in(), calls)
    page.run(check_objects="on")
    assert calls.checks == [True]


def test_problems_and_notes_are_grouped() -> None:
    result = audit.AuditResult(
        BUCKET,
        bucket_objects=3,
        findings=[
            audit.Finding(audit.NOT_IN_CATALOG, "data/p/<b>.txt", "in no manifest"),
            audit.Finding(audit.UNUSED_THUMB, "_thumbs/ab/x/s256.webp"),
        ],
    )
    page = Page(signed_in(), Calls(result))
    page.run()
    html = page.html()
    assert "data/p/&lt;b&gt;.txt" in html
    text = page.text()
    assert "In the bucket but not in the local catalog (1)" in text
    assert "Note: Thumbnails and previews no catalog record uses (1)" in text
    assert "1 problem found, 1 note." in text
    assert "icedepot sync" in text


def test_an_error_shows_a_fixed_text_and_its_own_goes_to_the_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    arn = "arn:aws:sts::123456789012:assumed-role/IceDepotUser/icedepot"
    page = Page(signed_in(), Calls(audit.AuditError(f"The bucket could not be listed: {arn}")))
    page.run()
    assert "The audit could not run: the bucket could not be read." in page.text()
    assert "assumed-role" not in page.html()
    assert arn in caplog.text


def test_catalog_error_and_unexpected_error_free_the_runner() -> None:
    page = Page(signed_in(), Calls(catalog.CatalogError("damaged")))
    page.run()
    assert "The audit could not run: the catalog cannot be read right now." in page.text()
    assert "damaged" not in page.html()
    page = Page(signed_in(), Calls(RuntimeError("boom")))
    page.run()
    assert "The audit could not run: unexpected error." in page.text()
    assert "boom" not in page.html()
    assert not page.runner.busy


def test_running_page_refreshes_and_hides_the_button() -> None:
    page = Page(signed_in(), Calls(), start=never)
    page.run()
    html = page.html()
    assert 'http-equiv="refresh"' in html
    assert "Auditing the archive" in html
    assert "Run the audit" not in html


def test_busy_server_does_not_start() -> None:
    calls = Calls()
    page = Page(signed_in(), calls, start=never)
    assert page.runner.run_other(lambda: None)
    response = page.run()
    assert response.headers["location"] == "/health?busy=1#audit"
    assert calls.checks == []
    busy = "Another run (an archive, a catalog sync or a delete) is under way."
    assert busy in page.text("/health?busy=1")


def test_wrong_csrf_is_refused() -> None:
    calls = Calls()
    page = Page(signed_in(), calls)
    assert page.client.post("/audit", data={"csrf": "wrong"}).status_code == 403
    assert page.client.post("/audit", data={}).status_code == 403
    assert calls.checks == []


def test_signed_out_post_starts_nothing() -> None:
    calls = Calls()
    page = Page(fakes.overview(), calls)
    response = page.run()
    assert response.headers["location"] == "/health#audit"
    assert calls.checks == []
