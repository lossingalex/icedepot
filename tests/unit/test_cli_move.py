# SPDX-License-Identifier: Apache-2.0
"""`icedepot move` (specs/move-files). moto and temporary folders only."""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import auth, catalog, config, moves, places, rebuild, status, sync
from icedepot.core.catalog import CatalogError
from tests import browse_fixtures as bf
from tests import fakes

runner = CliRunner()
REGION = "eu-west-3"
BUCKET = f"icedepot-123456789012-{REGION}"
FILES = ("Samui/IMG_1.jpg", "Samui/beach/IMG_2.jpg", "notes.txt")


@pytest.fixture
def s3(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    with mock_aws():
        connection = auth.connect(settings=config.Settings(region=REGION))
        overview = status.Overview(connection, fakes.all_ok())
        monkeypatch.setattr(status, "overview", lambda: overview)
        client = boto3.client("s3", region_name=REGION)
        client.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        with catalog.open_catalog() as cat:
            for path in FILES:
                bf.add(cat, path, collection="trips", bucket=BUCKET)
        yield client


def move(*args: str, answer: str = "") -> Any:
    return runner.invoke(cli.app, ["move", *args], input=f"{answer}\n")


def shown() -> list[str]:
    with catalog.open_read_only() as cat:
        rows = cat.query("SELECT place_collection, place_path FROM objects ORDER BY key")
        return [places.join(*row) for row in rows]


def records(s3: Any) -> list[str]:
    answer = s3.list_objects_v2(Bucket=BUCKET, Prefix=moves.PREFIX)
    return [found["Key"] for found in answer.get("Contents", [])]


def test_move_a_folder_after_a_yes(s3: Any) -> None:
    result = move("trips/Samui", "--to", "Family/2019", answer="y")
    assert result.exit_code == 0, result.output
    assert "2 files, " in result.output and "will show in another folder:" in result.output
    assert "  trips/Samui/IMG_1.jpg -> Family/2019/Samui/IMG_1.jpg" in result.output
    assert "The files in Deep Archive and on this computer are not touched." in result.output
    assert "Moved 2 files." in result.output
    assert shown() == [
        "Family/2019/Samui/IMG_1.jpg",
        "Family/2019/Samui/beach/IMG_2.jpg",
        "trips/notes.txt",
    ]
    assert len(records(s3)) == 1
    # The catalog that holds the new places is in the bucket too.
    assert s3.list_objects_v2(Bucket=BUCKET, Prefix="_catalog/")["KeyCount"] == 1


def test_any_other_answer_moves_nothing(s3: Any) -> None:
    result = move("trips/Samui", "--to", "Family", answer="n")
    assert result.exit_code == 1
    assert "Nothing was moved." in result.output
    assert shown() == [f"trips/{path}" for path in FILES] and records(s3) == []


def test_move_a_file_and_back(s3: Any) -> None:
    assert move("trips/notes.txt", "--to", "Family", "--yes").exit_code == 0
    assert shown()[2] == "Family/notes.txt"
    result = move("Family/notes.txt", "--back", "--yes")
    assert result.exit_code == 0, result.output
    assert "  Family/notes.txt -> trips/notes.txt" in result.output
    assert shown()[2] == "trips/notes.txt"
    assert len(records(s3)) == 2


def test_a_folder_to_the_top(s3: Any) -> None:
    result = move("trips/Samui/beach/", "--to", "/", "--yes")
    assert result.exit_code == 0, result.output
    assert shown()[1] == "beach/IMG_2.jpg"


def test_a_taken_name_is_said(s3: Any) -> None:
    with catalog.open_catalog() as cat:
        bf.add(cat, "notes.txt", collection="phone", bucket=BUCKET)
    result = move("phone/notes.txt", "--to", "trips", "--yes")
    assert "A name was taken there, so 1 file got a number." in result.output
    assert "phone/notes.txt -> trips/notes (2).txt" in result.output


def test_a_long_list_is_cut(s3: Any) -> None:
    with catalog.open_catalog() as cat:
        for number in range(12):
            bf.add(cat, f"many/{number:02}.txt", collection="trips", bucket=BUCKET)
    result = move("trips/many", "--to", "Family", answer="n")
    assert "many/09.txt" in result.output and "many/10.txt" not in result.output
    assert "  and 2 more" in result.output


def test_nothing_to_move(s3: Any) -> None:
    result = move("trips/Samui", "--to", "trips")
    assert result.exit_code == 0
    assert "every file is there already" in result.output
    assert records(s3) == []


@pytest.mark.parametrize(
    ("args", "words"),
    [
        (("trips/nothing", "--to", "Family"), moves.Why.GONE.value),
        (("trips/Samui", "--to", "trips/Samui/beach"), "cannot be moved into itself"),
        (("trips/notes.txt", "--to", "/"), "a file cannot be outside every folder"),
        (("trips/Samui", "--to", "a\u200bb"), "cannot be the name of a folder"),
    ],
)
def test_refused(s3: Any, args: tuple[str, ...], words: str) -> None:
    result = move(*args, "--yes")
    assert result.exit_code == 1
    assert words in result.output
    assert records(s3) == [] and shown() == [f"trips/{path}" for path in FILES]


def test_backslashes(s3: Any) -> None:
    """On Windows they separate folders; elsewhere a new folder cannot have one in its name."""
    result = move("trips\\Samui" if os.name == "nt" else "trips/Samui", "--to", "a\\b", "--yes")
    if os.name == "nt":
        assert result.exit_code == 0, result.output
        assert shown()[0] == "a/b/Samui/IMG_1.jpg"
    else:
        assert result.exit_code == 1
        assert "cannot be the name of a folder" in result.output


@pytest.mark.parametrize("args", [(), ("--to", "Family", "--back")])
def test_either_to_or_back(s3: Any, args: tuple[str, ...]) -> None:
    result = move("trips/Samui", *args)
    assert result.exit_code == 2


def test_not_signed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "overview", fakes.overview())
    result = move("trips/Samui", "--to", "Family")
    assert result.exit_code == 1


