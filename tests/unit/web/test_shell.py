# SPDX-License-Identifier: Apache-2.0
"""The frame around every page: specs/web-design. No AWS call is made."""

from __future__ import annotations

import re
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from icedepot.core import archive_job, auth, catalog, restore, reviews, status
from icedepot.web import archive, shell
from icedepot.web.app import create_app
from icedepot.web.runner import Review
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes
from tests.browse_fixtures import BUCKET, sample
from tests.unit.web.conftest import PORT

STATIC = Path(shell.__file__).parent / "static"
PAGES = (
    "/",
    "/library",
    "/library?q=zanzibar",
    "/library?min_size=lots",
    "/browse",
    "/browse?collection=photos-2019",
    "/archive",
    "/archive/browse",
    "/restore",
    "/health",
    "/setup",
    "/about",
    "/settings",
    "/share?id=1",
    "/delete?id=1",
    "/share?id=999",
)


def browser(
    overview: shell.OverviewProvider, runner: archive.ArchiveRunner | None = None
) -> TestClient:
    settings = ServerSettings(port=PORT)
    client = TestClient(
        create_app(settings, overview=overview, runner=runner),
        base_url=f"http://127.0.0.1:{PORT}",
    )
    client.cookies.set(TOKEN_COOKIE, settings.token)
    return client


def own(html: str) -> str:
    """A page without what the help adds to every page, and the explanations of words."""
    for part in (
        r'<aside class="help".*?</aside>',
        r'<button type="button" class="ask".*?</button><span class="tip".*?</span>',
        r'<a class="minor" href="[^"]*/docs/guide/README.md".*?</a>',
    ):
        html = re.sub(part, "", html, flags=re.DOTALL)
    return html


