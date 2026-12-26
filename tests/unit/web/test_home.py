# SPDX-License-Identifier: Apache-2.0
"""The overview, the health page and the health endpoint: specs/home-page."""

import json
import re
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from icedepot.core import (
    archive,
    archive_job,
    catalog,
    cost,
    report,
    restore,
    reviews,
    sign_in,
    totals,
)
from icedepot.core.auth import NO_RIGHTS, SignIn
from icedepot.web import guide, human
from icedepot.web import overview as web_overview
from icedepot.web.app import create_app
from icedepot.web.runner import ArchiveRunner, Review
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes
from tests.browse_fixtures import BUCKET, sample
from tests.unit.web.conftest import PORT
from tests.unit.web.test_shell import own


def browser(provider: fakes.OverviewFactory, **options: Any) -> TestClient:
    settings = ServerSettings(port=PORT)
    client = TestClient(
        create_app(settings, overview=provider, **options), base_url=f"http://127.0.0.1:{PORT}"
    )
    client.cookies.set(TOKEN_COOKIE, settings.token)
    return client


def page(provider: fakes.OverviewFactory, path: str = "/", **options: Any) -> str:
    response = browser(provider, **options).get(path)
    assert response.status_code == 200
    return response.text


def words(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", own(html)))


def test_healthz(authed: TestClient) -> None:
    response = authed.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": version("icedepot")}


def test_home_page_content(authed: TestClient) -> None:
    response = authed.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    text = response.text
    assert "<title>IceDepot</title>" in text
    assert version("icedepot") in text
    assert "pre-alpha: not ready for real data yet." in text.lower()
    assert 'href="/archive"' in text
    assert "you are not signed in to aws" in text.lower()
    assert 'href="/setup"' in text
    assert "never deletes files on your computer" in text


def test_a_page_that_refreshes_itself_says_when_nothing_answers(authed: TestClient) -> None:
    text = authed.get("/").text
    assert text.index("/static/htmx.min.js") < text.index("/static/answers.js")
    script = authed.get("/static/answers.js").text
    assert script.startswith("// SPDX-License-Identifier: Apache-2.0")
    assert "htmx:sendError" in script and "403" in script and "http:" not in script
    assert "main .page" in script and '<div class="page' in text  # where the line goes


def test_overview_has_no_inline_script_and_no_external_url(authed: TestClient) -> None:
    text = own(authed.get("/").text)
    assert re.findall(r"<script[^>]*>[^<]", text) == []
    assert re.search(r"\son\w+\s*=", text) is None  # no inline event handlers
    for url in re.findall(r'(?:src|href)\s*=\s*"([^"]*)"', text):
        assert url.startswith(("/", "#")), url
        assert not url.startswith("//"), url


def test_css_is_served_and_local_only(authed: TestClient) -> None:
    response = authed.get("/static/icedepot.css")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/css")
    assert "http" not in response.text
    assert "@import" not in response.text


def test_ready_shows_account_bucket_and_health() -> None:
    text = page(fakes.overview(SignIn.READY, fakes.all_ok()), "/health")
    assert fakes.ACCOUNT in text
    assert f"icedepot-{fakes.ACCOUNT}-{fakes.REGION}" in text
    assert "Public access is blocked" in text
    assert "Your bucket is healthy." in text


def test_problem_shows_advice_and_no_healthy_line() -> None:
    text = page(fakes.overview(SignIn.READY, fakes.one_problem()), "/health")
    assert "Turn on all four Block Public Access settings." in text
    assert "Problem" in text
    assert "Your bucket is healthy." not in text


def test_root_user_gets_a_banner() -> None:
    text = page(fakes.overview(SignIn.ROOT, arn=f"arn:aws:iam::{fakes.ACCOUNT}:root"))
    assert "root user" in text
    assert "never uses the root user" in text


def test_setup_missing_links_to_setup() -> None:
    text = page(fakes.overview(SignIn.SETUP_MISSING))
    assert "setup is not done" in text
    assert 'href="/setup"' in text
    assert guide.USER_NAME_CHANGED in text


def test_a_user_without_rights_leads_to_the_name_that_was_changed() -> None:
    text = page(fakes.overview(SignIn.NOT_SIGNED_IN, detail=NO_RIGHTS))
    assert NO_RIGHTS in text and guide.USER_NAME_CHANGED in text
    assert guide.USER_NAME_CHANGED not in page(fakes.overview(SignIn.NOT_SIGNED_IN))


def test_offline_says_aws_cannot_be_reached() -> None:
    assert "AWS cannot be reached" in page(fakes.overview(SignIn.OFFLINE))


@pytest.mark.parametrize("path", ["/", "/health", "/setup"])
@pytest.mark.parametrize("state", list(SignIn))
def test_no_secret_on_any_page(state: SignIn, path: str) -> None:
    text = page(fakes.overview(state, fakes.one_problem()), path)
    for word in ("testing", "aws_secret_access_key", "SessionToken", "SecretAccessKey"):
        assert word not in text


@pytest.mark.parametrize("path", ["/", "/health"])
def test_not_signed_in_leads_to_the_sign_in_page(path: str) -> None:
    text = page(fakes.overview(SignIn.NOT_SIGNED_IN), path)
    assert '<a class="button" href="/sign-in">Sign in to AWS</a>' in text
    assert 'href="/setup"' in text


def test_health_page_shows_a_90_day_sign_in() -> None:
    text = page(
        fakes.overview(SignIn.READY, fakes.all_ok(), duration=sign_in.Duration(7_776_000)),
        "/health",
    )
    assert "sign-in lasts up to 90 days." in text
    assert "SignInDays" not in text


def test_health_page_advises_on_a_short_sign_in() -> None:
    text = page(
        fakes.overview(SignIn.READY, fakes.all_ok(), duration=sign_in.Duration(None)), "/health"
    )
    assert "sign-in lasts up to 12 hours (AWS&#39;s default)." in text
    assert "SignInDays 90" in text
    assert "Your bucket is healthy." in text


def test_health_page_without_a_readable_duration() -> None:
    text = page(fakes.overview(SignIn.READY, fakes.all_ok()), "/health")
    assert "sign-in lasts" not in text


@pytest.mark.parametrize(
    ("mfa", "said"), [(True, "MFA On "), (False, "MFA Not on yet."), (None, "")]
)
def test_health_page_says_whether_mfa_is_on(mfa: bool | None, said: str) -> None:
    ready = fakes.overview(SignIn.READY, fakes.all_ok())
    text = words(page(ready, "/health", mfa_on=lambda connection: mfa))
    assert said in text if said else " MFA " not in text


def test_first_start_leads_to_the_setup() -> None:
    text = words(page(fakes.overview()))
    assert "Getting started 0 of 4 done" in text
    assert "Set up your archive" in text
    assert "Nothing waits for you." in text
    assert "about $1 to $2 a month per terabyte in most regions" in text
    text = words(page(fakes.overview(SignIn.READY, fakes.all_ok())))
    assert "Getting started 1 of 4 done" in text
    assert "Set up your archive" not in text


def test_the_price_of_the_first_start_holds_in_every_region() -> None:
    # "about $1 to $2" is written in the page: the rates of prices.json must agree.
    rates = [prices.deep_archive_storage_gb_month for prices in cost.load_prices().values()]
    assert round(min(rates) * 1000) == 1
    assert round(max(rates) * 1000) == 2


@pytest.fixture
def files() -> None:
    with catalog.open_catalog() as cat:
        sample(cat)


@pytest.mark.parametrize("state", [SignIn.READY, SignIn.NOT_SIGNED_IN, SignIn.OFFLINE])
def test_numbers_do_not_need_aws(files: None, state: SignIn) -> None:
    html = page(fakes.overview(state, fakes.all_ok()))
    text = words(html)
    with catalog.open_read_only() as cat:
        found = totals.archive_totals(cat, BUCKET)
    assert f"{found.files} files" in text
    assert f"{found.collections} main folder" in text
    assert "a month" not in text  # no bundled prices for eu-west-3
    assert BUCKET not in text  # its name is on the Health page
    assert html.count("<rect ") == len(found.years)
    first = found.years[0].year
    assert f'href="/library?from={first}-01-01&amp;to={first}-12-31"' in html
    assert "Recently archived" in text
    assert "data-view" in html


def test_health_lines(files: None) -> None:
    text = words(page(fakes.overview(SignIn.READY, fakes.one_problem())))
    assert "1 of 3 bucket checks pass" in text
    text = words(page(fakes.overview(SignIn.READY, fakes.all_ok())))
    assert "2 of 2 bucket checks pass" in text
    assert "No audit since IceDepot started" in text
    assert "The bucket is checked when you are signed in" in words(page(fakes.overview()))


def test_a_catalog_that_cannot_be_read_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object, **__: object) -> Any:
        raise catalog.CatalogError("/secret/place is damaged")

    monkeypatch.setattr(totals, "archive_totals", broken)
    with catalog.open_catalog() as cat:
        sample(cat)
    html = page(fakes.overview(SignIn.READY, fakes.all_ok()))
    assert "The local catalog cannot be read right now." in html
    assert "/secret/place" not in html
    assert "Nothing archived yet" not in html