def test_a_failed_sync_after_a_move_is_a_warning(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def failing(*_args: Any, **_kwargs: Any) -> Any:
        raise sync.SyncError("no answer")

    monkeypatch.setattr(sync, "sync", failing)
    result = move("trips/Samui", "--to", "Family", "--yes")
    assert result.exit_code == 0
    assert "Moved 2 files." in result.output
    assert "the catalog was not synced: no answer. The move is recorded" in result.output


def test_a_catalog_that_cannot_be_changed(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(*_args: Any) -> int:
        raise CatalogError("disk full")

    monkeypatch.setattr(catalog.Catalog, "set_places", refused)
    result = move("trips/Samui", "--to", "Family", "--yes")
    assert result.exit_code == 1
    assert "The move is recorded in the bucket" in result.output


def test_a_rebuilt_catalog_says_the_moved_files(capsys: pytest.CaptureFixture[str]) -> None:
    with catalog.open_in_memory() as cat:
        result = rebuild.RebuildResult(cat)
        cli._print_rebuild(result, BUCKET)
        assert "where you moved them" not in capsys.readouterr().out
        result.moved = 3
        cli._print_rebuild(result, BUCKET)
        assert "Files shown where you moved them: 3." in capsys.readouterr().out


def run(*args: str) -> Any:
    return runner.invoke(cli.app, list(args))


def test_make_move_and_remove_an_empty_folder(s3: Any) -> None:
    result = run("new-folder", "Family/2026")
    assert result.exit_code == 0, result.output
    assert "Made the folder Family.\nMade the folder Family/2026." in result.output
    assert "Family  empty" in run("folders").output
    result = move("Family/2026", "--to", "trips", "--yes")
    assert result.exit_code == 0, result.output
    assert "The folder is empty. It will show in another folder." in result.output
    assert "Moved the folder." in result.output
    assert "2026/  empty" in run("folders", "trips").output
    result = run("remove-folder", "trips/2026")
    assert result.exit_code == 0 and "Removed the empty folder trips/2026." in result.output
    assert len(records(s3)) == 3


@pytest.mark.parametrize(
    ("args", "why"),
    [
        (("new-folder", "trips/Samui"), moves.Why.THERE),
        (("new-folder", "/"), moves.Why.NO_NAME),
        (("remove-folder", "trips"), moves.Why.NOT_EMPTY),
        (("remove-folder", "nothing"), moves.Why.GONE),
    ],
)
def test_folders_that_are_refused(s3: Any, args: tuple[str, ...], why: moves.Why) -> None:
    result = run(*args)
    assert result.exit_code == 1 and f"Error: {why.value}" in result.output
    assert records(s3) == []


def test_a_move_names_the_empty_folders_that_go_along(s3: Any) -> None:
    run("new-folder", "Family")
    run("new-folder", "trips/Samui/to sort")
    result = move("Family", "trips/Samui", "--to", "Work", "--yes")
    assert result.exit_code == 0, result.output
    assert "2 folders made by hand will move too:\n  Family\n  trips/Samui/to sort" in result.output


def test_the_top_is_not_removed(s3: Any) -> None:
    result = run("remove-folder", "/")
    assert result.exit_code == 1 and moves.Why.NO_FOLDER_CHOSEN.value in result.output


def test_a_new_folder_needs_a_sign_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "overview", fakes.overview())
    assert run("new-folder", "Family").exit_code == 1


def test_a_new_folder_that_was_not_synced(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def failing(*_args: Any, **_kwargs: Any) -> None:
        raise sync.SyncError("no answer")

    monkeypatch.setattr(sync, "sync", failing)
    result = run("new-folder", "Family")
    assert result.exit_code == 0
    assert "not synced: no answer. The folder is recorded in the bucket" in result.output
