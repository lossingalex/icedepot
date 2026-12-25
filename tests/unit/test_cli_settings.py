# SPDX-License-Identifier: Apache-2.0
"""``icedepot settings``: specs/command-line. Temporary folders only, and no AWS call."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from icedepot.cli.main import app
from icedepot.core import config, preview_cache, rules

runner = CliRunner()


@pytest.fixture(autouse=True)
def small_gigabytes(monkeypatch: pytest.MonkeyPatch) -> None:
    """A "GB" of the limit is one million bytes here, so the tests need no real room."""
    monkeypatch.setattr(preview_cache, "GB", 10**6)


def saved_preview(size: int) -> Path:
    sha = "ab" * 32
    path = preview_cache.cache_root() / "ab" / sha / "p512.webp"
    path.parent.mkdir(parents=True)
    path.write_bytes(bytes(size))
    os.utime(path, (1e9, 1e9))
    return path


def test_shows_the_settings() -> None:
    copy = saved_preview(1_200_000)
    result = runner.invoke(app, ["settings"])
    assert result.exit_code == 0
    assert "Saved previews: 1.2 MB of 5 GB used, in " in result.output
    assert str(preview_cache.cache_root()) in result.output
    assert copy.exists()


def test_changes_the_limit_and_makes_room() -> None:
    config.save(config.Settings(region="eu-west-3"))
    copy = saved_preview(3 * 10**6)
    result = runner.invoke(app, ["settings", "--preview-limit", "10"])
    assert result.exit_code == 0 and "is now 10 GB" in result.output
    assert "Removed" not in result.output and copy.exists()
    result = runner.invoke(app, ["settings", "--preview-limit", "2"])
    assert "Removed 1 saved preview (3.0 MB)." in result.output
    assert "Saved previews: 0 bytes of 2 GB used" in result.output
    assert not copy.exists()
    assert config.load() == config.Settings(region="eu-west-3", preview_limit_gb=2)


@pytest.mark.parametrize("limit", ["0", "1001", "lots"])
def test_refuses_another_limit(limit: str) -> None:
    result = runner.invoke(app, ["settings", "--preview-limit", limit])
    assert result.exit_code == 1
    assert "from 1 to 1,000" in result.output
    assert config.load().preview_limit == 5


def test_settings_that_cannot_be_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    def full(settings: config.Settings) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(config, "save", full)
    result = runner.invoke(app, ["settings", "--preview-limit", "2"])
    assert result.exit_code == 1
    assert "cannot be saved: disk full" in result.output


def test_changes_what_is_left_out() -> None:
    config.save(config.Settings(region="eu-west-3"))
    result = runner.invoke(app, ["settings"])
    assert "Left out of the archive: only system and temporary files." in result.output
    options = ["--leave-out", "*.bak", "--leave-out", "draft*", "--leave-out-type", "video"]
    result = runner.invoke(app, ["settings", *options, "--larger-than", "4GB"])
    assert result.exit_code == 0, result.output
    for part in ("*.bak", "draft*", "Videos", "4 GB"):
        assert part in result.output.split("besides system")[1]
    chosen = rules.checked(["*.bak", "draft*"], ["video"], larger_than="4GB")
    assert config.load() == config.Settings(region="eu-west-3", leave_out=chosen)
    options = ["--keep", "*.bak", "--keep-type", "video", "--larger-than", "none"]
    result = runner.invoke(app, ["settings", *options])
    assert result.exit_code == 0, result.output
    assert config.load().leave_out == rules.checked(["draft*"])


@pytest.mark.parametrize(
    "options",
    [
        ["--leave-out", "*"],
        ["--keep", "*.old"],
        ["--leave-out-type", "film"],
        ["--keep-type", "video"],
        ["--smaller-than", "tiny"],
    ],
)
def test_refuses_rules_that_make_no_sense(options: list[str]) -> None:
    before = config.Settings(leave_out=rules.checked(["*.bak"]))
    config.save(before)
    result = runner.invoke(app, ["settings", "--preview-limit", "9", *options])
    assert result.exit_code == 1 and "Error: " in result.output
    assert config.load() == before
