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
    ],
)
def test_moment(value: object, expected: str) -> None:
    assert human.moment(value, now=NOW, zone=ZONE) == expected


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
