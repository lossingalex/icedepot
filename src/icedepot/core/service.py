# SPDX-License-Identifier: Apache-2.0
"""Background service: `icedepot serve --background` at login, on macOS and Windows.

SPEC 4.1, v0.5. On macOS, a LaunchAgent starts the local server at login; on Windows, a
scheduled task of the user does, with ``pythonw`` so no window stays open. Page uploads
then carry on after the terminal is closed. The server saves its one-time link in the app
data folder, readable by the user only, and `icedepot service open` opens it. The only file
this module removes is IceDepot's own LaunchAgent file, on uninstall; on Windows, uninstall
deletes IceDepot's own scheduled task and no file.
"""

from __future__ import annotations

import getpass
import os
import plistlib
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO
from xml.sax.saxutils import escape

from icedepot.core import config
from icedepot.core.processes import NO_WINDOW

LABEL = "icedepot.server"
LINK_FILE = "server-link.txt"
LOG_FILE = "server.log"
# launchd starts agents with a short PATH; add the usual places of user-installed tools.
PATH = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"
# When the system stops the service, IceDepot ends the file it uploads, for this long at most,
# then gives the archive lock back. launchd waits longer than that before it ends the process.
STOP_SECONDS = 60.0
EXIT_TIME_OUT = 90
STOP_POLL_SECONDS = 0.5
NOT_SUPPORTED = (
    "The background service is for macOS and Windows. On this system, keep "
    "`icedepot serve` running in a terminal while uploads run."
)
MACOS = "darwin"
WINDOWS = "win32"
# Windows: IceDepot's own scheduled task, in the root folder of the Task Scheduler, and the
# task file written for `schtasks /Create /XML` (kept, so no file is removed).
TASK_NAME = "IceDepot Server"
TASK_FILE = "icedepot-task.xml"
SCHTASKS = "schtasks.exe"
POWERSHELL = "powershell.exe"
# Ask for the task's state by name: "Running", "Ready", "Disabled"... (not translated).
TASK_STATE = f"(Get-ScheduledTask -TaskName '{TASK_NAME}' -TaskPath '\\' -ErrorAction Stop).State"

Run = Callable[[Sequence[str]], int]
RunText = Callable[[Sequence[str]], tuple[int, str]]


class ServiceError(Exception):
    """The service could not be installed or removed; the message says why."""


def _run(command: Sequence[str]) -> int:
    try:
        return subprocess.run(  # noqa: S603 - fixed launchctl arguments
            list(command),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=EXIT_TIME_OUT + 10,
            check=False,
        ).returncode
    except (OSError, subprocess.TimeoutExpired):
        return -1


