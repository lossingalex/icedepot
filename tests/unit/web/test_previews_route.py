# SPDX-License-Identifier: Apache-2.0
"""The preview route and the preview choices of the archive form.

specs/preview-viewing and specs/archive-page. moto and temporary folders only.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from icedepot.core import (
    archive,
    auth,
    catalog,
    media,
    plan,
    preview_cache,
    previews,
    scanner,
    storage,
)
from icedepot.web import previews as web_previews
from icedepot.web.app import create_app
from icedepot.web.settings import TOKEN_COOKIE, ServerSettings
from tests import fakes
from tests.media_fixtures import photo, video
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, emulate_checksums, make_bucket
from tests.unit.web.conftest import PORT


@pytest.fixture
def session() -> Iterator[boto3.Session]:
    with mock_aws():
        boto_session = boto3.Session(region_name=REGION)
        make_bucket(boto_session.client("s3"))
        emulate_checksums(boto_session)
        yield boto_session


def signed_in(session: boto3.Session) -> auth.Connection:
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot")
    return auth.Connection(auth.SignIn.READY, REGION, identity, session=session)


def archived(tmp_path: Path, session: boto3.Session) -> dict[str, str]:
    """Archive a photo and a video (moto); their SHA-256 by name."""
    folder = tmp_path / "2019"
    files = {"a.jpg": photo(folder / "a.jpg"), "clip.mp4": video(folder / "clip.mp4", (320, 240))}
    hashes = scanner.hash_files(scanner.scan(folder))
    with catalog.open_catalog() as cat:
        archive_plan = plan.build_plan(hashes, "2019", cat, bucket=BUCKET)
        result = archive.carry_out(
            archive_plan,
            session.client("s3"),
            BUCKET,
            cat,
            source=folder,
            part_size=storage.MIN_PART_SIZE,
        )
    assert result.ok
    return {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in files.items()}


class Connector:
    def __init__(self, connection: auth.Connection) -> None:
        self.connection = connection
        self.calls = 0

    def __call__(self) -> auth.Connection:
        self.calls += 1
        return self.connection


def browser(source: web_previews.PreviewSource) -> TestClient:
    settings = ServerSettings(port=PORT)
    app = create_app(settings, overview=fakes.overview(), preview_source=source)
    client = TestClient(app, base_url=f"http://127.0.0.1:{PORT}", follow_redirects=False)
    client.cookies.set(TOKEN_COOKIE, settings.token)
    return client


def test_clip_is_served_with_byte_ranges_then_from_the_cache(
    tmp_path: Path, session: boto3.Session
) -> None:
    sha = archived(tmp_path, session)["clip.mp4"]
    connect = Connector(signed_in(session))
    client = browser(web_previews.PreviewSource(connect=connect, root=tmp_path / "cache"))
    whole = client.get(f"/previews/{sha}/clip480-5s")
    assert whole.status_code == 200
    assert whole.headers["content-type"] == "video/mp4"
    assert whole.content[4:8] == b"ftyp"
    part = client.get(f"/previews/{sha}/clip480-5s", headers={"Range": "bytes=0-99"})
    assert part.status_code == 206
    assert part.content == whole.content[:100]
    assert part.headers["content-range"].startswith("bytes 0-99/")
    assert connect.calls == 1
    # A new server run: the cached copy is served without signing in.
    offline = Connector(auth.Connection(auth.SignIn.NOT_SIGNED_IN, REGION))
    again = browser(web_previews.PreviewSource(connect=offline, root=tmp_path / "cache"))
    assert again.get(f"/previews/{sha}/clip480-5s").content == whole.content
    assert offline.calls == 0


def test_a_clip_marked_as_used_is_still_the_same_clip(
    tmp_path: Path, session: boto3.Session
) -> None:
    sha = archived(tmp_path, session)["clip.mp4"]
    root = tmp_path / "cache"
    client = browser(web_previews.PreviewSource(connect=Connector(signed_in(session)), root=root))
    url = f"/previews/{sha}/clip480-5s"
    whole = client.get(url)
    (copy,) = root.rglob("*.mp4")
    os.utime(copy, (1e9, 1e9))  # looked at long ago: the next request marks it as used
    part = client.get(url, headers={"Range": "bytes=0-99", "If-Range": whole.headers["etag"]})
    assert copy.stat().st_mtime > 1e9
    assert part.status_code == 206
    assert part.headers["etag"] == whole.headers["etag"]


def test_downloads_keep_the_cache_within_its_limit(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = archived(tmp_path, session)
    root = tmp_path / "cache"
    monkeypatch.setattr(preview_cache, "limit_bytes", lambda: 1)
    source = web_previews.PreviewSource(
        connect=Connector(signed_in(session)),
        root=root,
        keeper=preview_cache.Keeper(root, start=preview_cache.at_once),
    )
    client = browser(source)
    assert client.get(f"/previews/{files['a.jpg']}/s256").status_code == 200
    (first,) = root.rglob("*.webp")
    os.utime(first, (1e9, 1e9))
    assert client.get(f"/previews/{files['clip.mp4']}/s256").status_code == 200
    assert not first.exists()  # looked at longest ago
    assert len(list(root.rglob("*.webp"))) == 1  # the one just shown stays
    again = client.get(f"/previews/{files['a.jpg']}/s256")
    assert again.status_code == 200 and first.exists()


def test_photo_preview_is_webp(tmp_path: Path, session: boto3.Session) -> None:
    sha = archived(tmp_path, session)["a.jpg"]
    source = web_previews.PreviewSource(connect=Connector(signed_in(session)), root=tmp_path / "c")
    response = browser(source).get(f"/previews/{sha}/p512")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"


@pytest.mark.parametrize(
    "path",
    [
        "/previews/" + "0" * 64 + "/s256",
        "/previews/" + "0" * 64 + "/original",
        "/previews/not-a-sha/s256",
        "/previews/" + "A" * 64 + "/s256",
    ],
)
def test_unknown_previews_are_not_found(tmp_path: Path, path: str) -> None:
    def never() -> auth.Connection:
        raise AssertionError("no sign-in for an unknown preview")

    source = web_previews.PreviewSource(connect=never, root=tmp_path / "c")
    assert browser(source).get(path).status_code == 404


def test_not_signed_in_and_not_cached(tmp_path: Path, session: boto3.Session) -> None:
    sha = archived(tmp_path, session)["a.jpg"]
    offline = Connector(auth.Connection(auth.SignIn.NOT_SIGNED_IN, REGION))
    response = browser(web_previews.PreviewSource(connect=offline, root=tmp_path / "c")).get(
        f"/previews/{sha}/s256"
    )
    assert response.status_code == 503
    assert response.text == web_previews.NOT_SIGNED_IN + "\n"


def test_file_in_another_bucket(tmp_path: Path, session: boto3.Session) -> None:
    sha = archived(tmp_path, session)["a.jpg"]
    elsewhere = auth.Connection(
        auth.SignIn.READY, "eu-west-1", signed_in(session).identity, session=session
    )
    source = web_previews.PreviewSource(connect=Connector(elsewhere), root=tmp_path / "c")
    response = browser(source).get(f"/previews/{sha}/s256")
    assert response.status_code == 409
    assert response.text == web_previews.OTHER_BUCKET + "\n"


def test_preview_route_needs_the_token(tmp_path: Path, client: TestClient) -> None:
    assert client.get("/previews/" + "0" * 64 + "/s256").status_code == 403


# --- The archive form ---------------------------------------------------------


def test_form_offers_both_previews_ticked(authed: TestClient) -> None:
    html = authed.get("/archive").text
    assert 'name="previews" value="1" checked' in html
    assert 'name="clips" value="1" checked' in html
    # Two sizes and two lengths, the smaller one chosen.
    assert 'name="preview_size" value="512" checked' in html
    assert 'name="preview_size" value="1024">' in html
    assert 'name="clip_length" value="5" checked' in html
    assert 'name="clip_length" value="10">' in html
    assert 'value="1600"' not in html  # the number alone can be part of the form's random key


def form_page(tmp_path: Path, **fields: Any) -> tuple[Any, Any]:
    from icedepot.core import archive_job
    from icedepot.web import archive as web_archive
    from icedepot.web.security import csrf_token

    jobs: list[archive_job.ArchiveJob] = []

    def new_job(folder: Path, collection: str | None) -> archive_job.ArchiveJob:
        job = archive_job.ArchiveJob(folder, collection)
        jobs.append(job)
        return job

    settings = ServerSettings(port=PORT)
    runner = web_archive.ArchiveRunner(fakes.overview(), start=lambda work: None, new_job=new_job)
    app = create_app(settings, overview=fakes.overview(), runner=runner)
    client = TestClient(app, base_url=f"http://127.0.0.1:{PORT}", follow_redirects=False)
    client.cookies.set(TOKEN_COOKIE, settings.token)
    folder = tmp_path / "2019"
    folder.mkdir()
    response = client.post(
        "/archive/plan",
        data={
            "csrf": csrf_token(settings.token),
            "folder": str(folder),
            "keep_name": "1",
            **fields,
        },
    )
    return response, jobs


def test_ticked_boxes_choose_the_previews(tmp_path: Path) -> None:
    response, jobs = form_page(tmp_path, previews="1", clips="1")
    assert response.status_code == 303
    assert jobs[0].previews == media.ALL_PREVIEWS


def test_unticked_clips_box(tmp_path: Path) -> None:
    _, jobs = form_page(tmp_path, previews="1")
    assert jobs[0].previews == media.Previews(photos=True, clips=False)


def test_larger_previews_chosen(tmp_path: Path) -> None:
    response, jobs = form_page(
        tmp_path, previews="1", clips="1", preview_size="1024", clip_length="10"
    )
    assert response.status_code == 303
    assert jobs[0].previews == media.Previews(photo_size=1024, clip_seconds=10)


@pytest.mark.parametrize(
    "fields", [{"preview_size": "1600"}, {"clip_length": "30"}, {"preview_size": "big"}]
)
def test_sizes_not_offered_are_refused(tmp_path: Path, fields: dict[str, str]) -> None:
    response, jobs = form_page(tmp_path, previews="1", clips="1", **fields)
    assert response.status_code == 400
    assert "Choose one of the preview sizes offered." in response.text
    assert jobs == []


def test_every_variant_is_a_valid_route() -> None:
    from icedepot.core import previews

    for variant in media.VARIANTS:
        assert previews.valid("a" * 64, variant)
    assert not previews.valid("a" * 64, "p2048")
    assert previews.content_type(media.CLIP_5S) == "video/mp4"
    assert previews.content_type(media.P1024) == "image/webp"


def test_s3_error_text_stays_out_of_the_page(
    tmp_path: Path,
    session: boto3.Session,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    sha = archived(tmp_path, session)["a.jpg"]

    def refused(*_: object, **__: object) -> None:
        raise previews.PreviewError("S3 refused /private/path (AccessDenied)")

    monkeypatch.setattr(previews, "download", refused)
    connect = Connector(signed_in(session))
    client = browser(web_previews.PreviewSource(connect=connect, root=tmp_path / "c"))
    response = client.get(f"/previews/{sha}/s256")
    assert response.status_code == 502
    assert response.text == web_previews.NOT_FETCHED + "\n"
    assert "/private/path" in caplog.text
    # The sign-in is made again on the next miss.
    client.get(f"/previews/{sha}/s256")
    assert connect.calls == 2


def test_catalog_error_text_stays_out_of_the_page(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    def broken() -> catalog.Catalog:
        raise catalog.CatalogError("cannot open /private/path/catalog.sqlite")

    source = web_previews.PreviewSource(open_catalog=broken, root=tmp_path / "c")
    response = browser(source).get("/previews/" + "0" * 64 + "/s256")
    assert response.status_code == 503
    assert response.text == web_previews.NO_CATALOG + "\n"
    assert "/private/path" in caplog.text
