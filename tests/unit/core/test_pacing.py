# SPDX-License-Identifier: Apache-2.0
"""Pause, resume and the speed limit: specs/archive-upload. A fake clock, no real sleep."""

from __future__ import annotations

import io
import threading
import time

import pytest

from icedepot.core import pacing


class Clock:
    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_no_limit_never_sleeps() -> None:
    clock = Clock()
    pacer = pacing.Pacer(clock=clock, sleep=clock.sleep)
    pacer.spend(10_000_000)
    assert clock.slept == []


def test_limit_holds_the_average_rate() -> None:
    clock = Clock()
    pacer = pacing.Pacer(8, clock=clock, sleep=clock.sleep)  # 8 Mbit/s = 1 MB/s
    for _ in range(10):
        pacer.spend(1_000_000)
    # The first megabyte goes at once; the other nine wait one second each.
    assert clock.now - 100 == pytest.approx(9.0)


def test_idle_time_is_not_saved_for_a_burst() -> None:
    clock = Clock()
    pacer = pacing.Pacer(8, clock=clock, sleep=clock.sleep)
    pacer.spend(1_000_000)
    clock.now += 60
    pacer.spend(1_000_000)
    pacer.spend(1_000_000)
    assert clock.slept == [pytest.approx(1.0)]


def test_new_limit_applies_to_the_next_block() -> None:
    clock = Clock()
    pacer = pacing.Pacer(8, clock=clock, sleep=clock.sleep)
    pacer.spend(1_000_000)
    pacer.set_mbit(None)
    pacer.spend(50_000_000)
    assert clock.slept == []
    pacer.set_mbit(80)
    pacer.spend(10_000_000)
    pacer.spend(1)
    assert clock.slept == [pytest.approx(1.0)]
    assert pacer.mbit == 80


@pytest.mark.parametrize("value", [0, 0.05, 10_001, float("nan"), -1])
def test_out_of_range(value: float) -> None:
    with pytest.raises(ValueError, match=r"0\.1 to 10,000"):
        pacing.Pacer(value)
    with pytest.raises(ValueError, match=r"0\.1 to 10,000"):
        pacing.Pacer().set_mbit(value)


@pytest.mark.parametrize(
    ("text", "expected"), [("", None), ("  ", None), ("5", 5.0), ("2,5", 2.5), (" 0.1 ", 0.1)]
)
def test_parse(text: str, expected: float | None) -> None:
    assert pacing.parse_mbit(text) == expected


@pytest.mark.parametrize("text", ["fast", "0", "1e9", "nan"])
def test_parse_refuses(text: str) -> None:
    with pytest.raises(ValueError, match=r"Mbit/s from 0\.1 to 10,000"):
        pacing.parse_mbit(text)


def test_format() -> None:
    assert pacing.format_mbit(10.0) == "10 Mbit/s"
    assert pacing.format_mbit(2.5) == "2.5 Mbit/s"


def test_wait_blocks_while_paused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pacing, "POLL_SECONDS", 0.01)
    pacer = pacing.Pacer()
    pacer.wait()  # running: returns at once
    pacer.pause()
    assert pacer.paused
    done = threading.Event()

    def waiter() -> None:
        pacer.wait()
        done.set()

    thread = threading.Thread(target=waiter, daemon=True)
    thread.start()
    time.sleep(0.05)
    assert not done.is_set()
    pacer.resume()
    assert done.wait(2)
    assert not pacer.paused


def test_paced_body_reads_in_blocks_and_rewinds() -> None:
    clock = Clock()
    pacer = pacing.Pacer(8, clock=clock, sleep=clock.sleep)
    data = bytes(range(256)) * 1000  # 256,000 bytes
    body = pacing.PacedBody(data, pacer)
    assert len(body) == len(data)
    assert body.seekable()
    first = body.read(1_000_000)
    assert len(first) == pacing.BLOCK
    assert body.tell() == pacing.BLOCK
    assert first + body.read() == data
    # Each block waits for the ones before it: four blocks, three waits of one block each.
    assert clock.now - 100 == pytest.approx(3 * pacing.BLOCK / 1_000_000)
    body.seek(0)
    buffer = bytearray(10)
    assert body.readinto(memoryview(buffer)) == 10
    assert bytes(buffer) == data[:10]
    body.seek(0, io.SEEK_END)
    assert body.read(5) == b""


def test_sent_counts_what_requests_read() -> None:
    pacer = pacing.Pacer()
    assert pacer.sent == 0
    pacer.spend(10)
    pacer.spend(5)
    pacer.spend(-1)
    assert pacer.sent == 15
