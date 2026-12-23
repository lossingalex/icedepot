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
    def __init__(
        self, codes: dict[str, int] | None = None, loaded: bool = False, stopping: int = 0
    ) -> None:
        self.calls: list[list[str]] = []
        self.codes = codes or {}
        self.loaded = loaded
        self.stopping = stopping  # how often it is still there after it was asked to stop

    def __call__(self, command: Sequence[str]) -> int:
        self.calls.append(list(command))
        if command[1] == "bootout":
            self.loaded = False
        if command[1] == "print" and "print" not in self.codes and not self.loaded:
            self.stopping -= 1
            return 0 if self.stopping >= 0 else 113
        return self.codes.get(command[1], 0)


def test_macos_and_windows_are_supported() -> None:
    assert service.supported("darwin")
    assert service.supported("win32")
    assert not service.supported("linux")


def test_install_writes_the_agent_and_loads_it(tmp_path: Path) -> None:
    home, data = tmp_path / "home", tmp_path / "data"
    launchctl = FakeLaunchctl()
    path = Path(
        service.install(
            system="darwin", home=home, data=data, python="/venv/bin/python", run=launchctl
        )
    )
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
    assert agent["ExitTimeOut"] > service.STOP_SECONDS + 20  # time to give the lock back
    assert (data / "logs").is_dir()
    # the test environment sets its own app data folder, so the agent keeps it
    assert (
        agent["EnvironmentVariables"][config.DATA_DIR_VARIABLE]
        == os.environ[config.DATA_DIR_VARIABLE]
    )
    assert [call[1] for call in launchctl.calls] == ["print", "bootstrap"]
    assert launchctl.calls[-1][-1] == str(path)


def test_no_data_folder_variable_when_not_set(tmp_path: Path) -> None:
    agent = plistlib.loads(service.agent("/python", tmp_path, None))
    assert agent["EnvironmentVariables"] == {"PATH": service.PATH}


def test_install_again_replaces_the_agent(tmp_path: Path) -> None:
    home = tmp_path / "home"
    service.install(system="darwin", home=home, data=tmp_path, python="/old", run=FakeLaunchctl())
    path = Path(
        service.install(
            system="darwin", home=home, data=tmp_path, python="/new", run=FakeLaunchctl()
        )
    )
    assert plistlib.loads(path.read_bytes())["ProgramArguments"][0] == "/new"


def test_install_again_waits_for_the_upload_of_the_old_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[float] = []
    monkeypatch.setattr(service.time, "sleep", waits.append)
    launchctl = FakeLaunchctl(loaded=True, stopping=2)
    service.install(system="darwin", home=tmp_path, data=tmp_path, run=launchctl)
    calls = [call[1] for call in launchctl.calls]
    assert calls == ["print", "bootout", "print", "print", "print", "bootstrap"]
    assert waits == [service.STOP_POLL_SECONDS] * 2


def test_a_service_that_never_stops_is_not_waited_for_for_ever(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "EXIT_TIME_OUT", 0.01)
    monkeypatch.setattr(service, "STOP_POLL_SECONDS", 0.001)
    launchctl = FakeLaunchctl(loaded=True, stopping=10**9)
    service.install(system="darwin", home=tmp_path, data=tmp_path, run=launchctl)
    assert launchctl.calls[-1][1] == "bootstrap"


def test_install_refused_by_launchctl(tmp_path: Path) -> None:
    with pytest.raises(service.ServiceError, match="launchctl could not load"):
        service.install(
            system="darwin", home=tmp_path, data=tmp_path, run=FakeLaunchctl({"bootstrap": 5})
        )


def test_uninstall_removes_only_the_agent(tmp_path: Path) -> None:
    home = tmp_path / "home"
    path = Path(service.install(system="darwin", home=home, data=tmp_path, run=FakeLaunchctl()))
    neighbour = path.parent / "other.plist"
    neighbour.write_text("not ours")
    launchctl = FakeLaunchctl(loaded=True)
    assert service.uninstall(system="darwin", home=home, run=launchctl) is True
    assert not path.exists()
    assert neighbour.read_text() == "not ours"
    assert [call[1] for call in launchctl.calls] == ["print", "bootout", "print"]
    assert service.uninstall(system="darwin", home=home, run=FakeLaunchctl()) is False


def test_status(tmp_path: Path) -> None:
    assert service.status(system="darwin", home=tmp_path, run=FakeLaunchctl()) == service.Status(
        False, False
    )
    service.install(system="darwin", home=tmp_path, data=tmp_path, run=FakeLaunchctl())
    assert service.status(
        system="darwin", home=tmp_path, run=FakeLaunchctl(loaded=True)
    ) == service.Status(True, True)
    stopped = FakeLaunchctl({"print": 113})
    assert service.status(system="darwin", home=tmp_path, run=stopped) == service.Status(
        True, False
    )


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


# Windows: the scheduled task. schtasks and PowerShell are fakes.


