"""Points and screen-minute maths."""

from __future__ import annotations

import math
import uuid
from typing import Any

from .const import (
    DEFAULT_APPROVE_BONUS,
    DEFAULT_MINUTES_PER_POINT,
    REASON_ADJUSTMENT,
    REASON_SCREEN_TIME,
)
from .day import iso, local_day, local_now


class InsufficientPointsError(ValueError):
    """Raised when a child does not have enough points."""


def new_id() -> str:
    """Return a new unique id."""
    return uuid.uuid4().hex


def ledger_balance(data: dict[str, Any], child_id: str) -> int:
    """Return a child's points balance."""
    return sum(
        int(row.get("delta_points", 0))
        for row in data.get("ledger", [])
        if row.get("child_id") == child_id
    )


def add_ledger(
    data: dict[str, Any],
    child_id: str,
    delta_points: int,
    reason: str,
    ref_id: str | None = None,
    at: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Append a ledger row and return it."""
    row = {
        "id": new_id(),
        "child_id": child_id,
        "delta_points": int(delta_points),
        "reason": reason,
        "ref_id": ref_id,
        "at": at or iso(local_now()),
        "note": (note or "").strip() or None,
    }
    data.setdefault("ledger", []).append(row)
    return row


def minutes_per_point(data: dict[str, Any]) -> int:
    """Return the configured rate; must be positive."""
    value = int(data.get("settings", {}).get("minutes_per_point", DEFAULT_MINUTES_PER_POINT))
    return value if value > 0 else DEFAULT_MINUTES_PER_POINT


def approve_bonus_default(data: dict[str, Any]) -> int:
    """Return the configured approve-bonus default."""
    return int(data.get("settings", {}).get("approve_bonus", DEFAULT_APPROVE_BONUS))


def price_in_points(minutes: int, rate: int) -> int:
    """Return the whole-point price, rounded up."""
    if minutes <= 0 or rate <= 0:
        raise ValueError("minutes and rate must be positive")
    return math.ceil(minutes / rate)


def total_credits(data: dict[str, Any], child_id: str) -> int:
    """Return total minutes credited to a child."""
    return sum(
        int(row.get("minutes", 0))
        for row in data.get("screen_credits", [])
        if row.get("child_id") == child_id
    )


def total_used(data: dict[str, Any], child_id: str) -> int:
    """Return total screen minutes recorded for a child."""
    return sum(
        int(row.get("minutes", 0))
        for row in data.get("screen_usage", [])
        if row.get("child_id") == child_id
    )


def total_over(data: dict[str, Any], child_id: str) -> int:
    """Return minutes used past the pool."""
    return sum(
        int(row.get("over_minutes", 0))
        for row in data.get("screen_usage", [])
        if row.get("child_id") == child_id
    )


def pool_used(data: dict[str, Any], child_id: str) -> int:
    """Return minutes taken from the pool (excluding over minutes)."""
    return sum(
        int(row.get("minutes", 0)) - int(row.get("over_minutes", 0))
        for row in data.get("screen_usage", [])
        if row.get("child_id") == child_id
    )


def minutes_pool(data: dict[str, Any], child_id: str) -> int:
    """Return minutes left in the pool, never below zero."""
    return max(0, total_credits(data, child_id) - pool_used(data, child_id))


def used_today(data: dict[str, Any], child_id: str, day: str | None = None) -> int:
    """Return screen minutes used on a local day."""
    target = day or local_day().isoformat()
    return sum(
        int(row.get("minutes", 0))
        for row in data.get("screen_usage", [])
        if row.get("child_id") == child_id and row.get("day") == target
    )


def add_credit(
    data: dict[str, Any],
    child_id: str,
    minutes: int,
    points_spent: int,
    at: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Append a screen-credit row."""
    row = {
        "id": new_id(),
        "child_id": child_id,
        "minutes": int(minutes),
        "points_spent": int(points_spent),
        "at": at or iso(local_now()),
        "note": (note or "").strip() or None,
    }
    data.setdefault("screen_credits", []).append(row)
    return row


def adjust_points(
    data: dict[str, Any], child_id: str, delta: int, reason: str | None = None
) -> int:
    """Add or take points, taking only what exists for a minus."""
    balance = ledger_balance(data, child_id)
    actual = int(delta)
    if actual < 0:
        actual = -min(abs(actual), balance)
    if actual == 0:
        return 0
    if reason is None:
        reason = REASON_ADJUSTMENT
    add_ledger(data, child_id, actual, reason)
    return actual


def buy_minutes(data: dict[str, Any], child_id: str, minutes: int) -> tuple[int, dict[str, Any]]:
    """Buy screen minutes with points. Returns (price, credit row)."""
    minutes = int(minutes)
    if minutes <= 0:
        raise ValueError("minutes must be positive")
    rate = minutes_per_point(data)
    price = price_in_points(minutes, rate)
    if ledger_balance(data, child_id) < price:
        raise InsufficientPointsError("not enough points")
    credit = add_credit(data, child_id, minutes, price)
    add_ledger(data, child_id, -price, REASON_SCREEN_TIME, ref_id=credit["id"])
    return price, credit
