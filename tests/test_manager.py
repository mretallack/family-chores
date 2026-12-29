"""Manager rules, storage and views."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from homeassistant.util import dt as dt_util

from custom_components.family_chores import points as pts
from custom_components.family_chores.const import (
    DOMAIN,
    EVENT_APPROVED,
    EVENT_REJECTED,
    EVENT_SUBMITTED,
    REPEAT_DAILY,
    REPEAT_ONCE,
    REPEAT_TEMPLATE,
    REPEAT_WEEKDAYS,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REJECTED,
)
from custom_components.family_chores.manager import (
    AlreadyDecidedError,
    PermissionDenied,
    _normalise_data,
)


def dt(year, month, day, hour=12, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


def test_normalise_data_handles_bad_inputs_and_defaults():
    data = _normalise_data(None, ["p1"])
    assert data["settings"]["parents"] == ["p1"]
    assert data["children"] == {}
    data = _normalise_data(
        {
            "children": {"c1": {"id": "c1", "name": "Alex"}},
            "settings": {"minutes_per_point": None, "approve_bonus": 3},
        },
        ["p1"],
    )
    child = data["children"]["c1"]
    assert child["screen_entities"] == []
    assert child["active"] is True
    assert child["zero_alert_armed"] is True
    assert child["colour"] == "#4e79a7"
    assert child["icon"] == "mdi:account"
    assert data["settings"]["minutes_per_point"] == 5
    assert data["settings"]["approve_bonus"] == 3
    assert data["settings"]["parents"] == ["p1"]
    data = _normalise_data({"settings": {"parents": ["p2"]}}, ["p1"])
    assert data["settings"]["parents"] == ["p2"]


async def test_load_empty_store_and_permissions(manager, admin_user, child, child_user):
    assert manager.is_parent(admin_user.id) is True
    assert manager.is_parent(child_user.id) is False
    assert manager.is_parent(None) is False
    assert manager.child_for_user(child_user.id)["id"] == child["id"]
    assert manager.child_for_user(None) is None
    assert manager.child_for_user("nobody") is None
    await manager.archive_child(child["id"])
    assert manager.child_for_user(child_user.id) is None
    await manager.archive_child(child["id"], active=True)
    assert manager.child_for_user(child_user.id) is not None


async def test_add_child_validation(
    manager, admin_user, child_user, child, second_child_user, hass
):
    hass.states.async_set("binary_sensor.a", "off")
    with pytest.raises(ValueError, match="unknown_user"):
        await manager.add_child("nope", "X")
    with pytest.raises(ValueError, match="admin_cannot_be_child"):
        await manager.add_child(admin_user.id, "Admin")
    with pytest.raises(ValueError, match="already_linked"):
        await manager.add_child(child_user.id, "Again")
    child2 = await manager.add_child(
        second_child_user.id, "  Sam  ", colour="#111", icon="mdi:star"
    )
    assert child2["name"] == "Sam"
    assert child2["colour"] == "#111"
    assert child2["icon"] == "mdi:star"
    child3 = await manager.add_child(
        (await manager.hass.auth.async_create_user("NoName", group_ids=["system-users"])).id, ""
    )
    assert child3["name"]
    await manager.update_child(child2["id"], name="Sammy", colour="#222", icon="mdi:dog")
    assert manager.get_child(child2["id"])["name"] == "Sammy"
    with pytest.raises(ValueError, match="name_required"):
        await manager.update_child(child2["id"], name="   ")
    before = list(child2["screen_entities"])
    await manager.update_child(child2["id"], screen_entities=["binary_sensor.a", "binary_sensor.a"])
    assert child2["screen_entities"] == ["binary_sensor.a"]
    with pytest.raises(ValueError, match="bad_screen_entities"):
        await manager.update_child(child2["id"], screen_entities="binary_sensor.a")
    with pytest.raises(ValueError, match="bad_screen_entities"):
        await manager.update_child(child2["id"], screen_entities=[1])
    assert before == []
    with pytest.raises(ValueError, match="bad_screen_entities"):
        await manager.update_child(child2["id"], screen_entities=["nosuch_entity"])
    with pytest.raises(ValueError, match="bad_screen_entities"):
        await manager.update_child(child2["id"], screen_entities=["sensor.not_binary"])
    hass.states.async_set("sensor.not_binary", "on")
    with pytest.raises(ValueError, match="bad_screen_entities"):
        await manager.update_child(child2["id"], screen_entities=["sensor.not_binary"])
    hass.states.async_set("binary_sensor.weird", "playing")
    with pytest.raises(ValueError, match="bad_screen_entities"):
        await manager.update_child(child2["id"], screen_entities=["binary_sensor.weird"])
    hass.states.async_set("binary_sensor.weird", "off")
    await manager.update_child(child2["id"], screen_entities=["binary_sensor.weird"])
    assert manager.get_child(child2["id"])["screen_entities"] == ["binary_sensor.weird"]
    with pytest.raises(ValueError, match="unknown_child"):
        await manager.update_child("nope", name="x")
    with pytest.raises(ValueError, match="unknown_child"):
        await manager.archive_child("nope")


async def test_available_child_users(manager, admin_user, child_user, child, unlinked_user):
    available = await manager.available_child_users()
    ids = {u["id"] for u in available}
    assert unlinked_user.id in ids
    assert child_user.id not in ids
    assert admin_user.id not in ids
    parent_users = await manager.available_parent_users()
    parent_ids = {u["id"] for u in parent_users}
    assert admin_user.id in parent_ids
    assert unlinked_user.id in parent_ids
    assert child_user.id not in parent_ids


async def test_parent_child_roles_are_exclusive(manager, unlinked_user):
    await manager.update_settings(parents=[unlinked_user.id])
    with pytest.raises(ValueError, match="parent_cannot_be_child"):
        await manager.add_child(unlinked_user.id, "Parent")


async def test_system_user_cannot_be_child(manager):
    system_user = next(
        user
        for user in await manager.hass.auth.async_get_users()
        if getattr(user, "system_generated", False)
    )
    with pytest.raises(ValueError, match="unknown_user"):
        await manager.add_child(system_user.id, "System")


async def test_chore_validation_and_lifecycle(manager, child):
    with pytest.raises(ValueError, match="unknown_child"):
        await manager.add_chore("nope", title="x", points=1)
    base = {"title": "Tidy", "points": 3, "repeat": REPEAT_ONCE}
    invalid = [
        ({**base, "title": "  "}, "title_required"),
        ({**base, "points": -1}, "bad_points"),
        ({**base, "repeat": "sometimes"}, "bad_repeat"),
        ({**base, "early_bonus": 2}, "early_bonus_needs_due_time"),
        ({**base, "hide_after_due": True}, "hide_when_late_needs_due"),
        ({**base, "repeat": REPEAT_WEEKDAYS, "weekdays": []}, "bad_weekdays"),
        ({**base, "repeat": REPEAT_WEEKDAYS, "weekdays": [9]}, "bad_weekdays"),
        ({**base, "early_bonus": -1, "due_time": "18:00"}, "bad_early_bonus"),
        ({**base, "due_time": "25:00"}, "bad_due_time"),
        ({**base, "due_time": "ab:cd"}, "bad_due_time"),
    ]
    for fields, match in invalid:
        with pytest.raises(ValueError, match=match):
            await manager.add_chore(child["id"], **fields)

    chore = await manager.add_chore(
        child["id"],
        title=" Tidy room ",
        points=3,
        repeat=REPEAT_WEEKDAYS,
        weekdays=[0, 2],
        early_bonus=2,
        due_time="18:00",
        due_date="2026-12-28",
        hide_after_due=True,
        note="toys",
        icon="mdi:bed",
    )
    assert chore["title"] == "Tidy room"
    assert chore["weekdays"] == [0, 2]
    assert chore["archived"] is False
    assert chore["active"] is True
    updated = await manager.update_chore(chore["id"], title="New title", points=5)
    assert updated["title"] == "New title"
    assert updated["points"] == 5
    with pytest.raises(ValueError, match="unknown_chore"):
        await manager.update_chore("nope", title="x")
    toggled = await manager.set_chore_active(chore["id"], False)
    assert toggled["active"] is False
    archived = await manager.archive_chore(chore["id"])
    assert archived["archived"] is True
    assert archived["active"] is False
    with pytest.raises(ValueError, match="chore_archived"):
        await manager.update_chore(chore["id"], title="again")
    with pytest.raises(ValueError, match="unknown_chore"):
        await manager.archive_chore("nope")
    # non-weekday repeat clears weekdays
    daily = await manager.add_chore(
        child["id"], title="D", points=1, repeat=REPEAT_DAILY, weekdays=[1]
    )
    assert daily["weekdays"] == []


async def test_submit_done_rules_and_events(manager, child, child_user, second_child, hass):
    events = []
    hass.bus.async_listen(EVENT_SUBMITTED, lambda e: events.append(e.data))
    chore = await manager.add_chore(child["id"], title="Tidy", points=3, repeat=REPEAT_ONCE)
    other = await manager.add_chore(second_child["id"], title="Other", points=1)

    with pytest.raises(ValueError, match="unknown_chore"):
        await manager.submit_done(child["id"], "nope", now=dt(2026, 12, 28))
    with pytest.raises(PermissionDenied):
        await manager.submit_done(child["id"], other["id"], now=dt(2026, 12, 28))
    with pytest.raises(ValueError, match="child_inactive"):
        await manager.archive_child(child["id"])
        await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28))
    await manager.archive_child(child["id"], active=True)

    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 9))
    await hass.async_block_till_done()
    assert sub["status"] == STATUS_PENDING
    assert sub["snapshot"]["title"] == "Tidy"
    assert events[-1]["submission_id"] == sub["id"]
    assert events[-1]["points"] == 3
    with pytest.raises(ValueError, match="already_pending"):
        await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 10))
    await manager.reject_submission(sub["id"], "no", now=dt(2026, 12, 28, 10))
    sub2 = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 11))
    assert sub2["id"] != sub["id"]
    await manager.approve_submission(sub2["id"], 0, now=dt(2026, 12, 28, 12))
    with pytest.raises(ValueError, match="already_done"):
        await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 13))

    # inactive chore / archived chore / unscheduled
    await manager.set_chore_active(chore["id"], False)
    with pytest.raises(ValueError, match="chore_inactive"):
        await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 29))
    archived_chore = await manager.add_chore(child["id"], title="Old", points=1)
    await manager.archive_chore(archived_chore["id"])
    with pytest.raises(ValueError, match="chore_inactive"):
        await manager.submit_done(child["id"], archived_chore["id"], now=dt(2026, 12, 28))
    weekday = await manager.add_chore(
        child["id"], title="Bin", points=1, repeat=REPEAT_WEEKDAYS, weekdays=[1]
    )
    with pytest.raises(ValueError, match="not_scheduled_today"):
        await manager.submit_done(child["id"], weekday["id"], now=dt(2026, 12, 28))
    await manager.submit_done(child["id"], weekday["id"], now=dt(2026, 12, 29))


async def test_submit_daily_rules_and_pending_from_earlier_day(manager, child):
    daily = await manager.add_chore(child["id"], title="Dishes", points=2, repeat=REPEAT_DAILY)
    first = await manager.submit_done(child["id"], daily["id"], now=dt(2026, 12, 28, 9))
    with pytest.raises(ValueError, match="already_pending"):
        await manager.submit_done(child["id"], daily["id"], now=dt(2026, 12, 28, 10))
    # Next day: yesterday's pending still waits, new Done for today allowed
    second = await manager.submit_done(child["id"], daily["id"], now=dt(2026, 12, 29, 9))
    assert first["id"] != second["id"]
    assert first["snapshot"]["day"] == "2026-12-28"
    assert second["snapshot"]["day"] == "2026-12-29"
    await manager.approve_submission(second["id"], 0, now=dt(2026, 12, 29, 10))
    with pytest.raises(ValueError, match="already_done"):
        await manager.submit_done(child["id"], daily["id"], now=dt(2026, 12, 29, 11))
    # next day can submit again
    third = await manager.submit_done(child["id"], daily["id"], now=dt(2026, 12, 30, 9))
    assert third["snapshot"]["day"] == "2026-12-30"


async def test_template_chore_rules(manager, child):
    template = await manager.add_chore(
        child["id"],
        title="Take the dog out",
        points=2,
        repeat=REPEAT_TEMPLATE,
        due_date="2026-12-30",
        due_time="18:00",
        early_bonus=3,
        hide_after_due=True,
        weekdays=[0, 1],
    )
    assert template["repeat"] == REPEAT_TEMPLATE
    assert template["due_date"] is None
    assert template["due_time"] is None
    assert template["early_bonus"] == 0
    assert template["hide_after_due"] is False
    assert template["weekdays"] == []

    first = await manager.submit_done(child["id"], template["id"], now=dt(2026, 12, 28, 9))
    assert first["early_earned"] is False
    assert first["snapshot"]["early_bonus"] == 0
    assert first["snapshot"]["due_at"] is None
    with pytest.raises(ValueError, match="already_pending"):
        await manager.submit_done(child["id"], template["id"], now=dt(2026, 12, 28, 10))
    # One waiting Done at a time, even across days
    with pytest.raises(ValueError, match="already_pending"):
        await manager.submit_done(child["id"], template["id"], now=dt(2026, 12, 29, 9))
    waiting_page = manager.get_child_page_data(child, now=dt(2026, 12, 29, 9))
    assert waiting_page["chores"][0]["status"] == "waiting"
    # Reject: child can press again the same day
    await manager.reject_submission(first["id"], "no", now=dt(2026, 12, 28, 10))
    second = await manager.submit_done(child["id"], template["id"], now=dt(2026, 12, 28, 11))
    # Approve: pays points; child can press again the same day, no limit
    await manager.approve_submission(second["id"], 1, now=dt(2026, 12, 28, 12))
    assert pts.ledger_balance(manager.data, child["id"]) == 3
    third = await manager.submit_done(child["id"], template["id"], now=dt(2026, 12, 28, 12))
    await manager.approve_submission(third["id"], 0, now=dt(2026, 12, 28, 13))
    assert pts.ledger_balance(manager.data, child["id"]) == 5
    # Card stays after approval with today's count and the button again
    page = manager.get_child_page_data(child, now=dt(2026, 12, 28, 14))
    card = page["chores"][0]
    assert card["repeat"] == REPEAT_TEMPLATE
    assert card["status"] == "to_do"
    assert card["approved_today"] == 2
    assert card["due_at"] is None
    # Next day the card stays and the count resets
    next_day = manager.get_child_page_data(child, now=dt(2026, 12, 29, 9))
    card = next_day["chores"][0]
    assert card["status"] == "to_do"
    assert card["approved_today"] == 0


async def test_template_edit_clears_fields_and_keeps_snapshot(manager, child):
    chore = await manager.add_chore(
        child["id"],
        title="Tidy",
        points=2,
        repeat=REPEAT_DAILY,
        due_date="2026-12-30",
        due_time="18:00",
        early_bonus=1,
        hide_after_due=True,
    )
    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 17))
    assert sub["early_earned"] is True
    updated = await manager.update_chore(chore["id"], repeat=REPEAT_TEMPLATE)
    assert updated["due_date"] is None
    assert updated["due_time"] is None
    assert updated["early_bonus"] == 0
    assert updated["hide_after_due"] is False
    assert updated["weekdays"] == []
    # A waiting Done keeps its snapshot and early bonus
    stored = manager.data["submissions"][sub["id"]]
    assert stored["snapshot"]["early_bonus"] == 1
    assert stored["early_earned"] is True
    assert stored["snapshot"]["due_at"] is not None
    # Changing back starts the fields empty
    back = await manager.update_chore(chore["id"], repeat=REPEAT_DAILY)
    assert back["due_date"] is None
    assert back["due_time"] is None
    assert back["early_bonus"] == 0
    assert back["hide_after_due"] is False
    assert back["weekdays"] == []


async def test_snapshot_frozen_on_done(manager, child):
    chore = await manager.add_chore(child["id"], title="Tidy", points=3)
    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 9))
    await manager.update_chore(chore["id"], title="Changed", points=10)
    assert sub["snapshot"]["title"] == "Tidy"
    assert sub["snapshot"]["points"] == 3
    await manager.approve_submission(sub["id"], 0, now=dt(2026, 12, 28, 10))
    assert pts.ledger_balance(manager.data, child["id"]) == 3


async def test_approve_reject_rules_events_and_bonus(manager, child, hass):
    events = []
    hass.bus.async_listen(EVENT_APPROVED, lambda e: events.append(e.data))
    reject_events = []
    hass.bus.async_listen(EVENT_REJECTED, lambda e: reject_events.append(e.data))
    chore = await manager.add_chore(
        child["id"], title="Tidy", points=3, early_bonus=2, due_time="18:00"
    )
    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 17))
    assert sub["early_earned"] is True
    with pytest.raises(ValueError, match="unknown_submission"):
        await manager.approve_submission("nope", 0)
    with pytest.raises(ValueError, match="unknown_submission"):
        await manager.reject_submission("nope")
    with pytest.raises(ValueError, match="bad_bonus"):
        await manager.approve_submission(sub["id"], -1)
    approved = await manager.approve_submission(sub["id"], None, "parent", now=dt(2026, 12, 28, 19))
    await hass.async_block_till_done()
    assert approved["status"] == STATUS_APPROVED
    assert approved["bonus_points"] == 0
    # base 3 + early 2, no bonus
    assert pts.ledger_balance(manager.data, child["id"]) == 5
    assert events[-1]["points"] == 5
    assert events[-1]["bonus_points"] == 0
    with pytest.raises(AlreadyDecidedError, match="approved"):
        await manager.approve_submission(sub["id"], 0)
    with pytest.raises(AlreadyDecidedError, match="approved"):
        await manager.reject_submission(sub["id"], "too late")

    chore2 = await manager.add_chore(child["id"], title="Bins", points=1, repeat=REPEAT_DAILY)
    sub2 = await manager.submit_done(child["id"], chore2["id"], now=dt(2026, 12, 28, 9))
    rej = await manager.reject_submission(
        sub2["id"], "  messy  ", "parent", now=dt(2026, 12, 28, 10)
    )
    await hass.async_block_till_done()
    assert rej["status"] == STATUS_REJECTED
    assert rej["reject_reason"] == "messy"
    assert reject_events[-1]["reason"] == "messy"
    assert pts.ledger_balance(manager.data, child["id"]) == 5
    with pytest.raises(AlreadyDecidedError, match="rejected"):
        await manager.approve_submission(sub2["id"], 0)

    sub3 = await manager.submit_done(child["id"], chore2["id"], now=dt(2026, 12, 28, 11))
    await manager.approve_submission(sub3["id"], 4, "parent", now=dt(2026, 12, 28, 12))
    await hass.async_block_till_done()
    assert pts.ledger_balance(manager.data, child["id"]) == 10
    assert events[-1]["bonus_points"] == 4
    assert events[-1]["points"] == 5


async def test_adjust_points_and_minutes(manager, child):
    with pytest.raises(ValueError, match="unknown_child"):
        await manager.adjust_points("nope", 5)
    assert await manager.adjust_points(child["id"], 0) == 0
    assert manager.data["ledger"] == []
    assert await manager.adjust_points(child["id"], 6, "helped") == 6
    assert manager.data["ledger"][-1]["note"] == "helped"
    assert await manager.adjust_points(child["id"], -100, "take") == -6
    assert pts.ledger_balance(manager.data, child["id"]) == 0
    assert await manager.adjust_points(child["id"], -1) == 0

    assert await manager.adjust_minutes(child["id"], 0) == 0
    assert await manager.adjust_minutes(child["id"], 15, "bonus") == 15
    assert pts.minutes_pool(manager.data, child["id"]) == 15
    assert await manager.adjust_minutes(child["id"], -50) == -15
    assert pts.minutes_pool(manager.data, child["id"]) == 0
    assert await manager.adjust_minutes(child["id"], -5) == 0


async def test_buy_minutes_manager_rules(manager, child):
    with pytest.raises(ValueError, match="bad_pack"):
        await manager.buy_minutes(child["id"], 15)
    await manager.adjust_points(child["id"], 2)
    result = await manager.buy_minutes(child["id"], 10)
    assert result["price"] == 2
    assert result["minutes"] == 10
    assert pts.minutes_pool(manager.data, child["id"]) == 10
    assert pts.ledger_balance(manager.data, child["id"]) == 0
    with pytest.raises(pts.InsufficientPointsError):
        await manager.buy_minutes(child["id"], 20)
    with pytest.raises(ValueError, match="unknown_child"):
        await manager.buy_minutes("nope", 10)


async def test_update_settings_validation(manager, admin_user, child_user, second_admin_user):
    settings = await manager.update_settings(
        parents=[admin_user.id, second_admin_user.id],
        notify_devices=["mobile_app_a", "mobile_app_a"],
        minutes_per_point=3,
        approve_bonus=5,
    )
    assert settings["parents"] == [admin_user.id, second_admin_user.id]
    assert settings["notify_devices"] == ["mobile_app_a"]
    assert settings["minutes_per_point"] == 3
    assert settings["approve_bonus"] == 5
    with pytest.raises(ValueError, match="unknown_user"):
        await manager.update_settings(parents=["nope"])
    checked = await manager.update_settings(parents=[child_user.id, child_user.id])
    assert checked["parents"] == [child_user.id]
    with pytest.raises(ValueError, match="parents_required"):
        await manager.update_settings(parents=[])
    with pytest.raises(ValueError, match="bad_notify_devices"):
        await manager.update_settings(notify_devices="mobile_app_a")
    with pytest.raises(ValueError, match="bad_notify_devices"):
        await manager.update_settings(notify_devices=[1])
    with pytest.raises(ValueError, match="bad_rate"):
        await manager.update_settings(minutes_per_point=0)
    with pytest.raises(ValueError, match="bad_approve_bonus"):
        await manager.update_settings(approve_bonus=-1)
    assert await manager.update_settings() == manager.settings


async def test_update_settings_rejects_linked_child_as_parent(manager, child, child_user):
    with pytest.raises(ValueError, match="child_cannot_be_parent"):
        await manager.update_settings(parents=[child_user.id])
    system_user = next(
        user
        for user in await manager.hass.auth.async_get_users()
        if getattr(user, "system_generated", False)
    )
    with pytest.raises(ValueError, match="unknown_user"):
        await manager.update_settings(parents=[system_user.id])


async def test_child_page_data(manager, child, second_child):
    chore = await manager.add_chore(
        child["id"],
        title="Tidy",
        points=3,
        early_bonus=2,
        due_time="18:00",
        note="toys",
        icon="mdi:bed",
    )
    await manager.add_chore(child["id"], title="Off", points=1, active=False)
    await manager.add_chore(second_child["id"], title="Other", points=1)
    page = manager.get_child_page_data(child, now=dt(2026, 12, 28, 10))
    assert page["linked"] is True
    assert page["child"]["name"] == "Alex"
    assert page["points"] == 0
    assert page["minutes_left"] == 0
    assert page["time_is_up"] is True
    assert page["minutes_per_point"] == 5
    assert [p["minutes"] for p in page["buy_packs"]] == [10, 20, 30]
    assert [p["price"] for p in page["buy_packs"]] == [2, 4, 6]
    assert len(page["chores"]) == 1
    item = page["chores"][0]
    assert item["id"] == chore["id"]
    assert item["early_text"] == "+2 if done by 18:00"
    assert item["status"] == "to_do"
    assert item["due_at"] is not None
    # late status
    late_page = manager.get_child_page_data(child, now=dt(2026, 12, 28, 19))
    assert late_page["chores"][0]["status"] == "late"
    # waiting status
    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 10))
    waiting_page = manager.get_child_page_data(child, now=dt(2026, 12, 28, 11))
    assert waiting_page["chores"][0]["status"] == "waiting"
    assert len(waiting_page["waiting"]) == 1
    # approved: history + points
    await manager.approve_submission(sub["id"], 1, now=dt(2026, 12, 28, 12))
    approved_page = manager.get_child_page_data(child, now=dt(2026, 12, 28, 13))
    assert approved_page["chores"] == []
    assert approved_page["points"] == 6
    assert len(approved_page["history"]) == 1
    assert len(approved_page["ledger"]) == 3
    # rejected shown in history
    daily = await manager.add_chore(child["id"], title="Dishes", points=2, repeat=REPEAT_DAILY)
    s2 = await manager.submit_done(child["id"], daily["id"], now=dt(2026, 12, 28, 14))
    await manager.reject_submission(s2["id"], "again", now=dt(2026, 12, 28, 15))
    rejected_page = manager.get_child_page_data(child, now=dt(2026, 12, 28, 16))
    assert any(h["reject_reason"] == "again" for h in rejected_page["history"])
    assert [c["id"] for c in rejected_page["chores"]] == [daily["id"]]


async def test_parent_data(
    manager, child, second_child, admin_user, unlinked_user, notify_services
):
    chore = await manager.add_chore(child["id"], title="Tidy", points=3, repeat=REPEAT_DAILY)
    await manager.add_chore(child["id"], title="Archived", points=1)
    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 9))
    await manager.adjust_points(child["id"], 5, "note")
    await manager.update_settings(notify_devices=["mobile_app_phone_parent"])
    data = await manager.get_parent_data(now=dt(2026, 12, 28, 10))
    assert len(data["children"]) == 2
    child_row = next(c for c in data["children"] if c["id"] == child["id"])
    assert child_row["points"] == 5
    assert child_row["pending_count"] == 1
    assert data["waiting"][0]["child_name"] == "Alex"
    assert data["waiting"][0]["id"] == sub["id"]
    assert data["today"][0]["chores"][0]["status"] == "waiting"
    assert len(data["chores"]) == 2
    assert data["history"]
    assert any(u["id"] == unlinked_user.id for u in data["available_users"])
    assert data["settings"]["parents"] == [admin_user.id]
    assert data["settings"]["notify_devices"] == ["mobile_app_phone_parent"]
    assert "mobile_app_phone_parent" in data["settings"]["notify_devices_available"]
    assert data["approve_bonus"] == 2
    assert data["minutes_per_point"] == 5


async def test_parent_data_template_status(manager, child):
    template = await manager.add_chore(child["id"], title="Dog", points=2, repeat=REPEAT_TEMPLATE)
    data = await manager.get_parent_data(now=dt(2026, 12, 28, 9))
    item = next(c for c in data["today"][0]["chores"] if c["chore_id"] == template["id"])
    assert item["repeat"] == REPEAT_TEMPLATE
    assert item["status"] == "to_do"
    assert item["approved_today"] == 0
    sub = await manager.submit_done(child["id"], template["id"], now=dt(2026, 12, 28, 9))
    data = await manager.get_parent_data(now=dt(2026, 12, 28, 9))
    item = next(c for c in data["today"][0]["chores"] if c["chore_id"] == template["id"])
    assert item["status"] == "waiting"
    await manager.approve_submission(sub["id"], 0, now=dt(2026, 12, 28, 10))
    data = await manager.get_parent_data(now=dt(2026, 12, 28, 10))
    item = next(c for c in data["today"][0]["chores"] if c["chore_id"] == template["id"])
    assert item["status"] == "approved"
    assert item["approved_today"] == 1
    # Next day it shows to do again
    data = await manager.get_parent_data(now=dt(2026, 12, 29, 9))
    item = next(c for c in data["today"][0]["chores"] if c["chore_id"] == template["id"])
    assert item["status"] == "to_do"
    assert item["approved_today"] == 0


async def test_storage_survives_reload(hass, entry, admin_user, child_user):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    manager = hass.data[DOMAIN]["manager"]
    child = await manager.add_child(child_user.id, "Alex")
    chore = await manager.add_chore(child["id"], title="Tidy", points=3, repeat=REPEAT_DAILY)
    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 9))
    await manager.adjust_points(child["id"], 4, "note")
    await manager.adjust_minutes(child["id"], 25)
    await manager.update_settings(minutes_per_point=4, approve_bonus=3)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert DOMAIN not in hass.data
    assert not hass.services.has_service(DOMAIN, "approve")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    reloaded = hass.data[DOMAIN]["manager"]
    assert reloaded.data["settings"]["minutes_per_point"] == 4
    assert reloaded.data["settings"]["approve_bonus"] == 3
    assert sub["id"] in reloaded.data["submissions"]
    assert pts.ledger_balance(reloaded.data, child["id"]) == 4
    assert pts.minutes_pool(reloaded.data, child["id"]) == 25
    assert reloaded.data["children"][child["id"]]["name"] == "Alex"


async def test_midnight_signal_sent(manager, hass):
    from custom_components.family_chores.const import SIGNAL_UPDATED

    seen = []
    from homeassistant.helpers.dispatcher import async_dispatcher_connect

    unsub = async_dispatcher_connect(hass, SIGNAL_UPDATED, lambda: seen.append(1))
    await manager._async_midnight(dt(2026, 12, 29, 0))
    await hass.async_block_till_done()
    unsub()
    assert seen


async def test_update_chore_can_clear_optional_fields(manager, child):
    chore = await manager.add_chore(
        child["id"],
        title="Tidy",
        points=2,
        due_date="2026-12-30",
        due_time="18:00",
        early_bonus=1,
        hide_after_due=True,
        note="toys",
        icon="mdi:bed",
    )
    updated = await manager.update_chore(
        chore["id"],
        due_date=None,
        due_time=None,
        early_bonus=0,
        hide_after_due=False,
        note="",
        icon="",
    )
    assert updated["due_date"] is None
    assert updated["due_time"] is None
    assert updated["early_bonus"] == 0
    assert updated["hide_after_due"] is False
    assert updated["note"] == ""
    assert updated["icon"] == ""


async def test_input_length_limits(manager, child, child_user, second_child_user):
    with pytest.raises(ValueError, match="name_too_long"):
        await manager.update_child(child["id"], name="x" * 101)
    with pytest.raises(ValueError, match="name_too_long"):
        await manager.add_child(second_child_user.id, "y" * 101)
    with pytest.raises(ValueError, match="title_too_long"):
        await manager.add_chore(child["id"], title="t" * 201, points=1)
    with pytest.raises(ValueError, match="note_too_long"):
        await manager.add_chore(child["id"], title="Tidy", points=1, note="n" * 501)
    chore = await manager.add_chore(child["id"], title="Tidy", points=1)
    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 9))
    with pytest.raises(ValueError, match="reason_too_long"):
        await manager.reject_submission(sub["id"], "r" * 201, now=dt(2026, 12, 28, 10))
    assert manager.data["submissions"][sub["id"]]["status"] == STATUS_PENDING


async def test_parent_data_labels_earlier_waiting_and_credits(manager, child):
    chore = await manager.add_chore(child["id"], title="Dishes", points=2, repeat=REPEAT_DAILY)
    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 27, 9))
    await manager.adjust_minutes(child["id"], 15, "bonus")
    data = await manager.get_parent_data(now=dt(2026, 12, 28, 10))
    earlier = data["today"][0]["earlier_waiting"]
    assert len(earlier) == 1
    assert earlier[0]["id"] == sub["id"]
    assert earlier[0]["day"] == "2026-12-27"
    assert any(row["type"] == "credit" and row["minutes"] == 15 for row in data["history"])
