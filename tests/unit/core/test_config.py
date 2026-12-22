# SPDX-License-Identifier: Apache-2.0
from pathlib import Path

import pytest

from icedepot.core import config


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