def words(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", own(html)))


@pytest.fixture
def files() -> None:
    with catalog.open_catalog() as cat:
        sample(cat)


@pytest.mark.parametrize("path", PAGES)
def test_every_page_has_the_frame_and_one_title(authed: TestClient, files: None, path: str) -> None:
    text = authed.get(path).text
    for label in ("Overview", "Library", "Folders", "Archive", "Restore", "Health", "Settings"):
        assert re.search(rf"</svg> {label}\b", text), label
    assert text.count("<h1") == 1
    assert '<a class="skip" href="#content">' in text
    assert re.search(r"\sstyle\s*=|<style|\son\w+\s*=", text) is None
    assert len(re.findall(r'<nav class="main-nav".*?</nav>', text, re.DOTALL)) == 1


@pytest.mark.parametrize(
    ("path", "place"),
    [
        ("/", "overview"),
        ("/library", "library"),
        ("/share", "library"),
        ("/delete/path", "library"),
        ("/browse", "folders"),
        ("/move", "folders"),
        ("/archive/browse", "archive"),
        ("/restore/20261201T100000Z-abcdef", "restore"),
        ("/setup", "health"),
        ("/health", "health"),
        ("/settings", "settings"),
        ("/healthz", ""),
        ("/archived", ""),
    ],
)
def test_place_of(path: str, place: str) -> None:
    assert shell.place_of(path) == place


def test_the_place_is_marked(authed: TestClient) -> None:
    marked = re.findall(r'<a href="([^"]+)" aria-current="(\w+)"', authed.get("/browse").text)
    assert marked == [("/browse", "page")]
    marked = re.findall(r'<a href="([^"]+)" aria-current="(\w+)"', authed.get("/setup").text)
    assert marked == [("/health", "true")]


def test_health_line_repeats_the_last_check() -> None:
    calls: list[int] = []
    problem = fakes.overview(auth.SignIn.READY, fakes.one_problem())

    def overview() -> status.Overview:
        calls.append(1)
        return problem()

    client = browser(overview)
    assert "Not checked yet" in words(client.get("/browse").text)
    assert calls == []
    client.get("/")
    checked = len(calls)
    text = words(client.get("/browse").text)
    assert "1 problem in the bucket" in text
    assert "Signed in as icedepot" in text
    assert len(calls) == checked


def test_health_lines() -> None:
    def line(state: auth.SignIn, results: list[object] | None = None) -> shell.HealthLine:
        return shell.health_line(fakes.overview(state, results)())  # type: ignore[arg-type]

    assert line(auth.SignIn.READY, list(fakes.all_ok())).title == "Archive healthy"
    warning = line(auth.SignIn.READY, list(fakes.one_problem()[::2]))
    assert (warning.kind, warning.title) == ("warning", "Archive needs a look")
    assert line(auth.SignIn.NOT_SIGNED_IN).title == "Not signed in"
    assert line(auth.SignIn.ROOT).kind == "problem"
    assert line(auth.SignIn.OFFLINE).title == "AWS not reached"
    assert line(auth.SignIn.SETUP_MISSING).title == "Setup not done"


class Job:
    """A run frozen at one moment."""

    def __init__(self, state: archive_job.State) -> None:
        self.state = state

    def view(self) -> archive_job.State:
        return self.state


def state(phase: archive_job.Phase, **values: object) -> archive_job.State:
    return archive_job.State(folder=Path("/x/2019"), into="2019", phase=phase, **values)  # type: ignore[arg-type]


def review(found: archive_job.State) -> Review:
    return Review(3, reviews.Request(found.folder), Job(found))  # type: ignore[arg-type]


def test_run_pill() -> None:
    phase = archive_job.Phase

    def pill(phase: archive_job.Phase, **values: object) -> shell.RunPill | None:
        return shell.run_pill(review(state(phase, **values)))

    assert shell.run_pill(None) is None
    assert pill(phase.PLANNED) is None
    assert pill(phase.SCANNING) == shell.RunPill("Reading the folder", "2019", id=3)
    assert pill(
        phase.HASHING, hashed=2, to_hash=9, hashed_bytes=5, to_hash_bytes=10
    ) == shell.RunPill("Reading files", "2 of 9 files", 50, 3)
    assert pill(phase.UPLOADING, done=3, to_do=8) == shell.RunPill(
        "Uploading", "3 of 8 files", 37, 3
    )
    paused = pill(phase.UPLOADING, done=3, to_do=8, paused=True)
    assert paused is not None and paused.title == "Upload paused"
    assert pill(phase.FINISHING) == shell.RunPill("Finishing", "2019", id=3)
    assert pill(phase.HASHING, checking_again=True) == shell.RunPill(
        "Checking for changes", "2019", id=3
    )


def test_the_run_is_on_every_page() -> None:
    runner = archive.ArchiveRunner(fakes.overview())
    runner._reviews[3] = review(state(archive_job.Phase.UPLOADING, done=3, to_do=8))
    text = browser(fakes.overview(), runner).get("/browse").text
    assert '<a id="run-pill" class="run-pill" href="/archive/run?id=3">' in text
    assert "Uploading 3 of 8 files" in words(text)
    assert '<progress max="100" value="37"' in text


def fill_basket(count: int) -> list[str]:
    with catalog.open_read_only() as cat:
        objects = [found for found in cat.all_objects() if found.bucket == BUCKET][:count]
        with restore.open_store() as store:
            store.add(cat, BUCKET, [found.id for found in objects])
    return [found.key for found in objects]


def test_restore_count_basket_then_ready(authed: TestClient, files: None) -> None:
    assert "in the basket" not in authed.get("/browse").text
    assert not restore.store_path().exists()  # looking makes no file
    keys = fill_basket(3)
    assert "3 in the basket" in words(authed.get("/browse").text)

    now = datetime.now(UTC)
    with sqlite3.connect(restore.store_path()) as raw:
        raw.execute("UPDATE baskets SET requested_at = ?", (now.isoformat(),))
        raw.execute(
            "UPDATE items SET state = ?, expires_at = ?",
            (restore.READY, (now + timedelta(days=2)).isoformat()),
        )
    assert "3 ready to download" in words(authed.get("/browse").text)
    with sqlite3.connect(restore.store_path()) as raw:
        raw.execute(
            "INSERT INTO downloads (basket_id, key, path, state, started_at) "
            "SELECT id, ?, 'x', ?, ? FROM baskets",
            (keys[0], restore.VERIFIED, now.isoformat()),
        )
    assert "2 ready to download" in words(authed.get("/browse").text)
    with sqlite3.connect(restore.store_path()) as raw:
        raw.execute("UPDATE items SET expires_at = ?", ((now - timedelta(1)).isoformat(),))
    assert "ready to download" not in authed.get("/browse").text


def test_a_broken_restore_file_does_not_stop_a_page(authed: TestClient, files: None) -> None:
    restore.store_path().write_bytes(b"not a database, for sure")
    assert authed.get("/browse").status_code == 200


def test_every_icon_used_is_in_the_sprite() -> None:
    sprite = (STATIC / "icons.svg").read_text(encoding="utf-8")
    known = set(re.findall(r'<symbol id="([^"]+)"', sprite))
    assert {place.icon for place in shell.PLACES} <= known
    used = set()
    for template in (STATIC.parent / "templates").glob("*.html"):
        used |= set(re.findall(r'\bicon\("([^"]+)"', template.read_text(encoding="utf-8")))
    assert used and used <= known


def test_vendored_files_have_their_licenses() -> None:
    for name in ("LICENSE-lucide.txt", "fonts/OFL-instrument-sans.txt"):
        assert (STATIC / name).stat().st_size > 1000
    assert (STATIC / "fonts/OFL-jetbrains-mono.txt").exists()
    css = (STATIC / "icedepot.css").read_text(encoding="utf-8")
    for url in re.findall(r'url\("([^"]+)"\)', css):
        assert (STATIC / url).is_file(), url


def _luminance(color: str) -> float:
    parts = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


@pytest.mark.parametrize("dark", [False, True])
def test_text_contrast(dark: bool) -> None:
    css = (STATIC / "icedepot.css").read_text(encoding="utf-8")
    blocks = re.findall(r":root \{(.*?)\n\s*\}", css, re.DOTALL)
    tokens: dict[str, str] = {}
    for block in blocks[: 2 if dark else 1]:
        tokens.update(re.findall(r"--([\w-]+): (#[0-9a-f]{6});", block))
    pairs = [("ink", "ground"), ("ink", "surface"), ("ink", "well")]
    pairs += [("muted", "ground"), ("muted", "well"), ("glacier", "ground")]
    pairs += [("on-glacier", "glacier"), ("on-red", "red"), ("ice-ink", "ice-well")]
    pairs += [(f"{name}-ink", f"{name}-well") for name in ("coral", "amber", "green", "red")]
    pairs += [("abyss-ink", "abyss"), ("abyss-muted", "abyss-well")]
    for text, ground in pairs:
        one, two = _luminance(tokens[text]), _luminance(tokens[ground])
        ratio = (max(one, two) + 0.05) / (min(one, two) + 0.05)
        assert ratio >= 4.5, f"{text} on {ground}: {ratio:.2f}"


def test_the_viewer_has_the_colors_of_the_dark_theme() -> None:
    """The viewer is dark in both themes, so the style sheet holds these values twice."""
    css = (Path(shell.__file__).parent / "static" / "icedepot.css").read_text(encoding="utf-8")
    dark = css.split("@media (prefers-color-scheme: dark) {", 1)[1].split("}", 1)[0]
    viewer = css.split("\n.viewer {", 1)[1].split("}", 1)[0]
    assert len(re.findall(r"--[\w-]+: [^;]+;", dark)) > 20
    assert re.findall(r"--[\w-]+: [^;]+;", dark) == re.findall(r"--[\w-]+: [^;]+;", viewer)
