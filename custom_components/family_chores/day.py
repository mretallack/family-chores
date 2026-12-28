"""Day and local time helpers."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from homeassistant.util import dt as dt_util


def local_now() -> datetime:
    """Return now in HA's local timezone."""
    return dt_util.now()


def as_local(value: datetime) -> datetime:
    """Convert a datetime to HA's local timezone."""
    return dt_util.as_local(value)


def local_day(value: datetime | None = None) -> date:
    """Return the local calendar day for a moment."""
    moment = as_local(value) if value is not None else local_now()
    return moment.date()


def day_str(value: datetime | None = None) -> str:
    """Return the local calendar day as YYYY-MM-DD."""
    return local_day(value).isoformat()


def parse_date(value: str | date) -> date:
    """Parse a YYYY-MM-DD date or pass a date through."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    return date.fromisoformat(str(value))


def start_of_day(day: date) -> datetime:
    """Return midnight at the start of a local day."""
    return dt_util.start_of_local_day(day)


def end_of_day(day: date) -> datetime:
    """Return the last second of a local day."""
    return start_of_day(day + timedelta(days=1)) - timedelta(seconds=1)


def at_local_time(day: date, hhmm: str) -> datetime:
    """Combine a local date and HH:MM time into an aware datetime."""
    hours, minutes = (int(part) for part in hhmm.split(":"))
    return datetime.combine(day, time(hours, minutes), tzinfo=start_of_day(day).tzinfo)


def parse_datetime(value: str) -> datetime:
    """Parse an ISO datetime into local time."""
    parsed = dt_util.parse_datetime(value)
    if parsed is None:
        raise ValueError(f"Invalid datetime: {value}")
    return as_local(parsed)


def iso(moment: datetime) -> str:
    """Return an ISO string for a moment."""
    return as_local(moment).isoformat()


def split_by_day(start: datetime, end: datetime) -> list[tuple[str, datetime, datetime, int]]:
    """Split a time span at local midnight into whole-minute day segments."""
    if end <= start:
        return []
    start = as_local(start)
    end = as_local(end)
    segments: list[tuple[str, datetime, datetime, int]] = []
    cursor = start
    while cursor < end:
        next_midnight = start_of_day(cursor.date() + timedelta(days=1))
        segment_end = min(end, next_midnight)
        minutes = int((segment_end - cursor).total_seconds() // 60)
        if minutes > 0:
            segments.append((cursor.date().isoformat(), cursor, segment_end, minutes))
        cursor = segment_end
    return segments
