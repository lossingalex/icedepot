# SPDX-License-Identifier: Apache-2.0
"""Local settings in `config.toml`, in the app data folder.

Only plain, non-secret settings live here (the AWS region, the account ID, the setup steps
marked as done and the limit on the saved previews). AWS credentials are
never written to disk by IceDepot (safety rule 4).
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_data_dir

APP_NAME = "IceDepot"
CONFIG_FILE = "config.toml"
DATA_DIR_VARIABLE = "ICEDEPOT_DATA_DIR"
DEFAULT_REGION = "us-east-1"
# The room the saved previews may take on this computer, in GB (10^9 bytes).
DEFAULT_PREVIEW_LIMIT = 5
MIN_PREVIEW_LIMIT = 1
MAX_PREVIEW_LIMIT = 1000

_KEY = re.compile(r"^[a-z_]+$")
_REGION = re.compile(r"^[a-z]{2}(-[a-z]+)+-\d+$")
_ACCOUNT = re.compile(r"^\d{12}$")


class ConfigError(ValueError):
    """A setting has a value IceDepot cannot use."""


def data_dir() -> Path:
    """The app data folder. `ICEDEPOT_DATA_DIR` overrides it (tests, several profiles)."""
    override = os.environ.get(DATA_DIR_VARIABLE)
    return Path(override) if override else Path(user_data_dir(APP_NAME, appauthor=False))


def is_region(text: str) -> bool:
    """True for text written like an AWS region name."""
    return _REGION.match(text) is not None


def validate_region(region: str) -> str:
    if not is_region(region):
        raise ConfigError(f"{region!r} is not an AWS region name, such as us-east-1.")
    return region


def validate_preview_limit(value: object) -> int:
    """The limit on the saved previews in GB, from a number or its text."""
    text = str(value).strip()
    # At most 9 digits, so a very long number is not even converted.
    if re.fullmatch(r"[0-9]{1,9}", text) and (MIN_PREVIEW_LIMIT <= int(text) <= MAX_PREVIEW_LIMIT):
        return int(text)
    raise ConfigError(
        f"The limit must be a whole number of GB, from {MIN_PREVIEW_LIMIT:,} to "
        f"{MAX_PREVIEW_LIMIT:,}."
    )


@dataclass(frozen=True)
class Settings:
    region: str | None = None
    account_id: str | None = None
    # Setup phases the person marked as done, because IceDepot cannot check them itself.
    setup_done: tuple[str, ...] = ()
    # The most room the saved previews may take, in GB. None: the default.
    preview_limit_gb: int | None = None

    @property
    def preview_limit(self) -> int:
        """The limit on the saved previews in GB, chosen or not."""
        return DEFAULT_PREVIEW_LIMIT if self.preview_limit_gb is None else self.preview_limit_gb


def load(folder: Path | None = None) -> Settings:
    path = (folder or data_dir()) / CONFIG_FILE
    if not path.exists():
        return Settings()
    try:
        with path.open("rb") as handle:
            raw = tomllib.load(handle)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(f"{path} is not valid TOML ({error}). Fix or delete that file.") from None
    except OSError as error:
        raise ConfigError(f"{path} cannot be read: {error.strerror or error}.") from None
    region = raw.get("region")
    account_id = raw.get("account_id")
    if region is not None and not isinstance(region, str):
        raise ConfigError(f'region in {path} must be a text value, such as "us-east-1".')
    if region is not None:
        validate_region(region)
    if account_id is not None and not _ACCOUNT.match(str(account_id)):
        raise ConfigError(f"account_id in {path} must be 12 digits.")
    limit = raw.get("preview_limit_gb")
    if limit is not None:
        try:
            limit = validate_preview_limit(limit)
        except ConfigError as error:
            raise ConfigError(f"preview_limit_gb in {path}: {error}") from None
    done = raw.get("setup_done", "")
    return Settings(
        region=region,
        account_id=None if account_id is None else str(account_id),
        setup_done=tuple(name for name in str(done).split(",") if name),
        preview_limit_gb=limit,
    )


def save(settings: Settings, folder: Path | None = None) -> Path:
    """Write the settings. Only flat string keys, so no TOML library is needed to write."""
    target = folder or data_dir()
    target.mkdir(parents=True, exist_ok=True)
    lines = ["# IceDepot settings. No secrets are stored here.\n"]
    values = (
        ("region", settings.region),
        ("account_id", settings.account_id),
        ("setup_done", ",".join(settings.setup_done) or None),
        (
            "preview_limit_gb",
            None if settings.preview_limit_gb is None else str(settings.preview_limit_gb),
        ),
    )
    for key, value in values:
        if value is None:
            continue
        if not _KEY.match(key) or any(ch in value for ch in '"\\\n'):
            raise ConfigError(f"Cannot store {key}.")
        lines.append(f'{key} = "{value}"\n')
    path = target / CONFIG_FILE
    temporary = path.with_suffix(".toml.tmp")
    temporary.write_text("".join(lines), encoding="utf-8")
    temporary.replace(path)
    return path
