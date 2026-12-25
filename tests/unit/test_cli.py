# SPDX-License-Identifier: Apache-2.0
"""The `icedepot` command: specs/command-line. The server and the browser are fakes."""

import asyncio
import errno
import logging
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from importlib.metadata import version
from pathlib import Path

import pytest
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import service
from icedepot.web.settings import every_browser_knows_the_name

runner = CliRunner()


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, list]]:
    calls: dict[str, list] = {"run": [], "browser": [], "ipv6": []}

    def fake_run(server, socks: list[socket.socket]) -> None:
        calls["run"].append((server, socks[0].getsockname()))
        calls["ipv6"] += [sock.getsockname()[:2] for sock in socks[1:]]
        server.started = True  # what Uvicorn does once it listens

    monkeypatch.setattr(cli, "run_server", fake_run)
    monkeypatch.setattr(cli, "every_browser_knows_the_name", lambda: True)
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: calls["browser"].append(url))
    yield calls
    wait_for_browser_thread()  # or it opens the browser of the next test


def wait_for_browser_thread() -> None:
    import threading

    for thread in threading.enumerate():
        if thread.name == "icedepot-browser":
            thread.join(timeout=5)


def test_version() -> None:
    result = runner.invoke(cli.app, ["--version"])
    assert result.exit_code == 0
    assert result.output == f"icedepot {version('icedepot')}\n"


def test_help_lists_serve() -> None:
    result = runner.invoke(cli.app, ["--help"])
    assert result.exit_code == 0
    assert "serve" in result.output
    assert "Start the local web interface" in result.output


def test_serve_no_browser(fakes: dict[str, list]) -> None:
    result = runner.invoke(cli.app, ["serve", "--no-browser"])
    assert result.exit_code == 0, result.output
    [(_server, (host, port))] = fakes["run"]
    assert host == "127.0.0.1"
    assert port > 0
    assert f"http://icedepot.localhost:{port}/?token=" in result.output
    assert "put 127.0.0.1 in place of icedepot.localhost" in " ".join(result.output.split())
    wait_for_browser_thread()
    assert fakes["browser"] == []


@pytest.mark.parametrize("args", [[], ["serve"]])
def test_plain_start_opens_the_browser(fakes: dict[str, list], args: list[str]) -> None:
    result = runner.invoke(cli.app, args)
    assert result.exit_code == 0, result.output
    wait_for_browser_thread()
    [url] = fakes["browser"]
    assert url.startswith("http://icedepot.localhost:")
    assert "?token=" in url
    assert url in result.output


def test_each_run_has_a_new_token(fakes: dict[str, list]) -> None:
    first = runner.invoke(cli.app, ["serve", "--no-browser"]).output
    second = runner.invoke(cli.app, ["serve", "--no-browser"]).output

    def token(output: str) -> str:
        return output.split("?token=")[1].split()[0]

    assert token(first) != token(second)


def test_chosen_port(fakes: dict[str, list]) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
    result = runner.invoke(cli.app, ["serve", "--no-browser", "--port", str(free_port)])
    assert result.exit_code == 0, result.output
    assert fakes["run"][0][1] == ("127.0.0.1", free_port)


def test_port_in_use(fakes: dict[str, list]) -> None:
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen(1)
        port = taken.getsockname()[1]
        result = runner.invoke(cli.app, ["serve", "--no-browser", "--port", str(port)])
    assert result.exit_code == 1
    assert f"port {port}" in result.output
    assert fakes["run"] == []


