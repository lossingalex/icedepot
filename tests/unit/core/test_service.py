# SPDX-License-Identifier: Apache-2.0
"""The macOS background service: specs/background-service. launchctl is a fake."""

import os
import plistlib
import stat
from collections.abc import Sequence
from pathlib import Path

import pytest

from icedepot.core import config, service


class FakeLaunchctl:
    def __init__(self, codes: dict[str, int] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.codes = codes or {}

    def __call__(self, command: Sequence[str]) -> int:
        self.calls.append(list(command))
        return self.codes.get(command[1], 0)


def test_only_macos_is_supported() -> None:
    assert service.supported("darwin")
    assert not service.supported("win32")
    assert not service.supported("linux")


def test_install_writes_the_agent_and_loads_it(tmp_path: Path) -> None:
    home, data = tmp_path / "home", tmp_path / "data"
    launchctl = FakeLaunchctl()
    path = service.install(home=home, data=data, python="/venv/bin/python", run=launchctl)
    assert path == home / "Library" / "LaunchAgents" / "icedepot.server.plist"
    agent = plistlib.loads(path.read_bytes())
    assert agent["Label"] == "icedepot.server"
    assert agent["ProgramArguments"] == [
        "/venv/bin/python",
        "-m",
        "icedepot",
        "serve",
        "--background",
    ]
    assert agent["RunAtLoad"] is True
    assert agent["KeepAlive"] == {"SuccessfulExit": False}
    assert agent["StandardOutPath"] == str(data / "logs" / "server.log")
    assert (data / "logs").is_dir()
    # the test environment sets its own app data folder, so the agent keeps it
    assert (
        agent["EnvironmentVariables"][config.DATA_DIR_VARIABLE]
        == os.environ[config.DATA_DIR_VARIABLE]
    )
    assert [call[1] for call in launchctl.calls] == ["bootout", "bootstrap"]
    assert launchctl.calls[1][-1] == str(path)


def test_no_data_folder_variable_when_not_set(tmp_path: Path) -> None:
    agent = plistlib.loads(service.agent("/python", tmp_path, None))
    assert agent["EnvironmentVariables"] == {"PATH": service.PATH}


def test_install_again_replaces_the_agent(tmp_path: Path) -> None:
    home = tmp_path / "home"
    service.install(home=home, data=tmp_path, python="/old", run=FakeLaunchctl())
    path = service.install(home=home, data=tmp_path, python="/new", run=FakeLaunchctl())
    assert plistlib.loads(path.read_bytes())["ProgramArguments"][0] == "/new"


def test_install_refused_by_launchctl(tmp_path: Path) -> None:
    with pytest.raises(service.ServiceError, match="launchctl could not load"):
        service.install(home=tmp_path, data=tmp_path, run=FakeLaunchctl({"bootstrap": 5}))


def test_uninstall_removes_only_the_agent(tmp_path: Path) -> None:
    home = tmp_path / "home"
    path = service.install(home=home, data=tmp_path, run=FakeLaunchctl())
    neighbour = path.parent / "other.plist"
    neighbour.write_text("not ours")
    launchctl = FakeLaunchctl()
    assert service.uninstall(home=home, run=launchctl) is True
    assert not path.exists()
    assert neighbour.read_text() == "not ours"
    assert [call[1] for call in launchctl.calls] == ["bootout"]
    assert service.uninstall(home=home, run=FakeLaunchctl()) is False


def test_status(tmp_path: Path) -> None:
    assert service.status(home=tmp_path, run=FakeLaunchctl()) == service.Status(False, False)
    service.install(home=tmp_path, data=tmp_path, run=FakeLaunchctl())
    assert service.status(home=tmp_path, run=FakeLaunchctl()) == service.Status(True, True)
    stopped = FakeLaunchctl({"print": 113})
    assert service.status(home=tmp_path, run=stopped) == service.Status(True, False)


def test_link_file_is_private(tmp_path: Path) -> None:
    assert service.saved_link(tmp_path) is None
    path = service.save_link("http://127.0.0.1:5000/?token=abc", tmp_path)
    assert service.saved_link(tmp_path) == "http://127.0.0.1:5000/?token=abc"
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    service.save_link("", tmp_path)
    assert service.saved_link(tmp_path) is None


def test_real_launchctl_missing_is_a_failure() -> None:
    assert service._run(["icedepot-no-such-command"]) == -1
