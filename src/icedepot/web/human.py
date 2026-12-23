# SPDX-License-Identifier: Apache-2.0
"""Dates and times as a person reads them, in this computer's time zone (specs/web-design).

The server runs on the person's own computer, so its time zone is theirs. The catalog and the
restore records keep UTC times as ISO text; pages never show that text.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, tzinfo

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def parse(value: object) -> datetime | None:
    """A moment from a datetime or ISO text; without an offset it is in UTC. None if neither."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return datetime.combine(value.date(), value.time(), UTC)
    return value


def _day_text(day: date, today: date) -> str:
    text = f"{DAYS[day.weekday()]} {day.day} {MONTHS[day.month - 1]}"
    return text if day.year == today.year else f"{text} {day.year}"


def _here(moment: datetime, zone: tzinfo | None) -> datetime | None:
    """``moment`` in this computer's time zone, or None when it is not a date there: a time
    near year 1 or 9999, which no real record has, can fall outside the calendar."""
    try:
        return moment.astimezone(zone)
    except (OverflowError, ValueError):
        return None


def _near_or_date(here: date, now: datetime | None, zone: tzinfo | None) -> str:
    today = (now or datetime.now(UTC)).astimezone(zone).date()
    names = {0: "today", 1: "tomorrow", -1: "yesterday"}
    return names.get((here - today).days) or _day_text(here, today)


def day(value: object, *, now: datetime | None = None, zone: tzinfo | None = None) -> str:
    """``today``, ``tomorrow``, ``yesterday``, ``Sat 26 Dec`` or ``Thu 2 Jul 2019``."""
    found = parse(value)
    here = _here(found, zone) if found is not None else None
    return "" if here is None else _near_or_date(here.date(), now, zone)


def local_day(value: object, *, now: datetime | None = None, zone: tzinfo | None = None) -> str:
    """Like ``day``, for a date that is already this computer's own (``2019-07-02``)."""
    if not isinstance(value, str):
        return ""
    try:
        here = date.fromisoformat(value)
    except ValueError:
        return ""
    return _near_or_date(here, now, zone)


def moment(value: object, *, now: datetime | None = None, zone: tzinfo | None = None) -> str:
    """``today, 21:35`` or ``Sat 26 Dec, 21:35``."""
    found = parse(value)
    here = _here(found, zone) if found is not None else None
    return "" if here is None else f"{_near_or_date(here.date(), now, zone)}, {here:%H:%M}"


def when(value: object, *, now: datetime | None = None, zone: tzinfo | None = None) -> str:
    """``moment`` as it goes on in a sentence: ``today, 21:35`` or ``on Sat 26 Dec, 21:35``."""
    text = moment(value, now=now, zone=zone)
    if not text:
        return "at an unknown time"
    return f"on {text}" if text.startswith(DAYS) else text


def ago(value: object, *, now: datetime | None = None, zone: tzinfo | None = None) -> str:
    """``just now``, ``5 min ago``, ``3 h ago``, then the day."""
    found = parse(value)
    if found is None:
        return ""
    minutes = int(((now or datetime.now(UTC)) - found).total_seconds() // 60)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 12 * 60:
        return f"{minutes // 60} h ago"
    return day(found, now=now, zone=zone)


def taken(value: object) -> str:
    """A capture date, as the camera wrote it: ``Thu 2 Jul 2019, 14:32``. No time zone is
    applied, since photos rarely say theirs."""
    if not isinstance(value, str):
        return ""
    try:
        found = datetime.fromisoformat(value)
    except ValueError:
        return ""
    text = f"{DAYS[found.weekday()]} {found.day} {MONTHS[found.month - 1]} {found.year}"
    return text if len(value) <= len("2019-07-02") else f"{text}, {found:%H:%M}"
