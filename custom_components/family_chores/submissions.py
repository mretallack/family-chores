"""Submission snapshot and approval rules."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .const import (
    REASON_CHORE,
    REASON_EARLY_BONUS,
    REASON_PARENT_BONUS,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REJECTED,
)
from .day import iso, local_day
from .points import add_ledger, new_id


def snapshot_chore(
    chore: dict[str, Any], press_dt: datetime, deadline: datetime | None
) -> dict[str, Any]:
    """Build the frozen snapshot kept by a Done submission."""
    return {
        "title": chore.get("title", ""),
        "points": int(chore.get("points", 0)),
        "early_bonus": int(chore.get("early_bonus", 0)),
        "due_at": iso(deadline) if deadline else None,
        "day": local_day(press_dt).isoformat(),
        "icon": chore.get("icon", ""),
        "note": chore.get("note", ""),
    }


def early_bonus_earned(
    chore: dict[str, Any], press_dt: datetime, deadline: datetime | None
) -> bool:
    """Return True when Done was pressed before the due time and a bonus exists."""
    if int(chore.get("early_bonus", 0)) <= 0 or deadline is None:
        return False
    return press_dt < deadline


def make_submission(
    chore: dict[str, Any], press_dt: datetime, deadline: datetime | None
) -> dict[str, Any]:
    """Create a pending submission from a chore."""
    return {
        "id": new_id(),
        "chore_id": chore["id"],
        "child_id": chore["child_id"],
        "status": STATUS_PENDING,
        "created_at": iso(press_dt),
        "decided_at": None,
        "decided_by": None,
        "early_earned": early_bonus_earned(chore, press_dt, deadline),
        "bonus_points": 0,
        "reject_reason": None,
        "snapshot": snapshot_chore(chore, press_dt, deadline),
    }


def approval_total(submission: dict[str, Any], bonus_points: int | None = None) -> int:
    """Return points paid for an approval."""
    snapshot = submission.get("snapshot") or {}
    total = int(snapshot.get("points", 0))
    if submission.get("early_earned"):
        total += int(snapshot.get("early_bonus", 0))
    if bonus_points is None:
        bonus_points = submission.get("bonus_points", 0)
    return total + max(0, int(bonus_points))


def approve_submission(
    data: dict[str, Any],
    submission: dict[str, Any],
    decided_by: str | None,
    bonus_points: int,
    now: datetime,
) -> list[dict[str, Any]]:
    """Approve a pending submission and write its ledger lines."""
    if submission.get("status") != STATUS_PENDING:
        raise ValueError("already_decided")
    bonus_points = max(0, int(bonus_points))
    snapshot = submission.get("snapshot") or {}

    submission["status"] = STATUS_APPROVED
    submission["decided_at"] = iso(now)
    submission["decided_by"] = decided_by
    submission["bonus_points"] = bonus_points

    rows = []
    base = int(snapshot.get("points", 0))
    if base:
        rows.append(
            add_ledger(data, submission["child_id"], base, REASON_CHORE, submission["id"], iso(now))
        )
    if submission.get("early_earned") and int(snapshot.get("early_bonus", 0)):
        rows.append(
            add_ledger(
                data,
                submission["child_id"],
                int(snapshot.get("early_bonus", 0)),
                REASON_EARLY_BONUS,
                submission["id"],
                iso(now),
            )
        )
    if bonus_points:
        rows.append(
            add_ledger(
                data,
                submission["child_id"],
                bonus_points,
                REASON_PARENT_BONUS,
                submission["id"],
                iso(now),
            )
        )
    return rows


def reject_submission(
    submission: dict[str, Any], decided_by: str | None, reason: str | None, now: datetime
) -> None:
    """Reject a pending submission."""
    if submission.get("status") != STATUS_PENDING:
        raise ValueError("already_decided")
    submission["status"] = STATUS_REJECTED
    submission["decided_at"] = iso(now)
    submission["decided_by"] = decided_by
    submission["reject_reason"] = (reason or "").strip() or None