def test_runs_and_an_upload_that_ended_early(tmp_path: Path) -> None:
    with catalog.open_catalog() as cat:
        cat.start_batch("b1", str(tmp_path), "Holidays", bucket=BUCKET)
        cat.finish_batch("b1", files=3, size=2_000_000, report="r")
        cat.start_batch("b2", str(tmp_path), "Holidays", bucket=BUCKET)
        cat.start_batch("b3", str(tmp_path / "gone"), "Gone", bucket=BUCKET)
        cat.start_batch("b4", str(tmp_path / "work"), "Work", bucket=BUCKET)
        (tmp_path / "work").mkdir()
        # The sync after a power cut finishes the records of the run, not the upload.
        cat.finish_batch("b4", files=1, size=5, report=f"{{{catalog.REMIND}}}")
    html = page(fakes.overview(SignIn.READY, fakes.all_ok()))
    text = words(html)
    assert "Holidays 3 files, 2.0 MB" in text
    assert "Not finished The upload of Holidays ended early." in text
    assert f"archive the same folder or files again, from {tmp_path}" in text
    # It may have been a run of a few chosen files: the whole folder is not offered.
    assert "/archive?folder=" not in html
    assert "Not finished The upload of Work ended early." in text
    assert "The upload of Gone" not in text  # not a folder of this computer