class FakeSchtasks:
    """Answers schtasks and PowerShell like Windows, keeping whether the task exists."""

    def __init__(
        self, exists: bool = False, codes: dict[str, int] | None = None, state: str = "Running"
    ) -> None:
        self.calls: list[list[str]] = []
        self.exists = exists
        self.codes = codes or {}
        self.state = state

    def __call__(self, command: Sequence[str]) -> tuple[int, str]:
        self.calls.append(list(command))
        if command[0] == service.POWERSHELL:
            return 0, self.state + "\r\n"
        action = command[1]
        code = self.codes.get(action, 0)
        if action == "/Query":
            return (0 if self.exists else 1), ""
        if action == "/Create" and code == 0:
            self.exists = True
        if action == "/Delete" and code == 0:
            self.exists = False
        return code, "ERROR: Access is denied." if code else "SUCCESS"


def actions(fake: FakeSchtasks) -> list[str]:
    return [call[1] for call in fake.calls if call[0] == service.SCHTASKS]


def test_windows_task_runs_the_server_at_logon(tmp_path: Path) -> None:
    content = service.task("C:\\venv\\Scripts\\pythonw.exe", tmp_path, "PC\\me")
    assert "<LogonTrigger>" in content and "<UserId>PC\\me</UserId>" in content
    assert "<Command>C:\\venv\\Scripts\\pythonw.exe</Command>" in content
    assert "<Arguments>-m icedepot serve --background</Arguments>" in content
    assert "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>" in content
    assert "<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>" in content
    assert "<RunLevel>LeastPrivilege</RunLevel>" in content
    assert "<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>" in content


def test_windows_task_passes_the_data_folder_and_escapes_text(tmp_path: Path) -> None:
    content = service.task("C:\\py & co\\pythonw.exe", tmp_path, "me", "D:\\Ice Depot")
    assert "<Command>C:\\py &amp; co\\pythonw.exe</Command>" in content
    assert '--data-dir "D:\\Ice Depot"</Arguments>' in content


def test_windowless_python_is_used_when_there(tmp_path: Path) -> None:
    python = tmp_path / "python.exe"
    assert service.windowless_python(str(python)) == str(python)
    (tmp_path / "pythonw.exe").write_bytes(b"")
    assert service.windowless_python(str(python)) == str(tmp_path / "pythonw.exe")


def test_windows_install_registers_and_starts_the_task(tmp_path: Path) -> None:
    fake = FakeSchtasks()
    name = service.install(
        system="win32", data=tmp_path, python="C:\\py\\python.exe", run_text=fake
    )
    assert name == service.TASK_NAME
    assert actions(fake) == ["/End", "/Create", "/Run"]
    create = fake.calls[1]
    assert create[create.index("/TN") + 1] == service.TASK_NAME
    task_file = Path(create[create.index("/XML") + 1])
    assert task_file == tmp_path / service.TASK_FILE
    content = task_file.read_bytes().decode("utf-16")
    assert content.startswith('<?xml version="1.0" encoding="UTF-16"?>')
    assert "/F" in create
    assert (tmp_path / "logs").is_dir()


def test_windows_install_refused(tmp_path: Path) -> None:
    fake = FakeSchtasks(codes={"/Create": 1})
    with pytest.raises(service.ServiceError, match=r"did not add the scheduled task.*Access"):
        service.install(system="win32", data=tmp_path, run_text=fake)
    assert "/Run" not in actions(fake)


def test_windows_install_not_started(tmp_path: Path) -> None:
    with pytest.raises(service.ServiceError, match="next sign-in"):
        service.install(system="win32", data=tmp_path, run_text=FakeSchtasks(codes={"/Run": 1}))


def test_windows_uninstall_deletes_only_the_task(tmp_path: Path) -> None:
    fake = FakeSchtasks(exists=True)
    assert service.uninstall(system="win32", run_text=fake) is True
    assert actions(fake) == ["/Query", "/End", "/Delete"]
    assert fake.calls[-1] == [service.SCHTASKS, "/Delete", "/TN", service.TASK_NAME, "/F"]
    assert service.uninstall(system="win32", run_text=FakeSchtasks()) is False


def test_windows_uninstall_refused() -> None:
    with pytest.raises(service.ServiceError, match="did not remove"):
        service.uninstall(system="win32", run_text=FakeSchtasks(exists=True, codes={"/Delete": 1}))


def test_windows_status() -> None:
    assert service.status(system="win32", run_text=FakeSchtasks()) == service.Status(False, False)
    running = FakeSchtasks(exists=True)
    assert service.status(system="win32", run_text=running) == service.Status(True, True)
    assert running.calls[-1][0] == service.POWERSHELL
    ready = FakeSchtasks(exists=True, state="Ready")
    assert service.status(system="win32", run_text=ready) == service.Status(True, False)


def test_background_output_appends_to_the_log(tmp_path: Path) -> None:
    with service.background_output(tmp_path) as handle:
        handle.write("first\n")
    with service.background_output(tmp_path) as handle:
        handle.write("second\n")
    assert service.log_path(tmp_path).read_text(encoding="utf-8") == "first\nsecond\n"


def test_real_schtasks_missing_is_a_failure() -> None:
    assert service._run_text(["icedepot-no-such-command"]) == (-1, "")
