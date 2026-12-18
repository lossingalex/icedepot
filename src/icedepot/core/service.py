# SPDX-License-Identifier: Apache-2.0
"""Background service on macOS: a LaunchAgent that runs `icedepot serve --background`.

SPEC 4.1, v0.5. The LaunchAgent starts the local server at login, so page uploads carry
on after the terminal is closed. The server saves its one-time link in the app data folder,
readable by the user only, and `icedepot service open` opens it. The only file this module
removes is IceDepot's own LaunchAgent file, on uninstall.
"""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from icedepot.core import config

LABEL = "icedepot.server"
LINK_FILE = "server-link.txt"
LOG_FILE = "server.log"
# launchd starts agents with a short PATH; add the usual places of user-installed tools.
PATH = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"
NOT_MAC = (
    "The background service is for macOS for now. On this system, keep "
    "`icedepot serve` running in a terminal while uploads run."
)

Run = Callable[[Sequence[str]], int]


class ServiceError(Exception):
    """The service could not be installed or removed; the message says why."""


def _run(command: Sequence[str]) -> int:
    try:
        return subprocess.run(  # noqa: S603 - fixed launchctl arguments
            list(command),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
            check=False,
        ).returncode
    except (OSError, subprocess.TimeoutExpired):
        return -1


def supported(platform: str = sys.platform) -> bool:
    return platform == "darwin"


def agent_path(home: Path | None = None) -> Path:
    return (home or Path.home()) / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def link_path(data: Path | None = None) -> Path:
    return (data or config.data_dir()) / LINK_FILE


def log_path(data: Path | None = None) -> Path:
    return (data or config.data_dir()) / "logs" / LOG_FILE


def agent(python: str, data: Path, data_override: str | None = None) -> bytes:
    """The LaunchAgent: run the server now and at login, again only after an error."""
    environment = {"PATH": PATH}
    if data_override:
        environment[config.DATA_DIR_VARIABLE] = data_override
    log = str(log_path(data))
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": [python, "-m", "icedepot", "serve", "--background"],
            "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False},
            "EnvironmentVariables": environment,
            "StandardOutPath": log,
            "StandardErrorPath": log,
        }
    )


def _domain() -> str:
    return f"gui/{os.getuid()}" if hasattr(os, "getuid") else "gui/0"


@dataclass(frozen=True)
class Status:
    installed: bool
    running: bool


def install(
    *,
    home: Path | None = None,
    data: Path | None = None,
    python: str = sys.executable,
    run: Run = _run,
) -> Path:
    """Write IceDepot's LaunchAgent and load it. Returns its path. Raises ServiceError."""
    data = data or config.data_dir()
    path = agent_path(home)
    try:
        log_path(data).parent.mkdir(parents=True, exist_ok=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        run(["launchctl", "bootout", f"{_domain()}/{LABEL}"])  # an earlier one, if any
        path.write_bytes(agent(python, data, os.environ.get(config.DATA_DIR_VARIABLE)))
    except OSError as error:
        raise ServiceError(f"Cannot write {path}: {error.strerror or error}.") from None
    if run(["launchctl", "bootstrap", _domain(), str(path)]) != 0:
        raise ServiceError(
            f"launchctl could not load {path}. Run `icedepot service install` again, "
            "or `icedepot serve` in a terminal."
        )
    return path


def uninstall(*, home: Path | None = None, run: Run = _run) -> bool:
    """Unload the service and remove IceDepot's own LaunchAgent file. False if none."""
    path = agent_path(home)
    run(["launchctl", "bootout", f"{_domain()}/{LABEL}"])
    if not path.is_file():
        return False
    try:
        path.unlink()  # IceDepot's own LaunchAgent file, never any other file
    except OSError as error:
        raise ServiceError(f"Cannot remove {path}: {error.strerror or error}.") from None
    return True


def status(*, home: Path | None = None, run: Run = _run) -> Status:
    installed = agent_path(home).is_file()
    running = installed and run(["launchctl", "print", f"{_domain()}/{LABEL}"]) == 0
    return Status(installed, running)


def save_link(url: str, data: Path | None = None) -> Path:
    """Write the server's link, readable and writable by the user only."""
    path = link_path(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(url)
    if os.name != "nt":
        path.chmod(0o600)
    return path


def saved_link(data: Path | None = None) -> str | None:
    try:
        text = link_path(data).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text or None
