"""Unit tests for the pure helper modules."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from homeassistant.util import dt as dt_util

from custom_components.family_chores import day as day_mod
from custom_components.family_chores import points as pts
from custom_components.family_chores import schedule, submissions
from custom_components.family_chores.const import (
    REPEAT_DAILY,
    REPEAT_ONCE,
    REPEAT_TEMPLATE,
    REPEAT_WEEKDAYS,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REJECTED,
)


def local_dt(year, month, day, hour=12, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


# --------------------------------------------------------------------- day


def test_local_day_helpers(freezer):
    freezer.move_to("2026-12-28 10:30:00+00:00")
    now = day_mod.local_now()
    assert day_mod.local_day(now) == date(2026, 12, 28)
    assert day_mod.day_str(now) == "2026-12-28"
    assert day_mod.as_local(now).tzinfo is not None
    assert day_mod.parse_date("2026-12-28") == date(2026, 12, 28)
    assert day_mod.parse_date(date(2026, 12, 28)) == date(2026, 12, 28)


def test_local_day_uses_europe_london(freezer):
    freezer.move_to("2026-12-28 23:30:00+00:00")
    assert day_mod.local_day() == date(2026, 12, 28)
    freezer.move_to("2026-07-01 23:30:00+00:00")
    # BST is UTC+1, so 23:30 UTC is already tomorrow in London
    assert day_mod.local_day() == date(2026, 7, 2)


def test_day_boundaries():
    d = date(2026, 12, 28)
    start = day_mod.start_of_day(d)
    end = day_mod.end_of_day(d)
    assert start.hour == 0 and start.minute == 0
    assert (end - start) == timedelta(hours=23, minutes=59, seconds=59)
    at = day_mod.at_local_time(d, "18:30")
    assert at.hour == 18 and at.minute == 30
    assert at.date() == d


def test_parse_datetime_and_iso():
    parsed = day_mod.parse_datetime("2026-12-28T18:00:00+00:00")
    assert parsed.hour == 18
    assert day_mod.iso(parsed).startswith("2026-12-28T18:00:00")
    with pytest.raises(ValueError):
        day_mod.parse_datetime("not-a-date")


def test_split_by_day_midnight_and_same_day(freezer):
    freezer.move_to("2026-12-28 00:00:00+00:00")
    start = day_mod.parse_datetime("2026-12-28T22:30:00+00:00")
    end = day_mod.parse_datetime("2026-12-29T00:45:00+00:00")
    segments = day_mod.split_by_day(start, end)
    assert len(segments) == 2
    assert segments[0][0] == "2026-12-28"
    assert segments[0][3] == 90
    assert segments[1][0] == "2026-12-29"
    assert segments[1][3] == 45
    assert day_mod.split_by_day(end, start) == []
    assert day_mod.split_by_day(start, start) == []


def test_split_by_day_drops_zero_minute_segment():
    start = day_mod.parse_datetime("2026-12-28T10:00:30+00:00")
    end = day_mod.parse_datetime("2026-12-28T10:00:50+00:00")
    assert day_mod.split_by_day(start, end) == []


# --------------------------------------------------------------------- points


def _data():
    return {
        "ledger": [],
        "screen_credits": [],
        "screen_usage": [],
        "settings": {"minutes_per_point": 5, "approve_bonus": 2},
        "submissions": {},
    }


def test_balance_and_add_ledger():
    data = _data()
    assert pts.ledger_balance(data, "c1") == 0
    row = pts.add_ledger(data, "c1", 3, "chore", "ref", note="  tidy  ")
    assert row["note"] == "tidy"
    assert row["delta_points"] == 3
    pts.add_ledger(data, "c1", -1, "screen_time", note="   ")
    assert data["ledger"][-1]["note"] is None
    assert pts.ledger_balance(data, "c1") == 2
    assert pts.ledger_balance(data, "c2") == 0


def test_settings_defaults():
    data = _data()
    assert pts.minutes_per_point(data) == 5
    assert pts.approve_bonus_default(data) == 2
    data["settings"]["minutes_per_point"] = 0
    assert pts.minutes_per_point(data) == 5
    assert pts.approve_bonus_default({}) == 2


def test_price_in_points_rounds_up():
    assert pts.price_in_points(10, 5) == 2
    assert pts.price_in_points(20, 5) == 4
    assert pts.price_in_points(30, 5) == 6
    assert pts.price_in_points(10, 3) == 4
    with pytest.raises(ValueError):
        pts.price_in_points(0, 5)
    with pytest.raises(ValueError):
        pts.price_in_points(10, 0)


def test_credits_usage_pool_and_over():
    data = _data()
    pts.add_credit(data, "c1", 30, 6)
    pts.add_credit(data, "c1", 10, 0)
    assert pts.total_credits(data, "c1") == 40
    data["screen_usage"] = [
        {"child_id": "c1", "minutes": 25, "over_minutes": 0, "day": "2026-12-28"},
        {"child_id": "c1", "minutes": 20, "over_minutes": 5, "day": "2026-12-28"},
    ]
    assert pts.total_used(data, "c1") == 45
    assert pts.total_over(data, "c1") == 5
    assert pts.pool_used(data, "c1") == 40
    assert pts.minutes_pool(data, "c1") == 0
    assert pts.used_today(data, "c1", "2026-12-28") == 45
    assert pts.used_today(data, "c1", "2026-12-29") == 0


def test_minutes_pool_never_below_zero():
    data = _data()
    pts.add_credit(data, "c1", 10, 2)
    data["screen_usage"] = [{"child_id": "c1", "minutes": 25, "over_minutes": 0, "day": "d"}]
    assert pts.minutes_pool(data, "c1") == 0


def test_adjust_points_clamps_and_skips_zero():
    data = _data()
    data["ledger"].append({"child_id": "c1", "delta_points": 4})
    assert pts.adjust_points(data, "c1", -10) == -4
    assert pts.ledger_balance(data, "c1") == 0
    assert pts.adjust_points(data, "c1", -5) == 0
    assert len(data["ledger"]) == 2
    assert pts.adjust_points(data, "c1", 3, "bonus") == 3
    assert data["ledger"][-1]["reason"] == "bonus"


def test_buy_minutes_success_and_refusal():
    data = _data()
    pts.add_credit(data, "c1", 5, 0)
    pts.add_ledger(data, "c1", 5, "chore")
    price, credit = pts.buy_minutes(data, "c1", 10)
    assert price == 2
    assert credit["minutes"] == 10
    assert credit["points_spent"] == 2
    assert pts.ledger_balance(data, "c1") == 3
    assert data["ledger"][-1]["reason"] == "screen_time"
    assert data["ledger"][-1]["ref_id"] == credit["id"]
    assert pts.minutes_pool(data, "c1") == 15
    with pytest.raises(pts.InsufficientPointsError):
        pts.buy_minutes(data, "c1", 30)
    with pytest.raises(ValueError):
        pts.buy_minutes(data, "c1", 0)


# --------------------------------------------------------------------- schedule


def _chore(**fields):
    base = {
        "id": "ch1",
        "child_id": "c1",
        "title": "Tidy room",
        "points": 3,
        "repeat": REPEAT_ONCE,
        "weekdays": [],
        "early_bonus": 0,
        "due_date": None,
        "due_time": None,
        "hide_after_due": False,
        "note": "",
        "icon": "",
        "active": True,
        "archived": False,
    }
    base.update(fields)
    return base


def test_chore_deadline_variants():
    d = date(2026, 12, 28)
    assert schedule.chore_deadline(_chore(), d) is None
    once = _chore(due_date="2026-12-30")
    deadline = schedule.chore_deadline(once, d)
    assert deadline.date() == date(2026, 12, 30)
    assert deadline.hour == 23 and deadline.minute == 59
    timed = _chore(due_date="2026-12-30", due_time="18:00")
    assert schedule.chore_deadline(timed, d).hour == 18
    daily = _chore(repeat=REPEAT_DAILY, due_time="09:00")
    assert schedule.chore_deadline(daily, d).date() == d
    assert schedule.chore_deadline(daily, d).hour == 9


def test_chore_scheduled_on():
    d = date(2026, 12, 28)  # Monday
    assert schedule.chore_scheduled_on(_chore(), d) is True
    assert schedule.chore_scheduled_on(_chore(active=False), d) is False
    assert schedule.chore_scheduled_on(_chore(archived=True), d) is False
    assert schedule.chore_scheduled_on(_chore(repeat=REPEAT_DAILY), d) is True
    weekdays = _chore(repeat=REPEAT_WEEKDAYS, weekdays=[0, 3])
    assert schedule.chore_scheduled_on(weekdays, d) is True
    assert schedule.chore_scheduled_on(weekdays, date(2026, 12, 29)) is False
    assert schedule.chore_scheduled_on(_chore(repeat="weird"), d) is False


def test_submission_queries():
    now = local_dt(2026, 12, 28, 10)
    sub = submissions.make_submission(_chore(), now, None)
    data = {"submissions": {sub["id"]: sub}}
    assert schedule.pending_for_chore(data, "ch1") is sub
    assert schedule.has_approved_submission(data, "ch1") is False
    assert schedule.submission_for_day(data, "ch1", "2026-12-28", STATUS_PENDING) is sub
    assert schedule.chore_approved_for_day(data, "ch1", "2026-12-28") is False
    assert schedule.submission_for_day(data, "ch1", "2026-12-27") is None
    assert schedule.submission_for_day(data, "missing", "2026-12-28") is None
    sub2 = dict(sub, id="s2", created_at=submissions.iso(now + timedelta(minutes=1)))
    data["submissions"]["s2"] = sub2
    newest = schedule.submission_for_day(data, "ch1", "2026-12-28")
    assert newest["id"] == "s2"


def test_visibility_child_page():
    d = date(2026, 12, 28)
    now = local_dt(2026, 12, 28, 10)
    data = {"submissions": {}}
    chore = _chore()
    assert schedule.is_visible_on_child_page(data, chore, d, now) is True
    assert schedule.is_visible_on_child_page(data, _chore(active=False), d, now) is False
    timed = _chore(due_time="09:00", hide_after_due=True)
    assert schedule.is_visible_on_child_page(data, timed, d, now) is False
    late_visible = _chore(due_time="09:00", hide_after_due=False)
    assert schedule.is_visible_on_child_page(data, late_visible, d, now) is True
    daily = _chore(repeat=REPEAT_DAILY)
    approved_sub = submissions.make_submission(daily, now, None)
    approved_sub["status"] = STATUS_APPROVED
    data["submissions"][approved_sub["id"]] = approved_sub
    assert schedule.is_visible_on_child_page(data, daily, d, now) is False
    assert schedule.is_visible_on_child_page(data, daily, d + timedelta(days=1), now) is True
    # One-off disappears once approved
    one_sub = submissions.make_submission(chore, now, None)
    one_sub["status"] = STATUS_APPROVED
    data["submissions"][one_sub["id"]] = one_sub
    assert schedule.is_visible_on_child_page(data, chore, d, now) is False


def test_is_missed_one_off():
    today = date(2026, 12, 28)
    data = {"submissions": {}}
    assert schedule.is_missed_one_off(data, _chore(), today) is False
    assert schedule.is_missed_one_off(data, _chore(repeat=REPEAT_DAILY), today) is False
    assert schedule.is_missed_one_off(data, _chore(due_date="2026-12-28"), today) is False
    past = _chore(due_date="2026-12-27")
    assert schedule.is_missed_one_off(data, past, today) is True
    now = local_dt(2026, 12, 27, 10)
    approved = submissions.make_submission(past, now, None)
    approved["status"] = STATUS_APPROVED
    data["submissions"][approved["id"]] = approved
    assert schedule.is_missed_one_off(data, past, today) is False
    # Approved after the due day still counts as missed
    late_approved = submissions.make_submission(
        _chore(id="ch2", due_date="2026-12-27"), local_dt(2026, 12, 28, 9), None
    )
    late_approved["status"] = STATUS_APPROVED
    data["submissions"][late_approved["id"]] = late_approved
    assert schedule.is_missed_one_off(data, _chore(id="ch2", due_date="2026-12-27"), today) is True


def test_scheduled_days_between():
    start = date(2026, 12, 28)
    end = date(2027, 1, 3)
    once = schedule.scheduled_days_between(_chore(), start, end)
    assert once == [start]
    daily = schedule.scheduled_days_between(_chore(repeat=REPEAT_DAILY), start, end)
    assert len(daily) == 7
    mon_thu = _chore(repeat=REPEAT_WEEKDAYS, weekdays=[0, 3])
    days = schedule.scheduled_days_between(mon_thu, start, end)
    assert [d.weekday() for d in days] == [0, 3]
    inactive = schedule.scheduled_days_between(_chore(active=False), start, end)
    assert inactive == []


def test_chore_status_on_day():
    today = date(2026, 12, 28)
    now = local_dt(2026, 12, 28, 12)
    data = {"submissions": {}}
    weekdays = _chore(repeat=REPEAT_WEEKDAYS, weekdays=[1])
    assert schedule.chore_status_on_day(data, weekdays, today, today, now) == "not_scheduled"
    daily = _chore(repeat=REPEAT_DAILY)
    assert schedule.chore_status_on_day(data, daily, today, today, now) == "to_do"
    # waiting
    sub = submissions.make_submission(daily, now, None)
    data["submissions"][sub["id"]] = sub
    assert schedule.chore_status_on_day(data, daily, today, today, now) == "waiting"
    sub["status"] = STATUS_APPROVED
    assert schedule.chore_status_on_day(data, daily, today, today, now) == "approved"
    # yesterday daily with no approval = missed
    empty_data = {"submissions": {}}
    yesterday = date(2026, 12, 27)
    assert schedule.chore_status_on_day(empty_data, daily, yesterday, today, now) == "missed"
    # one-off past due yesterday
    once = _chore(due_date="2026-12-27")
    assert schedule.chore_status_on_day(empty_data, once, yesterday, today, now) == "missed"
    # one-off due today, no due time, not missed
    once_today = _chore(due_date="2026-12-28")
    assert schedule.chore_status_on_day(empty_data, once_today, today, today, now) == "to_do"
    # late: due time passed today
    late = _chore(due_time="09:00")
    assert schedule.chore_status_on_day(empty_data, late, today, today, now) == "late"
    # one-off approved earlier is approved even on another day
    once_done = _chore(id="done")
    s = submissions.make_submission(once_done, local_dt(2026, 12, 27, 9), None)
    s["status"] = STATUS_APPROVED
    empty_data["submissions"][s["id"]] = s
    assert schedule.chore_status_on_day(empty_data, once_done, today, today, now) == "approved"
    # rejected submission is not waiting/approved
    rejected = _chore(id="rej")
    r = submissions.make_submission(rejected, now, None)
    r["status"] = STATUS_REJECTED
    empty_data["submissions"][r["id"]] = r
    assert schedule.chore_status_on_day(empty_data, rejected, today, today, now) == "to_do"


def test_template_chore_schedule_rules():
    today = date(2026, 12, 28)
    now = local_dt(2026, 12, 28, 12)
    template = _chore(
        repeat=REPEAT_TEMPLATE,
        due_date="2026-12-28",
        due_time="09:00",
        early_bonus=2,
        hide_after_due=True,
    )
    # Template never has a deadline and is always scheduled and visible
    assert schedule.chore_deadline(template, today) is None
    assert schedule.chore_scheduled_on(template, today) is True
    assert schedule.scheduled_days_between(template, today, date(2027, 1, 3)) == []
    data = {"submissions": {}}
    assert schedule.is_visible_on_child_page(data, template, today, now) is True
    assert schedule.is_visible_on_child_page(data, template, date(2027, 1, 10), now) is True
    assert schedule.is_missed_one_off(data, template, today) is False
    # Never late or missed, even on a past day
    assert schedule.chore_status_on_day(data, template, today, today, now) == "to_do"
    assert schedule.chore_status_on_day(data, template, date(2026, 12, 1), today, now) == "to_do"
    # One pending Done shows waiting across days
    sub = submissions.make_submission(template, now, None)
    assert sub["snapshot"]["due_at"] is None
    assert sub["early_earned"] is False
    data["submissions"][sub["id"]] = sub
    assert schedule.chore_status_on_day(data, template, today, today, now) == "waiting"
    assert schedule.is_visible_on_child_page(data, template, today, now) is True
    # After approval: approved for today; approval does not hide the card; next day to_do
    sub["status"] = STATUS_APPROVED
    assert schedule.chore_status_on_day(data, template, today, today, now) == "approved"
    assert schedule.is_visible_on_child_page(data, template, today, now) is True
    assert (
        schedule.chore_status_on_day(data, template, date(2026, 12, 29), date(2026, 12, 29), now)
        == "to_do"
    )
    assert schedule.chore_status_on_day(data, template, date(2026, 12, 27), today, now) == "to_do"


# --------------------------------------------------------------------- submissions


def test_snapshot_and_early_bonus():
    deadline = local_dt(2026, 12, 28, 18)
    chore = _chore(early_bonus=2, note="toys in the box", icon="mdi:bed")
    press_early = local_dt(2026, 12, 28, 17, 59)
    snap = submissions.snapshot_chore(chore, press_early, deadline)
    assert snap["title"] == "Tidy room"
    assert snap["points"] == 3
    assert snap["early_bonus"] == 2
    assert snap["day"] == "2026-12-28"
    assert snap["icon"] == "mdi:bed"
    assert snap["note"] == "toys in the box"
    assert snap["due_at"] is not None
    assert submissions.early_bonus_earned(chore, press_early, deadline) is True
    assert submissions.early_bonus_earned(chore, deadline, deadline) is False
    assert submissions.early_bonus_earned(_chore(), press_early, deadline) is False
    assert submissions.early_bonus_earned(chore, press_early, None) is False
    assert submissions.snapshot_chore(_chore(), press_early, None)["due_at"] is None


def test_make_submission_uses_press_time():
    deadline = local_dt(2026, 12, 28, 18)
    chore = _chore(early_bonus=2)
    early = submissions.make_submission(chore, local_dt(2026, 12, 28, 17), deadline)
    late = submissions.make_submission(chore, local_dt(2026, 12, 28, 19), deadline)
    assert early["status"] == STATUS_PENDING
    assert early["early_earned"] is True
    assert late["early_earned"] is False
    assert early["bonus_points"] == 0
    assert early["reject_reason"] is None
    assert early["decided_at"] is None


def test_approval_total():
    sub = {
        "early_earned": True,
        "bonus_points": 2,
        "snapshot": {"points": 3, "early_bonus": 2},
    }
    assert submissions.approval_total(sub) == 7
    assert submissions.approval_total(sub, 5) == 10
    assert submissions.approval_total(sub, 0) == 5
    sub["early_earned"] = False
    assert submissions.approval_total(sub) == 5
    assert submissions.approval_total(sub, -3) == 3


def test_approve_submission_writes_separate_lines():
    data = _data()
    chore = _chore(early_bonus=2)
    deadline = local_dt(2026, 12, 28, 18)
    sub = submissions.make_submission(chore, local_dt(2026, 12, 28, 17), deadline)
    data["submissions"][sub["id"]] = sub
    rows = submissions.approve_submission(data, sub, "parent", 2, local_dt(2026, 12, 28, 19))
    assert [r["reason"] for r in rows] == ["chore", "early_bonus", "parent_bonus"]
    assert pts.ledger_balance(data, "c1") == 7
    assert sub["status"] == STATUS_APPROVED
    assert sub["bonus_points"] == 2
    assert sub["decided_by"] == "parent"
    assert sub["decided_at"] is not None
    with pytest.raises(ValueError):
        submissions.approve_submission(data, sub, "parent", 0, local_dt(2026, 12, 28, 20))


def test_approve_submission_zero_values():
    data = _data()
    chore = _chore(points=0, early_bonus=0)
    sub = submissions.make_submission(chore, local_dt(2026, 12, 28, 10), None)
    sub["early_earned"] = True
    rows = submissions.approve_submission(data, sub, None, -2, local_dt(2026, 12, 28, 11))
    assert rows == []
    assert sub["bonus_points"] == 0


def test_reject_submission():
    sub = submissions.make_submission(_chore(), local_dt(2026, 12, 28, 10), None)
    submissions.reject_submission(sub, "parent", "  not done  ", local_dt(2026, 12, 28, 11))
    assert sub["status"] == STATUS_REJECTED
    assert sub["reject_reason"] == "not done"
    with pytest.raises(ValueError):
        submissions.reject_submission(sub, "parent", None, local_dt(2026, 12, 28, 12))