@pytest.fixture
def usual_port(monkeypatch: pytest.MonkeyPatch) -> int:
    """A usual port that is free now, whatever else runs on this computer."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = int(probe.getsockname()[1])
    monkeypatch.setattr(cli, "DEFAULT_PORT", port)
    return port


def test_the_usual_port() -> None:
    assert cli.DEFAULT_PORT == 4233


@pytest.mark.parametrize("args", [["serve", "--no-browser"], []])
def test_the_same_port_at_each_start(
    fakes: dict[str, list], usual_port: int, args: list[str]
) -> None:
    for _ in range(2):
        assert runner.invoke(cli.app, args).exit_code == 0
    assert [address for _, address in fakes["run"]] == [("127.0.0.1", usual_port)] * 2
    assert set(fakes["ipv6"]) <= {("::1", usual_port)}


def test_the_usual_port_is_taken(fakes: dict[str, list], usual_port: int) -> None:
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", usual_port))
        taken.listen(1)
        result = runner.invoke(cli.app, ["serve", "--no-browser"])
    assert result.exit_code == 0, result.output
    [(_server, (host, port))] = fakes["run"]
    assert host == "127.0.0.1"
    assert port != usual_port
    assert f"Port {usual_port} is in use" in result.output
    assert f":{port}/?token=" in result.output


def test_a_random_port(fakes: dict[str, list], usual_port: int) -> None:
    assert runner.invoke(cli.app, ["serve", "--no-browser", "--port", "0"]).exit_code == 0
    assert fakes["run"][0][1][1] != usual_port


def test_somebody_else_on_ipv6_never_gets_the_token(fakes: dict[str, list]) -> None:
    try:
        taken = socket.create_server(("::1", 0), family=socket.AF_INET6)
    except OSError:
        pytest.skip("this computer has no ::1")
    with taken:
        port = str(taken.getsockname()[1])
        result = runner.invoke(cli.app, ["serve", "--no-browser", "--port", port])
    assert result.exit_code == 0, result.output
    assert f"http://127.0.0.1:{port}/?token=" in result.output
    assert "icedepot.localhost" not in result.output
    assert fakes["ipv6"] == []


def test_a_computer_without_ipv6(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_ipv6(port: int, host: str = "") -> socket.socket:
        raise OSError(errno.EADDRNOTAVAIL, "no such address")

    monkeypatch.setattr(cli, "bind_socket", no_ipv6)
    assert cli.bind_ipv6(1) == ([], True)


def test_an_older_mac_opens_the_number(
    fakes: dict[str, list], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "every_browser_knows_the_name", lambda: False)
    result = runner.invoke(cli.app, ["serve"])
    wait_for_browser_thread()
    [url] = fakes["browser"]
    assert url.startswith("http://127.0.0.1:")
    assert "in Chrome or Firefox: http://icedepot.localhost:" in result.output


@pytest.mark.parametrize(
    ("mac", "known"),
    [("", True), ("26.1", True), ("16.0", True), ("27", True), ("15.7.2", False), ("11", False)],
)
def test_which_macs_know_the_name(mac: str, known: bool) -> None:
    assert every_browser_knows_the_name(mac) is known


def test_no_host_option() -> None:
    result = runner.invoke(cli.app, ["serve", "--host", "0.0.0.0"])  # noqa: S104 (must be refused)
    assert result.exit_code != 0


def test_server_settings_are_quiet() -> None:
    from icedepot.web.settings import ServerSettings

    server = cli.make_server(ServerSettings(port=1))
    assert server.config.access_log is False
    assert server.config.server_header is False
    assert server.config.timeout_graceful_shutdown == cli.SHUTDOWN_S


def test_a_page_cut_short_by_the_stop_shows_no_trace(caplog: pytest.LogCaptureFixture) -> None:
    from icedepot.web.settings import ServerSettings

    cli.make_server(ServerSettings(port=1))
    log = logging.getLogger("uvicorn.error")
    log.addHandler(caplog.handler)
    try:
        for error in (asyncio.CancelledError(), ValueError("a real one")):
            log.error("Exception in ASGI application", exc_info=error)
        log.error("no exception at all")
    finally:
        log.removeHandler(caplog.handler)
    shown = [record.exc_info[1] if record.exc_info else None for record in caplog.records]
    assert {repr(one) for one in shown} == {"ValueError('a real one')", "None"}


class _FakeRunner:
    """A page run still going when the server stops."""

    def __init__(
        self,
        busy: bool,
        interrupt_wait: bool = False,
        writing: bool = True,
        uploads: bool = True,
        ends: bool = True,
    ) -> None:
        self.busy = busy
        self.at_upload = busy and writing and uploads
        self.ends = ends
        self.gave_lock_back = False
        self.writing = busy and writing
        self.loaded = False
        self.interrupt_wait = interrupt_wait
        self.stopped = False
        self.waits = 0

    def load(self) -> None:
        self.loaded = True

    def stop(self) -> None:
        self.stopped = True

    def wait(self, timeout: float | None = None) -> bool:
        self.waits += 1
        if self.interrupt_wait:
            raise KeyboardInterrupt  # Ctrl+C a second time
        return self.ends and self.waits > 1

    def give_lock_back(self) -> None:
        self.gave_lock_back = True

    def tell(self, told: object) -> None:
        pass


@pytest.fixture
def ctrl_c(monkeypatch: pytest.MonkeyPatch) -> None:
    def stopped_with_ctrl_c(server, sock: socket.socket) -> None:
        raise KeyboardInterrupt  # Uvicorn raises Ctrl+C again once the server has stopped

    monkeypatch.setattr(cli, "run_server", stopped_with_ctrl_c)


def test_ctrl_c_with_no_run(ctrl_c: None, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRunner(busy=False)
    monkeypatch.setattr(cli, "make_runner", lambda: fake)
    result = runner.invoke(cli.app, ["serve", "--no-browser"])
    assert result.exit_code == 0, result.output
    assert fake.loaded  # the reviews saved before came back
    assert result.output.rstrip().endswith("IceDepot stopped.")


def test_ctrl_c_lets_a_page_run_end_cleanly(ctrl_c: None, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRunner(busy=True)
    monkeypatch.setattr(cli, "make_runner", lambda: fake)
    result = runner.invoke(cli.app, ["serve", "--no-browser"])
    assert result.exit_code == 0, result.output
    assert fake.stopped
    assert fake.waits == 2
    assert "It stops after the current file" in result.output
    assert "Press Ctrl+C again to quit at once" in result.output
    assert "The archive run stopped." in result.output


def test_ctrl_c_while_a_folder_is_read(ctrl_c: None, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRunner(busy=True, writing=False)
    monkeypatch.setattr(cli, "make_runner", lambda: fake)
    result = runner.invoke(cli.app, ["serve", "--no-browser"])
    assert result.exit_code == 0, result.output
    assert fake.stopped
    assert "goes on with it the next time it starts" in result.output
    assert "bucket lock" not in result.output


def test_second_ctrl_c_quits_at_once(ctrl_c: None, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRunner(busy=True, interrupt_wait=True)
    monkeypatch.setattr(cli, "make_runner", lambda: fake)
    result = runner.invoke(cli.app, ["serve", "--no-browser"])
    assert result.exit_code == 0, result.output
    assert "Quit before the archive run ended" in result.output
    assert "within 15 minutes" in result.output
    assert "icedepot unlock" in result.output


def stopped_by_the_system(monkeypatch: pytest.MonkeyPatch, fake: _FakeRunner) -> str:
    def stopped(server, sock: socket.socket) -> None:
        raise cli.Terminated

    monkeypatch.setattr(cli, "run_server", stopped)
    monkeypatch.setattr(cli, "make_runner", lambda: fake)
    monkeypatch.setattr(cli, "RUN_WAIT_STEP_S", 0)
    result = runner.invoke(cli.app, ["serve", "--no-browser"])
    assert result.exit_code == 0, result.output
    assert fake.stopped
    assert result.output.rstrip().endswith("IceDepot stopped.")
    return result.output


def test_a_stop_by_the_system_ends_the_upload_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRunner(busy=True)
    assert "The archive run stopped." in stopped_by_the_system(monkeypatch, fake)
    assert not fake.gave_lock_back  # the run did it itself


def test_a_long_file_is_cut_short_and_the_lock_given_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli.service, "STOP_SECONDS", 0.01)
    fake = _FakeRunner(busy=True, ends=False)
    output = stopped_by_the_system(monkeypatch, fake)
    assert fake.gave_lock_back
    assert "Archive the same folder again to carry on" in output
    assert "The archive run stopped." not in output


def test_a_stop_by_the_system_after_ctrl_c(ctrl_c: None, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRunner(busy=True)

    def wait(timeout: float | None = None) -> bool:
        raise cli.Terminated

    fake.wait = wait  # type: ignore[method-assign]
    monkeypatch.setattr(cli, "make_runner", lambda: fake)
    assert runner.invoke(cli.app, ["serve", "--no-browser"]).exit_code == 0
    assert fake.gave_lock_back


def test_ctrl_c_during_a_catalog_sync(ctrl_c: None, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRunner(busy=True, uploads=False)
    monkeypatch.setattr(cli, "make_runner", lambda: fake)
    output = runner.invoke(cli.app, ["serve", "--no-browser"]).output
    assert "A catalog sync, an audit or a delete is still going" in output
    assert "rchive run" not in output

    fake = _FakeRunner(busy=True, uploads=False, interrupt_wait=True)
    monkeypatch.setattr(cli, "make_runner", lambda: fake)
    output = runner.invoke(cli.app, ["serve", "--no-browser"]).output
    assert "Quit before the catalog sync, the audit or the delete ended" in output


@pytest.mark.skipif(sys.platform == "win32", reason="Windows ends a program without a signal")
def test_sigterm_to_a_real_server(tmp_path: Path) -> None:
    """What launchd does: the program ends in order and empties its link file."""
    command = [sys.executable, "-m", "icedepot", "serve", "--background"]
    with subprocess.Popen(  # noqa: S603 - our own program
        [*command, "--data-dir", str(tmp_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    ) as server:
        link = tmp_path / service.LINK_FILE
        until = time.monotonic() + 60
        while time.monotonic() < until and not (link.is_file() and link.read_text().strip()):
            time.sleep(0.05)
        # Python asks the system for a name, and not every system knows this one.
        url = link.read_text().strip().replace("icedepot.localhost", "127.0.0.1")
        while time.monotonic() < until:  # until it answers, also with a refusal
            try:
                urllib.request.urlopen(url, timeout=5).close()  # noqa: S310 - our own
                break
            except urllib.error.HTTPError:
                break
            except OSError:
                time.sleep(0.05)
        assert time.monotonic() < until
        server.terminate()
        output, _ = server.communicate(timeout=60)
    assert server.returncode == 0, output
    assert output.rstrip().endswith("IceDepot stopped.")
    assert link.read_text().strip() == ""
