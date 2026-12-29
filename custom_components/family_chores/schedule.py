"""Chore scheduling, deadlines and missed-day rules."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from .const import (
    REPEAT_DAILY,
    REPEAT_ONCE,
    REPEAT_TEMPLATE,
    REPEAT_WEEKDAYS,
    STATUS_APPROVED,
    STATUS_PENDING,
)
from .day import at_local_time, end_of_day, local_day, parse_date


def chore_deadline(chore: dict[str, Any], day: date) -> datetime | None:
    """Return the deadline for a chore on a given local day, if any."""
    repeat = chore.get("repeat", REPEAT_ONCE)
    if repeat == REPEAT_TEMPLATE:
        return None
    due_time = chore.get("due_time") or None
    due_date = chore.get("due_date") or None

    if repeat == REPEAT_ONCE and due_date:
        base_day = parse_date(due_date)
    else:
        base_day = day

    if due_time:
        return at_local_time(base_day, due_time)
    if repeat == REPEAT_ONCE and due_date:
        return end_of_day(base_day)
    return None


def chore_scheduled_on(chore: dict[str, Any], day: date) -> bool:
    """Return True if the chore belongs on the list for a local day."""
    if chore.get("archived") or not chore.get("active", True):
        return False
    repeat = chore.get("repeat", REPEAT_ONCE)
    if repeat == REPEAT_ONCE:
        return True
    if repeat == REPEAT_DAILY:
        return True
    if repeat == REPEAT_TEMPLATE:
        return True
    if repeat == REPEAT_WEEKDAYS:
        return day.weekday() in (chore.get("weekdays") or [])
    return False


def has_approved_submission(data: dict[str, Any], chore_id: str) -> bool:
    """Return True if the chore has ever been approved."""
    return any(
        sub.get("chore_id") == chore_id and sub.get("status") == STATUS_APPROVED
        for sub in data.get("submissions", {}).values()
    )


def pending_for_chore(data: dict[str, Any], chore_id: str) -> dict[str, Any] | None:
    """Return the pending submission for a chore, if any."""
    for sub in data.get("submissions", {}).values():
        if sub.get("chore_id") == chore_id and sub.get("status") == STATUS_PENDING:
            return sub
    return None


def submission_for_day(
    data: dict[str, Any], chore_id: str, day: str, status: str | None = None
) -> dict[str, Any] | None:
    """Return the most recent submission for a chore on a local day."""
    matches = [
        sub
        for sub in data.get("submissions", {}).values()
        if sub.get("chore_id") == chore_id
        and (sub.get("snapshot") or {}).get("day") == day
        and (status is None or sub.get("status") == status)
    ]
    if not matches:
        return None
    return max(matches, key=lambda sub: sub.get("created_at", ""))


def chore_approved_for_day(data: dict[str, Any], chore_id: str, day: str) -> bool:
    """Return True if the chore was approved for that local day."""
    return submission_for_day(data, chore_id, day, STATUS_APPROVED) is not None


def is_visible_on_child_page(
    data: dict[str, Any], chore: dict[str, Any], day: date, now: datetime
) -> bool:
    """Return True if a chore should appear on the child's page today."""
    if not chore_scheduled_on(chore, day):
        return False
    if chore.get("repeat", REPEAT_ONCE) == REPEAT_TEMPLATE:
        return True
    day_s = day.isoformat()
    if chore.get("repeat", REPEAT_ONCE) == REPEAT_ONCE:
        if has_approved_submission(data, chore["id"]):
            return False
    elif chore_approved_for_day(data, chore["id"], day_s):
        return False

    deadline = chore_deadline(chore, day)
    if deadline and chore.get("hide_after_due") and now > deadline:
        return False
    return True


def is_missed_one_off(data: dict[str, Any], chore: dict[str, Any], today: date) -> bool:
    """Return True if a one-off chore's due date passed unapproved on time."""
    if chore.get("repeat", REPEAT_ONCE) != REPEAT_ONCE:
        return False
    due_date = chore.get("due_date")
    if not due_date:
        return False
    if parse_date(due_date) >= today:
        return False
    due_day = parse_date(due_date).isoformat()
    return not any(
        sub.get("chore_id") == chore["id"]
        and sub.get("status") == STATUS_APPROVED
        and (sub.get("snapshot") or {}).get("day", "9999") <= due_day
        for sub in data.get("submissions", {}).values()
    )


def scheduled_days_between(chore: dict[str, Any], start: date, end: date) -> list[date]:
    """List days in [start, end] where the chore was scheduled."""
    days: list[date] = []
    cursor = start
    while cursor <= end:
        repeat = chore.get("repeat", REPEAT_ONCE)
        if repeat == REPEAT_TEMPLATE:
            break
        if repeat == REPEAT_ONCE:
            if chore_scheduled_on(chore, cursor):
                days.append(cursor)
            break
        if chore_scheduled_on(chore, cursor):
            days.append(cursor)
        cursor = cursor.fromordinal(cursor.toordinal() + 1)
    return days


def chore_status_on_day(
    data: dict[str, Any],
    chore: dict[str, Any],
    day: date,
    today: date,
    now: datetime,
) -> str:
    """Return a parent 'Today' status for a chore on a local day."""
    day_s = day.isoformat()
    if not chore_scheduled_on(chore, day):
        return "not_scheduled"
    repeat = chore.get("repeat", REPEAT_ONCE)
    if repeat == REPEAT_TEMPLATE:
        if pending_for_chore(data, chore["id"]):
            return "waiting"
        if chore_approved_for_day(data, chore["id"], day_s):
            return "approved"
        return "to_do"

    pending = submission_for_day(data, chore["id"], day_s, STATUS_PENDING)
    if pending:
        return "waiting"
    if chore_approved_for_day(data, chore["id"], day_s):
        return "approved"

    if chore.get("repeat", REPEAT_ONCE) == REPEAT_ONCE:
        if has_approved_submission(data, chore["id"]):
            return "approved"

    if day < today or (
        chore.get("repeat", REPEAT_ONCE) == REPEAT_ONCE and _due_passed(chore, day, now)
    ):
        if chore.get("repeat", REPEAT_ONCE) == REPEAT_ONCE:
            if is_missed_one_off(data, chore, today) or _due_passed(chore, day, now):
                return "missed"
        else:
            if day < today:
                return "missed"

    deadline = chore_deadline(chore, day)
    if deadline and now > deadline:
        return "late"
    return "to_do"


def _due_passed(chore: dict[str, Any], day: date, now: datetime) -> bool:
    deadline = chore_deadline(chore, day)
    return bool(deadline and now > deadline and local_day(now) > day)
