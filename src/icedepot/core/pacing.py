# SPDX-License-Identifier: Apache-2.0
"""Pause, resume and a speed limit for archive uploads (SPEC 4.1, v0.5).

A ``Pacer`` is shared by the thread that uploads and the one that controls the run (the
page or the terminal). ``wait`` blocks while the run is paused; the upload calls it only
between requests, so no request is left half sent. ``spend`` holds the average rate of the
bytes sent under the limit; ``PacedBody`` calls it for each small block an HTTP request reads.
"""

from __future__ import annotations

import io
import threading
import time
from collections.abc import Callable

MIN_MBIT = 0.1
MAX_MBIT = 10_000.0
# Bytes read from a paced body at a time, at most. Small enough to pace smoothly.
BLOCK = 64 * 1024
# How often a paused wait wakes, so Ctrl+C is seen on every platform.
POLL_SECONDS = 0.5

RANGE_TEXT = "a number of Mbit/s from 0.1 to 10,000"


def check_mbit(value: float) -> float:
    """The limit in Mbit/s, or ValueError when it is out of range or not a number."""
    if not MIN_MBIT <= value <= MAX_MBIT:  # also refuses NaN
        raise ValueError(f"The speed limit must be {RANGE_TEXT}.")
    return value


def parse_mbit(text: str) -> float | None:
    """A limit typed in a form: empty means no limit. ValueError when it is not valid."""
    text = text.strip().replace(",", ".")
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f"The speed limit must be {RANGE_TEXT}.") from None
    return check_mbit(value)


def format_mbit(value: float) -> str:
    return f"{value:g} Mbit/s"


class Pacer:
    """Pause state and speed limit of one run. Thread-safe."""

    def __init__(
        self,
        mbit: float | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._lock = threading.Lock()
        self._running = threading.Event()
        self._running.set()
        self._clock = clock
        self._sleep = sleep
        self._mbit = None if mbit is None else check_mbit(mbit)
        self._sent = 0
        # When the bytes already counted have all gone out at the limit.
        self._free_at = clock()

    @property
    def paused(self) -> bool:
        return not self._running.is_set()

    @property
    def sent(self) -> int:
        """Bytes read by requests so far, for progress inside a large file. Bytes sent again
        after a network error count again."""
        with self._lock:
            return self._sent

    @property
    def mbit(self) -> float | None:
        with self._lock:
            return self._mbit

    def set_mbit(self, mbit: float | None) -> None:
        """Change the limit (None: no limit). It applies from the next block."""
        checked = None if mbit is None else check_mbit(mbit)
        with self._lock:
            self._mbit = checked
            self._free_at = self._clock()

    def pause(self) -> None:
        self._running.clear()

    def resume(self) -> None:
        self._running.set()

    def wait(self) -> None:
        """Return at once when running; while paused, block until resumed."""
        while not self._running.wait(POLL_SECONDS):
            pass

    def spend(self, size: int) -> None:
        """Count ``size`` bytes about to be sent, sleeping first when over the limit."""
        with self._lock:
            self._sent += max(size, 0)
            if self._mbit is None or size <= 0:
                return
            now = self._clock()
            start = max(self._free_at, now)
            self._free_at = start + size * 8 / (self._mbit * 1_000_000)
            delay = start - now
        if delay > 0:
            self._sleep(delay)


class PacedBody(io.RawIOBase):
    """The bytes of one request, read in small blocks at the pacer's limit.

    Seekable with a length, so the AWS client can size the request and send it again
    after a network error.
    """

    def __init__(self, data: bytes, pacer: Pacer) -> None:
        super().__init__()
        self._data = io.BytesIO(data)
        self._size = len(data)
        self._pacer = pacer

    def __len__(self) -> int:
        return self._size

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        return self._data.seek(offset, whence)

    def tell(self) -> int:
        return self._data.tell()

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            return self.readall()
        left = self._size - self._data.tell()
        size = min(size, BLOCK)
        block = self._data.read(min(size, max(left, 0)))
        self._pacer.spend(len(block))
        return block

    def readinto(self, buffer: memoryview) -> int:  # type: ignore[override]
        block = self.read(len(buffer))
        buffer[: len(block)] = block
        return len(block)

    def readall(self) -> bytes:
        parts = []
        while block := self.read(BLOCK):
            parts.append(block)
        return b"".join(parts)
