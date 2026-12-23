# SPDX-License-Identifier: Apache-2.0
"""Dates in words: specs/web-design."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from icedepot.web import human

ZONE = timezone(timedelta(hours=7))
NOW = datetime(2026, 12, 22, 14, 30, tzinfo=UTC)  # 21:30 in ZONE


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-12-22T14:00:00+00:00", "today, 21:00"),
        ("2026-12-22T18:00:00+00:00", "tomorrow, 01:00"),
        ("2026-12-21T16:00:00", "yesterday, 23:00"),
        ("2026-12-26T02:00:00Z", "Sat 26 Dec, 09:00"),
        (datetime(2025, 7, 2, 3, 4, tzinfo=UTC), "Wed 2 Jul 2025, 10:04"),
        ("soon", ""),
        (None, ""),
        # Outside the calendar once in the time zone: no page may fail on it.
        ("9999-12-31T23:00:00+00:00", ""),
        ("9999-12-31T23:00:00", ""),
    ],
)
def test_moment(value: object, expected: str) -> None:
    assert human.moment(value, now=NOW, zone=ZONE) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-12-22T14:00:00Z", "today, 21:00"),
        ("2026-12-21T16:00:00Z", "yesterday, 23:00"),
        ("2026-12-26T02:00:00Z", "on Sat 26 Dec, 09:00"),
        ("soon", "at an unknown time"),
    ],
)
def test_when(value: object, expected: str) -> None:
    assert human.when(value, now=NOW, zone=ZONE) == expected


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [
        (0, "just now"),
        (5, "5 min ago"),
        (185, "3 h ago"),
        (24 * 60, "yesterday"),
        (4 * 24 * 60, "Fri 18 Dec"),
    ],
)
def test_ago(minutes: int, expected: str) -> None:
    assert human.ago(NOW - timedelta(minutes=minutes), now=NOW, zone=ZONE) == expected
    assert human.ago("never") == ""


def test_taken_is_what_the_camera_wrote() -> None:
    assert human.taken("2019-07-02T14:32:00") == "Tue 2 Jul 2019, 14:32"
    assert human.taken("2019-07-02") == "Tue 2 Jul 2019"
    assert human.taken("2019-07-02T14:32:00+07:00") == "Tue 2 Jul 2019, 14:32"
    assert human.taken("last summer") == human.taken(None) == ""


def test_a_time_before_the_calendar() -> None:
    west = timezone(timedelta(hours=-5))
    first = "0001-01-01T00:00:00+00:00"
    assert human.day(first, now=NOW, zone=west) == human.moment(first, now=NOW, zone=west) == ""
    assert human.ago(first, now=NOW, zone=west) == ""


@pytest.mark.parametrize("hours", [-11, 0, 7, 14])
def test_a_local_day_is_shown_as_written(hours: int) -> None:
    zone = timezone(timedelta(hours=hours))
    assert human.local_day("2019-07-02", now=NOW, zone=zone) == "Tue 2 Jul 2019"
    today = NOW.astimezone(zone).date()
    assert human.local_day(today.isoformat(), now=NOW, zone=zone) == "today"
    assert human.local_day("", now=NOW) == human.local_day(None) == ""
