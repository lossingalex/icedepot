# SPDX-License-Identifier: Apache-2.0
"""The `icedepot` command: specs/command-line. The server and the browser are fakes."""

import socket
from importlib.metadata import version

import pytest
from typer.testing import CliRunner

from icedepot.cli import main as cli

runner = CliRunner()


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch) -> dict[str, list]:
    calls: dict[str, list] = {"run": [], "browser": []}

    def fake_run(server, sock: socket.socket) -> None:
        calls["run"].append((server, sock.getsockname()))
        server.started = True  # what Uvicorn does once it listens

    monkeypatch.setattr(cli, "run_server", fake_run)
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: calls["browser"].append(url))
    return calls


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
    assert f"http://127.0.0.1:{port}/?token=" in result.output
    wait_for_browser_thread()
    assert fakes["browser"] == []


@pytest.mark.parametrize("args", [[], ["serve"]])
def test_plain_start_opens_the_browser(fakes: dict[str, list], args: list[str]) -> None:
    result = runner.invoke(cli.app, args)
    assert result.exit_code == 0, result.output
    wait_for_browser_thread()
    [url] = fakes["browser"]
    assert url.startswith("http://127.0.0.1:")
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


def test_no_host_option() -> None:
    result = runner.invoke(cli.app, ["serve", "--host", "0.0.0.0"])  # noqa: S104 (must be refused)
    assert result.exit_code != 0


def test_server_settings_are_quiet() -> None:
    from icedepot.web.settings import ServerSettings

    server = cli.make_server(ServerSettings(port=1))
    assert server.config.access_log is False
    assert server.config.server_header is False


class _FakeRunner:
    """A page run still going when the server stops."""

    def __init__(self, busy: bool, interrupt_wait: bool = False, writing: bool = True) -> None:
        self.busy = busy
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
        return self.waits > 1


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
