# SPDX-License-Identifier: Apache-2.0
"""Keep-awake in the command line: specs/command-line. moto and temporary folders only."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import auth, awake, status
from tests import fakes
from tests.s3_checksums import ACCOUNT, REGION, emulate_checksums, make_bucket

runner = CliRunner()


@pytest.fixture(autouse=True)
def not_signed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """`icedepot report` signs in to sync first: by default these tests are signed out, so
    no test reaches AWS. A test that calls ready() is signed in to moto instead."""
    monkeypatch.setattr(status, "overview", fakes.overview())


KEPT_AWAKE = "Keeping this computer awake until this finishes."
NOT_AVAILABLE = "Note: IceDepot cannot keep this computer awake on this system."
HINT = "If it goes to sleep before this finishes, run the same command again."


def write(path: Path, content: bytes = b"x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


class Recorder:
    """A fake keep-awake that records when blocks start and end."""

    def __init__(self, result: awake.Awake) -> None:
        self.result = result
        self.events: list[str] = []
        self.inside = False

    @contextmanager
    def __call__(self) -> Iterator[awake.Awake]:
        self.events.append("start")
        self.inside = True
        try:
            yield self.result
        finally:
            self.inside = False
            self.events.append("end")


def use(monkeypatch: pytest.MonkeyPatch, result: awake.Awake) -> Recorder:
    recorder = Recorder(result)
    monkeypatch.setattr(awake, "keep_awake", recorder)
    return recorder


@pytest.fixture
def session() -> Iterator[boto3.Session]:
    with mock_aws():
        boto_session = boto3.Session(region_name=REGION)
        make_bucket(boto_session.client("s3"))
        emulate_checksums(boto_session)
        yield boto_session


def ready(monkeypatch: pytest.MonkeyPatch, session: boto3.Session) -> None:
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot")
    connection = auth.Connection(auth.SignIn.READY, REGION, identity, session=session)
    overview = status.Overview(connection, fakes.all_ok())
    monkeypatch.setattr(status, "overview", lambda: overview)


def test_archive_kept_awake_while_hashing_and_uploading_not_while_asking(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    recorder = use(monkeypatch, awake.Awake(awake.State.ON))
    real_confirm = cli._confirm

    def confirm(*args: Any, **kwargs: Any) -> bool:
        assert not recorder.inside, "kept awake while waiting for the answer"
        recorder.events.append("question")
        return real_confirm(*args, **kwargs)

    monkeypatch.setattr(cli, "_confirm", confirm)
    real_carry_out = cli.archive.carry_out

    def carry_out(*args: Any, **kwargs: Any) -> Any:
        assert recorder.inside, "not kept awake while uploading"
        return real_carry_out(*args, **kwargs)

    monkeypatch.setattr(cli.archive, "carry_out", carry_out)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    result = runner.invoke(cli.app, ["archive", str(folder)], input="y\n")
    assert result.exit_code == 0, result.output
    assert recorder.events == ["start", "end", "question", "start", "end"]
    assert result.output.count(KEPT_AWAKE) == 1
    assert "closing a laptop's lid can still put it to sleep" in result.output
    assert result.output.index(KEPT_AWAKE) < result.output.index("1 file hashed")


def test_archive_not_available_says_so_once_and_goes_on(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    # conftest makes every test act like a system without keep-awake.
    result = runner.invoke(cli.app, ["archive", str(folder), "--yes"])
    assert result.exit_code == 0, result.output
    assert result.output.count(NOT_AVAILABLE) == 1
    assert f"{NOT_AVAILABLE} {HINT}" in result.output
    assert "Archived and verified: 1 file, 3 bytes." in result.output


def test_archive_failure_is_always_printed_and_keeps_status_0(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    recorder = use(monkeypatch, awake.Awake(awake.State.FAILED, "caffeinate is missing"))
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    result = runner.invoke(cli.app, ["archive", str(folder), "--yes"])
    assert result.exit_code == 0, result.output
    assert recorder.events == ["start", "end", "start", "end"]
    line = "Note: IceDepot could not keep this computer awake: caffeinate is missing."
    assert result.output.count(line) == 2
    assert result.output.count(HINT) == 2


def test_archive_ctrl_c_ends_keep_awake(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    recorder = use(monkeypatch, awake.Awake(awake.State.ON))

    def stop(*_: Any, **__: Any) -> Any:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.scanner, "hash_files", stop)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    result = runner.invoke(cli.app, ["archive", str(folder), "--yes"])
    assert result.exit_code != 0
    assert recorder.events == ["start", "end"]


def test_dry_run_and_scan_hash_are_kept_awake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorder = use(monkeypatch, awake.Awake(awake.State.ON))
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    dry = runner.invoke(cli.app, ["archive", str(folder), "--dry-run"])
    assert dry.exit_code == 0, dry.output
    assert KEPT_AWAKE in dry.output
    assert recorder.events == ["start", "end"]
    scan = runner.invoke(cli.app, ["scan", str(folder), "--hash"])
    assert scan.exit_code == 0, scan.output
    assert KEPT_AWAKE in scan.output
    assert recorder.events == ["start", "end", "start", "end"]


def test_quick_commands_do_not_keep_awake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = use(monkeypatch, awake.Awake(awake.State.ON))
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    scan = runner.invoke(cli.app, ["scan", str(folder)])
    assert scan.exit_code == 0, scan.output
    runner.invoke(cli.app, ["report", str(folder)])
    assert recorder.events == []
    assert KEPT_AWAKE not in scan.output


def test_rebuild_is_kept_awake(session: boto3.Session, monkeypatch: pytest.MonkeyPatch) -> None:
    ready(monkeypatch, session)
    recorder = use(monkeypatch, awake.Awake(awake.State.ON))
    result = runner.invoke(cli.app, ["rebuild-catalog", "--yes"])
    assert KEPT_AWAKE in result.output, result.output
    assert recorder.events == ["start", "end"]
