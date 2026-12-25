# SPDX-License-Identifier: Apache-2.0
"""Keep-awake: specs/keep-awake. Fake processes and a fake Windows call, except one real check
on macOS and one on Windows."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from icedepot.core import awake
from icedepot.core.awake import keep_awake  # the real one: conftest replaces awake.keep_awake


class FakeProcess:
    """Behaves like a running ``caffeinate``."""

    def __init__(self, ends_on_terminate: bool = True) -> None:
        self.returncode: int | None = None
        self.ends_on_terminate = ends_on_terminate
        self.calls: list[str] = []

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.calls.append("terminate")
        if self.ends_on_terminate:
            self.returncode = -15

    def kill(self) -> None:
        self.calls.append("kill")
        self.returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        self.calls.append(f"wait {timeout}")
        if self.returncode is None:
            raise subprocess.TimeoutExpired("caffeinate", timeout or 0)
        return self.returncode


class Starter:
    def __init__(self, process: FakeProcess | None = None, error: OSError | None = None) -> None:
        self.process = process or FakeProcess()
        self.error = error
        self.commands: list[list[str]] = []

    def __call__(self, command: list[str]) -> FakeProcess:
        self.commands.append(command)
        if self.error is not None:
            raise self.error
        return self.process


def test_macos_runs_caffeinate_for_the_block() -> None:
    start = Starter()
    with keep_awake("darwin", start=start) as result:
        assert result == awake.Awake(awake.State.ON)
        assert start.process.poll() is None
    assert start.commands == [["/usr/bin/caffeinate", "-i", "-m", "-w", str(os.getpid())]]
    assert start.process.calls == ["terminate", "wait 5.0"]
    assert start.process.poll() is not None


def test_macos_stops_caffeinate_when_the_block_raises() -> None:
    start = Starter()
    with pytest.raises(KeyboardInterrupt), keep_awake("darwin", start=start):
        raise KeyboardInterrupt
    assert start.process.poll() is not None


def test_macos_error_passes_on_unchanged() -> None:
    start = Starter()
    error = ValueError("from the work")
    with pytest.raises(ValueError) as raised, keep_awake("darwin", start=start):
        raise error
    assert raised.value is error


def test_macos_kills_caffeinate_that_does_not_end() -> None:
    start = Starter(FakeProcess(ends_on_terminate=False))
    with keep_awake("darwin", start=start):
        pass
    assert start.process.calls == ["terminate", "wait 5.0", "kill", "wait 5.0"]


def test_macos_caffeinate_already_gone() -> None:
    start = Starter()
    with keep_awake("darwin", start=start):
        start.process.returncode = 0
    assert start.process.calls == []


def test_macos_stop_never_raises() -> None:
    class Broken(FakeProcess):
        def terminate(self) -> None:
            raise OSError("no such process")

    start = Starter(Broken())
    with keep_awake("darwin", start=start):
        pass


def test_macos_caffeinate_missing_still_runs_the_block() -> None:
    start = Starter(error=FileNotFoundError(2, "No such file or directory"))
    ran = False
    with keep_awake("darwin", start=start) as result:
        ran = True
    assert ran
    assert result.state is awake.State.FAILED
    assert result.detail == "caffeinate could not be started: No such file or directory"


class WindowsCalls:
    def __init__(self, answer: int = 0x80000000, error: OSError | None = None) -> None:
        self.answer = answer
        self.error = error
        self.flags: list[int] = []

    def __call__(self, flags: int) -> int:
        self.flags.append(flags)
        if self.error is not None:
            raise self.error
        return self.answer


def test_windows_sets_and_clears_the_state() -> None:
    calls = WindowsCalls()
    with keep_awake("win32", set_state=calls) as result:
        assert result.state is awake.State.ON
        assert calls.flags == [0x80000001]
    assert calls.flags == [0x80000001, 0x80000000]


def test_windows_clears_the_state_when_the_block_raises() -> None:
    calls = WindowsCalls()
    with pytest.raises(KeyboardInterrupt), keep_awake("win32", set_state=calls):
        raise KeyboardInterrupt
    assert calls.flags[-1] == awake.ES_CONTINUOUS


def test_a_block_inside_another_changes_nothing() -> None:
    start = Starter()
    with keep_awake("darwin", start=start):
        with keep_awake("darwin", start=start) as inner:
            assert inner == awake.Awake(awake.State.ON)
        assert start.process.returncode is None  # the outer block still holds
    assert len(start.commands) == 1
    assert start.process.returncode is not None
    with keep_awake("darwin", start=start):  # and the next one starts anew
        assert len(start.commands) == 2


def test_windows_state_holds_until_the_outer_block_ends() -> None:
    calls = WindowsCalls()
    with keep_awake("win32", set_state=calls):
        with pytest.raises(ValueError), keep_awake("win32", set_state=calls):
            raise ValueError
        assert len(calls.flags) == 1
    assert len(calls.flags) == 2


def test_a_block_inside_a_failed_one_says_why() -> None:
    start = Starter(error=FileNotFoundError(2, "No such file or directory"))
    with keep_awake("darwin", start=start), keep_awake("darwin", start=start) as inner:
        assert inner.state is awake.State.FAILED and "could not be started" in inner.detail
    assert len(start.commands) == 1


def test_blocks_of_two_threads_are_apart() -> None:
    first, second = Starter(), Starter()

    def other() -> None:
        with keep_awake("darwin", start=second):
            pass

    with keep_awake("darwin", start=first):
        thread = threading.Thread(target=other)
        thread.start()
        thread.join()
        assert first.process.returncode is None
    assert len(second.commands) == 1


def test_windows_refused() -> None:
    calls = WindowsCalls(answer=0)
    with keep_awake("win32", set_state=calls) as result:
        assert result.state is awake.State.FAILED
        assert "returned 0" in result.detail
    assert calls.flags == [0x80000001]


def test_windows_call_error() -> None:
    calls = WindowsCalls(error=OSError("not here"))
    with keep_awake("win32", set_state=calls) as result:
        assert result.state is awake.State.FAILED
        assert "not here" in result.detail


def test_windows_clear_error_is_ignored() -> None:
    class ClearFails(WindowsCalls):
        def __call__(self, flags: int) -> int:
            if flags == awake.ES_CONTINUOUS:
                raise OSError("gone")
            return super().__call__(flags)

    with keep_awake("win32", set_state=ClearFails()) as result:
        assert result.state is awake.State.ON


def test_execution_state_call_off_windows_reports_failure() -> None:
    if sys.platform == "win32":
        pytest.skip("off Windows only")
    assert awake._set_execution_state(awake.ES_CONTINUOUS) == 0


@pytest.mark.parametrize("system", ["linux", "freebsd14", "test-system"])
def test_other_systems_are_not_available(system: str) -> None:
    def no_start(command: list[str]) -> FakeProcess:
        raise AssertionError("nothing should be started")

    def no_call(flags: int) -> int:
        raise AssertionError("nothing should be called")

    with keep_awake(system, start=no_start, set_state=no_call) as result:
        assert result == awake.Awake(awake.State.NOT_AVAILABLE)


@pytest.mark.skipif(sys.platform != "darwin", reason="real caffeinate: macOS only")
def test_real_caffeinate_on_macos() -> None:
    started: list[awake.Process] = []

    def start(command: list[str]) -> awake.Process:
        process = awake._start_process(command)
        started.append(process)
        return process

    with keep_awake(start=start) as result:
        assert result.state is awake.State.ON
        assert started[0].poll() is None
    assert started[0].poll() is not None


@pytest.mark.skipif(sys.platform != "win32", reason="real SetThreadExecutionState: Windows only")
def test_real_execution_state_on_windows() -> None:
    with keep_awake() as result:
        assert result.state is awake.State.ON


# --- While something comes in small pieces --------------------------------------------


def test_awake_until_some_time_after_the_last_use() -> None:
    held: list[str] = []
    released = threading.Event()

    @contextmanager
    def keep() -> Iterator[awake.Awake]:
        held.append("on")
        yield awake.Awake(awake.State.NOT_AVAILABLE)
        held.append("off")
        released.set()

    used = awake.WhileUsed(0.2, keep)
    for _ in range(5):
        used()
        time.sleep(0.05)
    assert held == ["on"]  # one block for all of them
    assert released.wait(5)
    released.clear()
    used()
    assert released.wait(5)
    assert held == ["on", "off", "on", "off"]
