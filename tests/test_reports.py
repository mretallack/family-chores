"""Reports: summaries, day by day, by chore, history and missed rules."""

from __future__ import annotations

from datetime import datetime

import pytest
from homeassistant.util import dt as dt_util


def dt(year, month, day, hour=12, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


async def _seed_history(manager, child, freezer):
    freezer.move_to("2026-12-22 09:00:00+00:00")
    dishes = await manager.add_chore(child["id"], title="Dishes", points=2, repeat="daily")
    bins = await manager.add_chore(
        child["id"], title="Bins", points=3, repeat="weekdays", weekdays=[0, 3]
    )
    paint = await manager.add_chore(
        child["id"],
        title="Paint",
        points=5,
        repeat="one_off",
        early_bonus=2,
        due_time="18:00",
        due_date="2026-12-23",
    )
    clean = await manager.add_chore(child["id"], title="Clean", points=1, due_date="2026-12-26")
    free = await manager.add_chore(child["id"], title="Free", points=1)

    # Tuesday 22: Dishes approved
    s = await manager.submit_done(child["id"], dishes["id"], now=dt(2026, 12, 22, 10))
    await manager.approve_submission(s["id"], 0, now=dt(2026, 12, 22, 11))
    # Wednesday 23: Dishes approved; Paint early approved
    s = await manager.submit_done(child["id"], dishes["id"], now=dt(2026, 12, 23, 10))
    await manager.approve_submission(s["id"], 0, now=dt(2026, 12, 23, 11))
    s = await manager.submit_done(child["id"], paint["id"], now=dt(2026, 12, 23, 17))
    await manager.approve_submission(s["id"], 0, now=dt(2026, 12, 23, 19))
    # Thursday 24: Dishes rejected (counts missed); Bins approved
    s = await manager.submit_done(child["id"], dishes["id"], now=dt(2026, 12, 24, 10))
    await manager.reject_submission(s["id"], "no", now=dt(2026, 12, 24, 11))
    s = await manager.submit_done(child["id"], bins["id"], now=dt(2026, 12, 24, 9))
    await manager.approve_submission(s["id"], 0, now=dt(2026, 12, 24, 12))
    # Adjustments, buy and screen usage
    freezer.move_to("2026-12-24 12:30:00+00:00")
    await manager.adjust_points(child["id"], 10, "extra")
    await manager.adjust_minutes(child["id"], 20, "bonus")
    freezer.move_to("2026-12-24 13:05:00+00:00")
    await manager.buy_minutes(child["id"], 10)
    # 25th: 35 screen minutes (30 from pool, 5 over)
    entity = "binary_sensor.phone"
    manager.data["screen_sessions"][child["id"]] = {
        "started_at": dt(2026, 12, 25, 10).isoformat(),
        "last_at": dt(2026, 12, 25, 10).isoformat(),
        "entity_id": entity,
    }
    await manager.tick_screen_time(dt(2026, 12, 25, 10, 25))
    await manager.tick_screen_time(dt(2026, 12, 25, 10, 35))
    manager.data["screen_sessions"].clear()
    # Sunday 27: Free chore approved
    s = await manager.submit_done(child["id"], free["id"], now=dt(2026, 12, 27, 10))
    await manager.approve_submission(s["id"], 0, now=dt(2026, 12, 27, 11))
    freezer.move_to("2026-12-28 12:00:00+00:00")
    return {"dishes": dishes, "bins": bins, "clean": clean}


async def test_last_week_report(manager, child, freezer):
    await _seed_history(manager, child, freezer)
    report = manager.get_report(child["id"], "last_week", now=dt(2026, 12, 28, 12))
    assert report["range"] == {"key": "last_week", "start": "2026-12-21", "end": "2026-12-27"}
    summary = report["summary"]
    assert summary["chores_approved"] == 5
    assert summary["chores_missed"] == 5
    assert summary["points_earned"] == 25
    assert summary["points_spent"] == 2
    assert summary["points_balance"] == 23
    assert summary["minutes_bought"] == 30
    assert summary["minutes_used"] == 35
    assert summary["over_minutes"] == 5

    days = {row["date"]: row for row in report["day_by_day"]}
    assert list(days) == [
        "2026-12-21",
        "2026-12-22",
        "2026-12-23",
        "2026-12-24",
        "2026-12-25",
        "2026-12-26",
        "2026-12-27",
    ]
    assert days["2026-12-22"] == {
        "date": "2026-12-22",
        "chores_approved": 1,
        "points": 2,
        "screen_minutes": 0,
    }
    assert days["2026-12-23"]["chores_approved"] == 2
    assert days["2026-12-23"]["points"] == 9
    assert days["2026-12-24"]["chores_approved"] == 1
    assert days["2026-12-24"]["points"] == 13
    assert days["2026-12-25"]["screen_minutes"] == 35
    assert days["2026-12-27"]["chores_approved"] == 1

    chore_rows = {row["title"]: row for row in report["by_chore"]}
    assert chore_rows["Bins"] == {
        "chore_id": chore_rows["Bins"]["chore_id"],
        "title": "Bins",
        "approved": 1,
        "missed": 0,
        "points_paid": 3,
    }
    assert chore_rows["Clean"]["approved"] == 0
    assert chore_rows["Clean"]["missed"] == 1
    assert chore_rows["Dishes"]["approved"] == 2
    assert chore_rows["Dishes"]["missed"] == 4
    assert chore_rows["Dishes"]["points_paid"] == 4
    assert chore_rows["Free"]["approved"] == 1
    assert chore_rows["Free"]["missed"] == 0
    assert chore_rows["Paint"]["points_paid"] == 7

    types = {row["type"] for row in report["history"]}
    assert types == {"ledger", "usage", "credit"}
    assert len(report["history"]) > 10
    # Sorted newest first
    stamps = [r.get("at") or r.get("started_at") for r in report["history"]]
    assert stamps == sorted(stamps, reverse=True)


async def test_this_week_this_month_and_custom(manager, child, freezer):
    await _seed_history(manager, child, freezer)
    this_week = manager.get_report(child["id"], "this_week", now=dt(2026, 12, 28, 12))
    assert this_week["range"] == {
        "key": "this_week",
        "start": "2026-12-28",
        "end": "2026-12-28",
    }
    assert this_week["summary"]["chores_approved"] == 0
    assert this_week["summary"]["chores_missed"] == 0
    assert this_week["summary"]["points_balance"] == 23
    assert len(this_week["day_by_day"]) == 1

    month = manager.get_report(child["id"], "this_month", now=dt(2026, 12, 28, 12))
    assert month["range"] == {
        "key": "this_month",
        "start": "2026-12-01",
        "end": "2026-12-28",
    }
    assert len(month["day_by_day"]) == 28
    assert month["summary"]["chores_approved"] == 5

    custom = manager.get_report(
        child["id"], "custom", "2026-12-22", "2026-12-23", now=dt(2026, 12, 28, 12)
    )
    assert custom["range"] == {
        "key": "custom",
        "start": "2026-12-22",
        "end": "2026-12-23",
    }
    assert custom["summary"]["chores_approved"] == 3
    assert custom["summary"]["points_earned"] == 11
    assert custom["summary"]["points_spent"] == 0
    assert custom["summary"]["minutes_bought"] == 0
    assert len(custom["day_by_day"]) == 2


async def test_report_errors_and_empty(manager, child, second_child, freezer):
    freezer.move_to("2026-12-28 12:00:00+00:00")
    with pytest.raises(ValueError, match="unknown_child"):
        manager.get_report("nope")
    with pytest.raises(ValueError, match="bad_range"):
        manager.get_report(child["id"], "forever")
    with pytest.raises(ValueError, match="start_and_end_required"):
        manager.get_report(child["id"], "custom")
    with pytest.raises(ValueError, match="bad_range"):
        manager.get_report(child["id"], "custom", "2026-12-28", "2026-12-27")
    report = manager.get_report(second_child["id"], "custom", "2026-12-28", "2026-12-29")
    assert report["summary"] == {
        "points_earned": 0,
        "points_spent": 0,
        "points_balance": 0,
        "chores_approved": 0,
        "chores_missed": 0,
        "minutes_bought": 0,
        "minutes_used": 0,
        "over_minutes": 0,
    }
    assert report["by_chore"] == []
    assert report["history"] == []
    assert len(report["day_by_day"]) == 2


async def test_missed_one_off_after_due_and_approved_late(manager, child, freezer):
    freezer.move_to("2026-12-20 09:00:00+00:00")
    late = await manager.add_chore(child["id"], title="Late", points=2, due_date="2026-12-22")
    # Approved late on 24th, after the 22nd due date: still missed
    s = await manager.submit_done(child["id"], late["id"], now=dt(2026, 12, 24, 9))
    await manager.approve_submission(s["id"], 0, now=dt(2026, 12, 24, 10))
    freezer.move_to("2026-12-28 12:00:00+00:00")
    report = manager.get_report(child["id"], "last_week", now=dt(2026, 12, 28, 12))
    assert report["summary"]["chores_approved"] == 1
    assert report["summary"]["chores_missed"] == 1
    row = report["by_chore"][0]
    assert row["approved"] == 1 and row["missed"] == 1


async def test_template_chore_report_counts_and_never_missed(manager, child, freezer):
    freezer.move_to("2026-12-22 09:00:00+00:00")
    dog = await manager.add_chore(child["id"], title="Dog", points=2, repeat="template")
    for hour in (10, 12, 14):
        sub = await manager.submit_done(child["id"], dog["id"], now=dt(2026, 12, 22, hour))
        await manager.approve_submission(sub["id"], 0, now=dt(2026, 12, 22, hour + 1))
    freezer.move_to("2026-12-28 12:00:00+00:00")
    report = manager.get_report(child["id"], "last_week", now=dt(2026, 12, 28, 12))
    assert report["summary"]["chores_approved"] == 3
    assert report["summary"]["chores_missed"] == 0
    assert report["summary"]["points_earned"] == 6
    row = next(r for r in report["by_chore"] if r["title"] == "Dog")
    assert row["approved"] == 3
    assert row["missed"] == 0
    assert row["points_paid"] == 6
    day = next(d for d in report["day_by_day"] if d["date"] == "2026-12-22")
    assert day["chores_approved"] == 3
    assert day["points"] == 6


async def test_missed_ignores_days_before_chore_created(manager, child, freezer):
    freezer.move_to("2026-12-25 09:00:00+00:00")
    await manager.add_chore(child["id"], title="New daily", points=1, repeat="daily")
    freezer.move_to("2026-12-28 12:00:00+00:00")
    report = manager.get_report(child["id"], "last_week", now=dt(2026, 12, 28, 12))
    # Only 25, 26, 27 count as missed (created on 25th)
    assert report["summary"]["chores_missed"] == 3