def test_a_run_under_way_is_not_called_unfinished(tmp_path: Path) -> None:
    with catalog.open_catalog() as cat:
        cat.start_batch("b2", str(tmp_path), "Holidays", bucket=BUCKET)
    ready = fakes.overview(SignIn.READY, fakes.all_ok())
    runner = ArchiveRunner(ready, start=lambda work: None)
    assert runner.run_other(lambda: None)
    assert "Not finished" not in words(page(ready, runner=runner))


def test_an_archived_folder_leads_to_its_page(tmp_path: Path) -> None:
    job = archive_job.ArchiveJob(tmp_path / "Pictures", None)
    review = Review(4, reviews.Request(tmp_path / "Pictures"), job)
    assert web_overview.clean_up(review) == []
    safe = report.SafeFile("a.jpg", "data/a.jpg", 1_500_000, BUCKET)
    found = report.Report(tmp_path, "Pictures", BUCKET, safe=[safe, safe])
    job._set(report=found, phase=archive_job.Phase.DONE)
    assert web_overview.clean_up(review) == []  # the folder is gone: nothing to clean up
    (tmp_path / "Pictures").mkdir()
    [todo] = web_overview.clean_up(review)
    assert todo.label == "Clean up"  # what was safe then may not be now: no number, no claim
    at = datetime(2026, 12, 25, 7, 9, tzinfo=UTC)
    found.checked = at
    [todo] = web_overview.clean_up(review)
    assert todo.text == f"Pictures: finished {human.when(at)}. See what is safe to delete now"
    assert todo.href == "/archive/run?id=4"


