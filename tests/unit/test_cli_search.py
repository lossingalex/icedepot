# SPDX-License-Identifier: Apache-2.0
"""`icedepot search`: specs/catalog-search. Temporary folders only, no AWS."""

from __future__ import annotations

import json
import re
import socket
from typing import Any

import boto3
import pytest
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import catalog
from icedepot.core.media import Media

BUCKET = "icedepot-123456789012-us-east-1"
OTHER = "icedepot-123456789012-eu-west-1"

runner = CliRunner()


def run(*args: str) -> Any:
    return runner.invoke(cli.app, ["search", *args])


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object, **__: object) -> None:
        pytest.fail("the network or AWS was used")

    monkeypatch.setattr(socket.socket, "connect", fail)
    monkeypatch.setattr(boto3, "client", fail)
    monkeypatch.setattr(boto3, "Session", fail)


def fill(bucket: str = BUCKET) -> None:
    with catalog.open_catalog() as cat:
        cat.start_batch(f"batch-{bucket}", "/src", "photos", bucket)
        for number, (rel_path, kind, size) in enumerate(
            [
                ("Samui 2019/IMG_0042.mp4", "video", 150_000_000),
                ("Samui 2019/IMG_0043.jpg", "photo", 3_000_000),
                ("Paris/IMG_0044.jpg", "photo", 2_000_000),
            ]
        ):
            found = cat.add_object(
                bucket=bucket,
                key=f"data/photos/{rel_path}",
                collection="photos",
                rel_path=rel_path,
                size=size,
                sha256=f"{number:064x}",
                mtime_ns=1,
                status=catalog.STATUS_VERIFIED,
                batch_id=f"batch-{bucket}",
            )
            cat.set_media(found.id, Media(kind=kind, captured_at=f"2019-07-1{number}T10:00:00"))


def test_search_from_the_terminal() -> None:
    fill()
    result = run("samui", "--type", "video")
    assert result.exit_code == 0, result.output
    assert f"1 file found in the bucket {BUCKET}." in result.output
    assert "2019-07-10  video     150.0 MB  photos/Samui 2019/IMG_0042.mp4" in result.output
    assert "IMG_0043" not in result.output


def test_filters_and_paging() -> None:
    fill()
    result = run("--type", "photo", "--min-size", "1MB", "--sort", "largest", "--limit", "1")
    assert result.exit_code == 0, result.output
    assert f"2 files found in the bucket {BUCKET}; showing 1 to 1." in result.output
    assert "IMG_0043.jpg" in result.output
    assert "--offset" in result.output
    result = run("--type", "photo", "--sort", "largest", "--limit", "1", "--offset", "1")
    assert "showing 2 to 2." in result.output
    assert "IMG_0044.jpg" in result.output
    assert "--offset to see more" not in result.output


def test_json_output() -> None:
    fill()
    result = run("paris", "--json")
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["bucket"] == BUCKET
    assert data["total"] == 1
    assert data["items"][0]["key"] == "data/photos/Paris/IMG_0044.jpg"


def test_nothing_archived_yet() -> None:
    result = run("beach")
    assert result.exit_code == 0, result.output
    assert "Nothing was archived from this computer yet" in result.output
    assert not catalog.catalog_path().exists()


def test_bucket_option() -> None:
    fill(OTHER)
    fill(BUCKET)
    assert "3 files found in the bucket " + OTHER in run("--bucket", OTHER).output
    assert "0 files found in the bucket " + BUCKET in run("--bucket", BUCKET, "nowhere").output


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--min-size", "big"], "is not a size"),
        (["--type", "song"], "Unknown type"),
        (["--from", "2020-13-01"], "is not a day"),
        (["--limit", "5000"], "between 1 and 1000"),
    ],
)
def test_wrong_values(args: list[str], message: str) -> None:
    fill()
    result = run(*args)
    assert result.exit_code == 1
    assert message in result.output


def test_damaged_catalog_is_reported() -> None:
    path = catalog.catalog_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not a database at all, just some text" * 100)
    result = run("beach")
    assert result.exit_code == 1
    assert "not an IceDepot catalog" in result.output


def test_search_has_its_options() -> None:
    result = runner.invoke(cli.app, ["search", "--help"], env={"NO_COLOR": "1"})
    assert result.exit_code == 0
    # CI terminals can still get colour codes, which split option names: remove them.
    text = re.sub(r"\x1b\[[0-9;]*m", "", result.output)
    for option in ("--type", "--from", "--to", "--min-size", "--max-size", "--camera"):
        assert option in text
    for option in ("--collection", "--status", "--sort", "--limit", "--offset", "--json"):
        assert option in text


def test_control_characters_in_names_are_shown_as_escapes() -> None:
    with catalog.open_catalog() as cat:
        cat.start_batch("b", "/src", "photos", BUCKET)
        cat.add_object(
            bucket=BUCKET,
            key="data/photos/samui\x1b[2Jx.jpg",
            collection="photos",
            rel_path="samui\x1b[2Jx.jpg",
            size=1,
            sha256="f" * 64,
            mtime_ns=1,
            status=catalog.STATUS_VERIFIED,
            batch_id="b",
        )
    result = run("samui")
    assert result.exit_code == 0, result.output
    assert "\x1b" not in result.output
    assert "photos/samui\\x1b[2Jx.jpg" in result.output
    folders = runner.invoke(cli.app, ["folders", "photos"])
    assert folders.exit_code == 0, folders.output
    assert "\x1b" not in folders.output
    assert "samui\\x1b[2Jx.jpg" in folders.output
