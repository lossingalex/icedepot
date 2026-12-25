# SPDX-License-Identifier: Apache-2.0
"""Keep the computer from going to sleep on its own while long work runs.

macOS runs the system's ``caffeinate``; Windows calls ``SetThreadExecutionState``. Other
systems are not supported yet. Only idle sleep is prevented: the screen can still turn off,
and closing a laptop's lid can still put it to sleep. Keep-awake never stops the work: when it
cannot be turned on, the block runs anyway and the caller is told why.

A block inside another one of the same thread changes nothing: it gives the result of the outer
one, which holds until it ends itself. So a queue can keep the computer awake over all its work,
also between two pieces that ask for it on their own. On Windows the setting belongs to the
calling thread, so enter the block in the thread that does the work.
"""

import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

MACOS = "darwin"
WINDOWS = "win32"

CAFFEINATE = "/usr/bin/caffeinate"
STOP_TIMEOUT = 5.0

# SetThreadExecutionState flags (winbase.h).
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


class State(StrEnum):
    ON = "on"
    NOT_AVAILABLE = "not-available"
    FAILED = "failed"


@dataclass(frozen=True)
class Awake:
    """What keep-awake did. ``detail`` gives the reason when it failed."""

    state: State
    detail: str = ""


class Process(Protocol):
    """The part of ``subprocess.Popen`` that keep-awake uses."""

    def poll(self) -> int | None: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...

    def wait(self, timeout: float | None = None) -> int: ...


class _Held(threading.local):
    """What the block this thread is in did, None outside of any block."""

    result: Awake | None = None


_held = _Held()

StartProcess = Callable[[list[str]], Process]
SetExecutionState = Callable[[int], int]


def _start_process(command: list[str]) -> Process:
    return subprocess.Popen(  # noqa: S603 - fixed arguments, no shell
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


def _set_execution_state(flags: int) -> int:
    """Call Windows' SetThreadExecutionState. Returns 0 on failure, as Windows does."""
    if sys.platform == "win32":  # a literal, so type checkers on other systems skip it
        import ctypes

        kernel32 = ctypes.windll.kernel32
        kernel32.SetThreadExecutionState.restype = ctypes.c_uint
        kernel32.SetThreadExecutionState.argtypes = [ctypes.c_uint]
        return int(kernel32.SetThreadExecutionState(flags))
    return 0


def _stop(process: Process) -> None:
    """Stop ``caffeinate``. Never raises."""
    try:
        if process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=STOP_TIMEOUT)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=STOP_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        # caffeinate -w still ends by itself when IceDepot's process ends.
        pass


@contextmanager
def _macos(start: StartProcess) -> Iterator[Awake]:
    command = [CAFFEINATE, "-i", "-m", "-w", str(os.getpid())]
    process: Process | None = None
    failure = ""
    try:
        process = start(command)
    except OSError as error:
        failure = f"caffeinate could not be started: {error.strerror or error}"
    if process is None:
        yield Awake(State.FAILED, failure)
        return
    try:
        yield Awake(State.ON)
    finally:
        _stop(process)


@contextmanager
def _windows(set_state: SetExecutionState) -> Iterator[Awake]:
    reason = "SetThreadExecutionState returned 0"
    try:
        previous = set_state(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
    except OSError as error:
        previous = 0
        reason = str(error)
    if previous == 0:
        yield Awake(State.FAILED, f"Windows refused the request ({reason})")
        return
    try:
        yield Awake(State.ON)
    finally:
        # If this fails, the setting still ends with the thread.
        with suppress(OSError):
            set_state(ES_CONTINUOUS)


@contextmanager
def keep_awake(
    system: str = sys.platform,
    *,
    start: StartProcess = _start_process,
    set_state: SetExecutionState = _set_execution_state,
) -> Iterator[Awake]:
    """Keep the computer awake while the ``with`` block runs, then let it sleep again.

    Yields what happened. Never raises for keep-awake itself; errors from the block are
    passed on unchanged after keep-awake has ended. ``system`` is ``sys.platform``.
    """
    if _held.result is not None:
        yield _held.result
        return
    with _turned_on(system, start, set_state) as result:
        _held.result = result
        try:
            yield result
        finally:
            _held.result = None


@contextmanager
def _turned_on(system: str, start: StartProcess, set_state: SetExecutionState) -> Iterator[Awake]:
    if system == MACOS:
        with _macos(start) as awake:
            yield awake
    elif system == WINDOWS:
        with _windows(set_state) as awake:
            yield awake
    else:
        yield Awake(State.NOT_AVAILABLE)


class WhileUsed:
    """Keep the computer awake while something comes in small pieces: from each call until
    ``seconds`` after the last one. A call returns at once; a thread of its own holds the block."""

    def __init__(
        self,
        seconds: float = 120.0,
        keep: Callable[[], AbstractContextManager[Awake]] = keep_awake,
    ) -> None:
        self._seconds = seconds
        self._keep = keep
        self._guard = threading.Lock()
        self._until = 0.0
        self._held = False

    def __call__(self) -> None:
        with self._guard:
            self._until = time.monotonic() + self._seconds
            if self._held:
                return
            self._held = True
        threading.Thread(target=self._hold, name="icedepot-awake", daemon=True).start()

    def _hold(self) -> None:
        with self._keep():
            while True:
                with self._guard:
                    left = self._until - time.monotonic()
                    if left <= 0:
                        self._held = False
                        return
                time.sleep(left)
