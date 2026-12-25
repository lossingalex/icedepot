# SPDX-License-Identifier: Apache-2.0
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from icedepot.core import config, rules


def test_data_dir_is_isolated_in_tests(tmp_path: Path) -> None:
    assert config.data_dir() == tmp_path / "icedepot-data"


def test_data_dir_default_without_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(config.DATA_DIR_VARIABLE)
    assert config.data_dir().name == "IceDepot"


def test_missing_file_gives_empty_settings() -> None:
    assert config.load() == config.Settings()


def test_round_trip() -> None:
    saved = config.Settings(region="eu-west-3", account_id="123456789012")
    path = config.save(saved)
    assert path == config.data_dir() / "config.toml"
    assert config.load() == saved
    assert "secret" not in path.read_text().lower().replace("no secrets", "")


def test_none_values_are_left_out() -> None:
    path = config.save(config.Settings(region="us-east-1"))
    assert "account_id" not in path.read_text()
    assert config.load() == config.Settings(region="us-east-1")


@pytest.mark.parametrize("region", ["", "us_east_1", "EU-WEST-1", 'us-east-1"', "useast1"])
def test_bad_region(region: str) -> None:
    with pytest.raises(config.ConfigError):
        config.validate_region(region)


def test_bad_values_in_file_are_refused(tmp_path: Path) -> None:
    folder = tmp_path / "custom"
    folder.mkdir()
    (folder / "config.toml").write_text('region = "nowhere"\n')
    with pytest.raises(config.ConfigError):
        config.load(folder)
    (folder / "config.toml").write_text('account_id = "12"\n')
    with pytest.raises(config.ConfigError):
        config.load(folder)


def test_unsafe_value_is_not_written() -> None:
    with pytest.raises(config.ConfigError):
        config.save(config.Settings(region='x"\nother = "y'))


def test_broken_toml_is_a_config_error(tmp_path: Path) -> None:
    (tmp_path / config.CONFIG_FILE).write_text("region = [broken", encoding="utf-8")
    with pytest.raises(config.ConfigError, match="not valid TOML"):
        config.load(tmp_path)


def test_region_must_be_text(tmp_path: Path) -> None:
    (tmp_path / config.CONFIG_FILE).write_text("region = 5\n", encoding="utf-8")
    with pytest.raises(config.ConfigError, match="text value"):
        config.load(tmp_path)


def test_numeric_account_id_is_read_as_text(tmp_path: Path) -> None:
    (tmp_path / config.CONFIG_FILE).write_text("account_id = 123456789012\n", encoding="utf-8")
    assert config.load(tmp_path).account_id == "123456789012"


def test_setup_done_round_trip() -> None:
    config.save(config.Settings(region="us-east-1", setup_done=("stack", "email")))
    assert config.load().setup_done == ("stack", "email")
    config.save(config.Settings(region="us-east-1"))
    assert config.load().setup_done == ()


def test_preview_limit_round_trip() -> None:
    assert config.load().preview_limit == config.DEFAULT_PREVIEW_LIMIT == 5
    config.save(config.Settings(region="us-east-1", preview_limit_gb=20))
    assert config.load() == config.Settings(region="us-east-1", preview_limit_gb=20)
    assert config.load().preview_limit == 20


@pytest.mark.parametrize("value", [1, "1", " 7 ", 1000, "1000"])
def test_good_preview_limits(value: object) -> None:
    assert config.validate_preview_limit(value) == int(str(value))


@pytest.mark.parametrize(
    "value", [0, -1, 1001, 1.5, True, "", "five", "5 GB", "1e2", "\u0665", "9" * 5000]
)
def test_bad_preview_limits(value: object) -> None:
    with pytest.raises(config.ConfigError, match=r"from 1 to 1,000\.$"):
        config.validate_preview_limit(value)


def test_bad_preview_limit_in_the_file(tmp_path: Path) -> None:
    (tmp_path / config.CONFIG_FILE).write_text("preview_limit_gb = 0\n", encoding="utf-8")
    with pytest.raises(config.ConfigError, match=r"preview_limit_gb in .*from 1 to"):
        config.load(tmp_path)


def test_a_file_that_is_not_utf8_is_a_config_error(tmp_path: Path) -> None:
    (tmp_path / config.CONFIG_FILE).write_bytes(b'region = "\xff"\n')
    with pytest.raises(config.ConfigError, match="not valid TOML"):
        config.load(tmp_path)


def test_files_to_leave_out_are_kept(tmp_path: Path) -> None:
    chosen = rules.checked(["*.bak", "été #1 = [x]*", "a, b"], ["video", "pdf"], "1.5 KB", "4 GB")
    config.save(config.Settings(region="eu-west-3", leave_out=chosen), tmp_path)
    assert config.load(tmp_path) == config.Settings(region="eu-west-3", leave_out=chosen)


def test_no_rules_leave_no_line(tmp_path: Path) -> None:
    text = config.save(config.Settings(region="eu-west-3"), tmp_path).read_text(encoding="utf-8")
    assert "leave_out" not in text


@pytest.mark.parametrize(
    "line",
    [
        'leave_out_types = "film"',
        'leave_out_larger_than = "big"',
        'leave_out_names = "*"',
        'leave_out_names = ["*.bak"]',
    ],
)
def test_rules_that_cannot_be_read(tmp_path: Path, line: str) -> None:
    (tmp_path / config.CONFIG_FILE).write_text(line + "\n", encoding="utf-8")
    with pytest.raises(config.ConfigError, match=r"What to leave out.*begin with leave_out"):
        config.load(tmp_path)


def test_two_changes_at_the_same_moment_are_both_kept(tmp_path: Path) -> None:
    both_ask = threading.Barrier(2)

    def change(edit: Callable[[config.Settings], config.Settings]) -> None:
        both_ask.wait(5)
        for _ in range(20):
            config.change(edit, tmp_path)

    def region(now: config.Settings) -> config.Settings:
        time.sleep(0.001)
        return replace(now, region="eu-central-1" if now.region != "eu-central-1" else "us-east-1")

    def limit(now: config.Settings) -> config.Settings:
        time.sleep(0.001)
        return replace(now, preview_limit_gb=(now.preview_limit_gb or 0) + 1)

    with ThreadPoolExecutor(2) as pool:
        for one in [pool.submit(change, edit) for edit in (region, limit)]:
            one.result(timeout=30)
    assert config.load(tmp_path) == config.Settings(region="us-east-1", preview_limit_gb=20)
    assert [path.name for path in tmp_path.iterdir()] == [config.CONFIG_FILE]


def test_a_change_that_changes_nothing_writes_nothing(tmp_path: Path) -> None:
    assert config.change(lambda now: now, tmp_path) == config.Settings()
    assert not (tmp_path / config.CONFIG_FILE).exists()
