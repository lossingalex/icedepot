# SPDX-License-Identifier: Apache-2.0
"""`icedepot folders` and `icedepot timeline` (specs/command-line). Temporary catalog only."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import catalog
from tests.browse_fixtures import BUCKET, COLLECTION, add, many_rows, sample

runner = CliRunner()


@pytest.fixture
def archived() -> dict[str, str]:
    with catalog.open_catalog() as cat:
        return sample(cat)


def test_nothing_archived() -> None:
    for command in ("folders", "timeline"):
        result = runner.invoke(cli.app, [command])
        assert result.exit_code == 0
        assert "Nothing is archived yet." in result.output


def test_collections(archived: dict[str, str]) -> None:
    result = runner.invoke(cli.app, ["folders"])
    assert result.exit_code == 0
    assert f"Folders in {BUCKET} (1):" in result.output
    assert f"{COLLECTION}  4 files, 8.0 KB" in result.output


def test_one_folder(archived: dict[str, str]) -> None:
    result = runner.invoke(cli.app, ["folders", COLLECTION])
    assert result.exit_code == 0
    assert "photos-2019: 1 folder, 2 files." in result.output
    assert "Koh Samui/  2 files, 3.0 KB" in result.output
    assert "photos-2019/clip.mp4  5.0 KB  2021-03-05" in result.output
    nested = runner.invoke(cli.app, ["folders", COLLECTION, "Koh Samui"])
    assert "photos-2019/Koh Samui: 1 folder, 1 file." in nested.output
    assert "beach/  1 file" in nested.output


def test_all_files_of_a_large_folder() -> None:
    with catalog.open_catalog() as cat:
        cat.start_batch("b1", "Pictures/many", "many", bucket=BUCKET)
        many_rows(cat)
        for number in range(1100):
            add(cat, f"IMG_{number:04d}.jpg", collection="many")
    result = runner.invoke(cli.app, ["folders", "many"])
    assert result.exit_code == 0
    assert "many: 0 folders, 1100 files." in result.output
    assert "many/IMG_1099.jpg" in result.output


def test_unknown_folder(archived: dict[str, str]) -> None:
    result = runner.invoke(cli.app, ["folders", COLLECTION, "nowhere"])
    assert result.exit_code == 1
    assert "There is no folder photos-2019/nowhere in the archive." in result.output


def test_months(archived: dict[str, str]) -> None:
    result = runner.invoke(cli.app, ["timeline"])
    assert result.exit_code == 0
    assert result.output.index("2021-03  1 file") < result.output.index("2019-07  3 files")


def test_one_month(archived: dict[str, str]) -> None:
    result = runner.invoke(cli.app, ["timeline", "2019-07"])
    assert result.exit_code == 0
    assert "3 files dated 2019-07, oldest first (3):" in result.output
    lines = result.output.splitlines()
    first = next(i for i, line in enumerate(lines) if "IMG_1.jpg" in line)
    second = next(i for i, line in enumerate(lines) if "IMG_2.jpg" in line)
    assert first < second
    assert "photos-2019/Koh Samui/IMG_1.jpg  1.0 KB  2019-07-02" in result.output


def test_empty_month(archived: dict[str, str]) -> None:
    result = runner.invoke(cli.app, ["timeline", "2018-01"])
    assert result.exit_code == 0
    assert "No archived file is dated 2018-01." in result.output


def test_wrong_month(archived: dict[str, str]) -> None:
    result = runner.invoke(cli.app, ["timeline", "July"])
    assert result.exit_code == 1
    assert "YYYY-MM" in result.output


def test_where_a_folder_is_in_s3(archived: dict[str, str]) -> None:
    result = runner.invoke(cli.app, ["folders", COLLECTION, "Koh Samui", "--s3"])
    assert result.exit_code == 0
    assert "The files of photos-2019/Koh Samui are in 1 S3 folder:" in result.output
    assert "data/photos-2019/Koh Samui/  2 files\n" in result.output
    assert "prefix=data/photos-2019/Koh%20Samui/" in result.output
    with catalog.open_catalog() as cat:
        key = "data/photos-2019/Koh Samui/IMG_1.jpg"
        cat.set_places(BUCKET, [(key, "Family", "IMG_1.jpg")], {}, None, None, (("Empty", ""),))
    moved = runner.invoke(cli.app, ["folders", "Family", "--s3"])
    assert "data/photos-2019/Koh Samui/  1 file of the 2 in it\n" in moved.output
    empty = runner.invoke(cli.app, ["folders", "Empty", "--s3"])
    assert empty.exit_code == 0 and "Empty is empty: S3 holds nothing for it." in empty.output


@pytest.mark.parametrize("args", [[], ["nowhere"]])
def test_no_folder_to_look_for_in_s3(archived: dict[str, str], args: list[str]) -> None:
    result = runner.invoke(cli.app, ["folders", *args, "--s3"])
    assert result.exit_code == 1 and "Error: " in result.output