def _run_text(command: Sequence[str]) -> tuple[int, str]:
    """Run a fixed system command; its exit code and output (-1 when it could not run)."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed schtasks and PowerShell arguments
            list(command),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=60,
            check=False,
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return -1, ""
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def supported(platform: str = sys.platform) -> bool:
    return platform in (MACOS, WINDOWS)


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
            "ExitTimeOut": EXIT_TIME_OUT,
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


def _stop_mac(run: Run) -> None:
    """Unload the service, if it is loaded, and wait until it has ended its upload."""
    name = f"{_domain()}/{LABEL}"
    if run(["launchctl", "print", name]) != 0:
        return
    run(["launchctl", "bootout", name])
    until = time.monotonic() + EXIT_TIME_OUT
    while run(["launchctl", "print", name]) == 0 and time.monotonic() < until:
        time.sleep(STOP_POLL_SECONDS)


def _install_mac(home: Path | None, data: Path, python: str, run: Run) -> Path:
    """Write IceDepot's LaunchAgent and load it. Returns its path. Raises ServiceError."""
    path = agent_path(home)
    try:
        log_path(data).parent.mkdir(parents=True, exist_ok=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        _stop_mac(run)  # an earlier one, if any
        path.write_bytes(agent(python, data, os.environ.get(config.DATA_DIR_VARIABLE)))
    except OSError as error:
        raise ServiceError(f"Cannot write {path}: {error.strerror or error}.") from None
    if run(["launchctl", "bootstrap", _domain(), str(path)]) != 0:
        raise ServiceError(
            f"launchctl could not load {path}. Run `icedepot service install` again, "
            "or `icedepot serve` in a terminal."
        )
    return path


def _uninstall_mac(home: Path | None, run: Run) -> bool:
    """Unload the service and remove IceDepot's own LaunchAgent file. False if none."""
    path = agent_path(home)
    _stop_mac(run)
    if not path.is_file():
        return False
    try:
        path.unlink()  # IceDepot's own LaunchAgent file, never any other file
    except OSError as error:
        raise ServiceError(f"Cannot remove {path}: {error.strerror or error}.") from None
    return True


def _status_mac(home: Path | None, run: Run) -> Status:
    installed = agent_path(home).is_file()
    running = installed and run(["launchctl", "print", f"{_domain()}/{LABEL}"]) == 0
    return Status(installed, running)


# Windows


def task_path(data: Path | None = None) -> Path:
    return (data or config.data_dir()) / TASK_FILE


def windowless_python(python: str) -> str:
    """``pythonw.exe`` beside ``python``, which runs with no console window; else ``python``."""
    quiet = Path(python).with_name("pythonw.exe")
    return str(quiet) if quiet.is_file() else python


def windows_user() -> str:
    """The signed-in user as Windows names it in a task: ``DOMAIN\\name``."""
    name = os.environ.get("USERNAME") or getpass.getuser()
    domain = os.environ.get("USERDOMAIN")
    return f"{domain}\\{name}" if domain else name


def task(python: str, data: Path, user: str, data_override: str | None = None) -> str:
    """The scheduled task: run the server at the user's logon, with no time limit, again
    after a failure (3 times, a minute apart), and never twice at once."""
    arguments = ["-m", "icedepot", "serve", "--background"]
    if data_override:
        arguments += ["--data-dir", data_override]
    command_line = subprocess.list2cmdline(arguments)
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>IceDepot: runs the local IceDepot server in the background.</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{escape(user)}</UserId>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{escape(user)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>false</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>3</Count>
    </RestartOnFailure>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(python)}</Command>
      <Arguments>{escape(command_line)}</Arguments>
      <WorkingDirectory>{escape(str(data))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def _schtasks(*arguments: str) -> list[str]:
    return [SCHTASKS, *arguments]


def _install_windows(data: Path, python: str, run: RunText) -> str:
    """Register IceDepot's scheduled task and start it. Returns its name. Raises ServiceError."""
    path = task_path(data)
    try:
        log_path(data).parent.mkdir(parents=True, exist_ok=True)
        content = task(
            windowless_python(python),
            data,
            windows_user(),
            os.environ.get(config.DATA_DIR_VARIABLE),
        )
        # schtasks reads task files reliably in UTF-16 with a byte order mark.
        path.write_bytes(content.encode("utf-16"))
    except OSError as error:
        raise ServiceError(f"Cannot write {path}: {error.strerror or error}.") from None
    run(_schtasks("/End", "/TN", TASK_NAME))  # an earlier one, if any
    code, output = run(_schtasks("/Create", "/TN", TASK_NAME, "/XML", str(path), "/F"))
    if code != 0:
        detail = " ".join(output.split())[:300]
        raise ServiceError(
            "Windows did not add the scheduled task"
            + (f" ({detail})" if detail else "")
            + ". Run `icedepot service install` again, or `icedepot serve` in a terminal."
        )
    if run(_schtasks("/Run", "/TN", TASK_NAME))[0] != 0:
        raise ServiceError(
            "The scheduled task was added but did not start; it starts at the next sign-in. "
            "Run `icedepot service install` again to start it now."
        )
    return TASK_NAME


def _task_exists(run: RunText) -> bool:
    return run(_schtasks("/Query", "/TN", TASK_NAME))[0] == 0


def _uninstall_windows(run: RunText) -> bool:
    """Stop and delete IceDepot's own scheduled task. False if there is none."""
    if not _task_exists(run):
        return False
    run(_schtasks("/End", "/TN", TASK_NAME))
    code, output = run(_schtasks("/Delete", "/TN", TASK_NAME, "/F"))
    if code != 0:
        detail = " ".join(output.split())[:300]
        raise ServiceError(
            f"Windows did not remove the scheduled task {TASK_NAME!r}"
            + (f" ({detail})" if detail else "")
            + "."
        )
    return True


def _status_windows(run: RunText) -> Status:
    if not _task_exists(run):
        return Status(False, False)
    code, output = run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", TASK_STATE])
    return Status(True, code == 0 and output.strip() == "Running")


# Either system


def install(
    *,
    home: Path | None = None,
    data: Path | None = None,
    python: str = sys.executable,
    run: Run = _run,
    run_text: RunText = _run_text,
    system: str = sys.platform,
) -> str:
    """Install the service and start it: macOS LaunchAgent or Windows scheduled task.

    Returns where it is (the LaunchAgent file, or the task's name). Raises ServiceError.
    """
    data = data or config.data_dir()
    if system == WINDOWS:
        return _install_windows(data, python, run_text)
    return str(_install_mac(home, data, python, run))


def uninstall(
    *,
    home: Path | None = None,
    run: Run = _run,
    run_text: RunText = _run_text,
    system: str = sys.platform,
) -> bool:
    """Stop and remove the service. False if it was not installed. Raises ServiceError."""
    if system == WINDOWS:
        return _uninstall_windows(run_text)
    return _uninstall_mac(home, run)


def status(
    *,
    home: Path | None = None,
    run: Run = _run,
    run_text: RunText = _run_text,
    system: str = sys.platform,
) -> Status:
    if system == WINDOWS:
        return _status_windows(run_text)
    return _status_mac(home, run)


def background_output(data: Path | None = None) -> IO[str]:
    """The server's log file, opened to add to it, for a server started with no console
    (``pythonw`` on Windows has no output to write to)."""
    path = log_path(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path.open("a", encoding="utf-8", buffering=1)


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
