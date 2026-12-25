# SPDX-License-Identifier: Apache-2.0
"""`icedepot serve --background` and `icedepot service`: specs/background-service."""

import socket
from pathlib import Path

import pytest
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import service

runner = CliRunner()


@pytest.fixture
def on_mac(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    opened: list[str] = []
    monkeypatch.setattr(service, "supported", lambda platform="darwin": True)
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    return opened


def test_background_serve_saves_the_link_and_prints_no_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[str | None] = []

    def fake_run(server, socks: list[socket.socket]) -> None:
        seen.append(service.saved_link())

    monkeypatch.setattr(cli, "run_server", fake_run)
    result = runner.invoke(cli.app, ["serve", "--background"])
    assert result.exit_code == 0, result.output
    [link] = seen
    assert link is not None and "?token=" in link
    assert "token" not in result.output
    assert "running in the background" in result.output
    assert service.saved_link() is None  # cleared once the server stops


@pytest.mark.parametrize("command", ["install", "uninstall", "status", "open"])
def test_refused_on_other_systems(monkeypatch: pytest.MonkeyPatch, command: str) -> None:
    monkeypatch.setattr(service, "supported", lambda platform="linux": False)
    called: list[str] = []
    monkeypatch.setattr(service, "install", lambda: called.append("install"))
    result = runner.invoke(cli.app, ["service", command])
    assert result.exit_code == 1
    assert called == []


def test_install_and_uninstall(monkeypatch: pytest.MonkeyPatch, on_mac: list[str]) -> None:
    path = Path("/Users/someone/Library/LaunchAgents/icedepot.server.plist")
    monkeypatch.setattr(service, "install", lambda: path)
    result = runner.invoke(cli.app, ["service", "install"])
    assert result.exit_code == 0, result.output
    assert "at each login" in result.output

    service.save_link("http://127.0.0.1:1/?token=x")
    monkeypatch.setattr(service, "uninstall", lambda: True)
    result = runner.invoke(cli.app, ["service", "uninstall"])
    assert result.exit_code == 0, result.output
    assert "stopped and removed" in result.output
    assert service.saved_link() is None


def test_install_error(monkeypatch: pytest.MonkeyPatch, on_mac: list[str]) -> None:
    def refuse() -> Path:
        raise service.ServiceError("launchctl could not load it.")

    monkeypatch.setattr(service, "install", refuse)
    result = runner.invoke(cli.app, ["service", "install"])
    assert result.exit_code == 1


@pytest.mark.parametrize(
    ("state", "text"),
    [
        (service.Status(False, False), "not installed"),
        (service.Status(True, True), "installed and running"),
        (service.Status(True, False), "installed but not running"),
    ],
)
def test_status(
    monkeypatch: pytest.MonkeyPatch, on_mac: list[str], state: service.Status, text: str
) -> None:
    monkeypatch.setattr(service, "status", lambda: state)
    result = runner.invoke(cli.app, ["service", "status"])
    assert result.exit_code == 0, result.output
    assert text in result.output


def test_open(on_mac: list[str]) -> None:
    result = runner.invoke(cli.app, ["service", "open"])
    assert result.exit_code == 1
    assert on_mac == []
    service.save_link("http://127.0.0.1:1/?token=x")
    result = runner.invoke(cli.app, ["service", "open"])
    assert result.exit_code == 0, result.output
    assert on_mac == ["http://127.0.0.1:1/?token=x"]


def test_background_serve_takes_the_data_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[str | None] = []

    def fake_run(server, socks: list[socket.socket]) -> None:
        seen.append(service.saved_link())

    monkeypatch.setattr(cli, "run_server", fake_run)
    folder = tmp_path / "profile"
    result = runner.invoke(cli.app, ["serve", "--background", "--data-dir", str(folder)])
    assert result.exit_code == 0, result.output
    assert seen[0] is not None
    assert (folder / service.LINK_FILE).is_file()


def test_windows_install_names_the_task(monkeypatch: pytest.MonkeyPatch, on_mac: list[str]) -> None:
    monkeypatch.setattr(service, "install", lambda: service.TASK_NAME)
    result = runner.invoke(cli.app, ["service", "install"])
    assert result.exit_code == 0, result.output
    assert service.TASK_NAME in result.output