@pytest.mark.parametrize("failed", [0, 1])
def test_a_stopped_or_failed_upload_is_not_called_finished(tmp_path: Path, failed: int) -> None:
    (tmp_path / "Pictures").mkdir()
    job = archive_job.ArchiveJob(tmp_path / "Pictures", None)
    review = Review(4, reviews.Request(tmp_path / "Pictures"), job)
    safe = report.SafeFile("a.jpg", "data/a.jpg", 1_500_000, BUCKET)
    found = report.Report(tmp_path, "Pictures", BUCKET, safe=[safe])
    outcome = archive.Outcome.FAILED if failed else archive.Outcome.UPLOADED
    done = archive.ArchiveResult("b", [archive.FileResult("b.jpg", outcome, "data/b.jpg", 5)])
    if failed:
        job._set(report=found, result=done, phase=archive_job.Phase.DONE)
    else:
        done.interrupted = True
        job._set(report=found, result=done, phase=archive_job.Phase.STOPPED)
    assert web_overview.clean_up(review) == []
    [todo] = web_overview.held_up([review], "")
    assert (todo.label, todo.text, todo.href) == (
        ("Try again", "1 file of Pictures not archived", "/archive/run?id=4")
        if failed
        else ("Not finished", "The upload of Pictures was stopped. Go on", "/archive/run?id=4")
    )
    # A folder whose reading was stopped has no upload to go on with.
    job._set(report=None, result=None, phase=archive_job.Phase.STOPPED)
    assert web_overview.held_up([review], "") == []


@pytest.mark.parametrize(
    ("files", "counts", "interrupted", "text"),
    [
        (0, {"alias": 2}, False, "Nothing new"),
        (0, {"failed": 2, "changed": 1}, False, "Nothing archived, 3 files not archived"),
        (0, {}, True, "Nothing archived, stopped before the end"),
        (1, {"uploaded": 1, "not_verified": 1}, True, None),
        (2, None, False, "2 files, 5 bytes"),
    ],
)
def test_a_run_says_what_it_did_not_do(
    files: int, counts: dict[str, int] | None, interrupted: bool, text: str | None
) -> None:
    said = json.dumps({"counts": counts, "interrupted": interrupted}) if counts is not None else "x"
    batch = catalog.Batch("b", "/p", "P", "2026-12-25T10:00:00Z", "", files, 5, said)
    [run] = web_overview.batch_runs([batch])
    assert run.detail == (text or "1 file, 5 bytes, 1 file not archived, stopped before the end")


def item(key: str, state: str, ends: str | None = None) -> restore.Item:
    return restore.Item(key, "Family photos", key, 10, "0" * 64, state, expires_at=ends)


def test_restores_in_the_to_do_list() -> None:
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    ends = (now + timedelta(days=1)).isoformat()

    class Store:
        def requested(self, bucket: str) -> list[restore.Basket]:
            files = [item("a", restore.READY, ends), item("b", restore.REQUESTED)]
            when = now.isoformat()
            return [restore.Basket("one", bucket, when, when, "Bulk", 7, None, None, files)]

        def downloads(self, basket_id: str) -> dict[str, restore.Download]:
            return {}

        def open_id(self, bucket: str) -> str | None:
            return "open"

        def basket(self, basket_id: str) -> restore.Basket:
            files = [item("c", restore.WAITING)]
            return restore.Basket("open", BUCKET, "", None, None, None, None, None, files)

    found = web_overview.restores(Store(), BUCKET, now)  # type: ignore[arg-type]
    assert [(one.label, one.href) for one in found.todo] == [
        ("Ready", "/restore/one"),
        ("Restoring", "/restore/one"),
        ("In the basket", "/restore"),
    ]
    assert found.todo[0].text.startswith("1 file to download, until ")
    assert [(run.title, run.href) for run in found.runs] == [
        ("2 files from Family photos", "/restore/one")
    ]


def test_many_years_share_one_bar() -> None:
    years = tuple(totals.Year(year, year - 1999) for year in range(2000, 2020))
    bars = web_overview.year_bars(years)
    assert len(bars) == web_overview.MAX_YEARS
    assert bars[0].label == "to 2008"
    assert bars[0].files == sum(range(1, 10))
    assert bars[0].href == "/library?to=2008-12-31"
    assert bars[-1].label == "2019"
    assert max(bar.height for bar in bars) == web_overview.BAR_HEIGHT
    assert min(bar.height for bar in bars) >= 2
    assert web_overview.year_bars(()) == []
