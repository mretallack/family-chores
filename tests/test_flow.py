"""Full-flow integration test: Done -> notify -> approve -> buy -> screen -> report."""

from __future__ import annotations

from datetime import datetime

from homeassistant.util import dt as dt_util

from custom_components.family_chores import points as pts
from custom_components.family_chores.const import (
    ACTION_APPROVE,
    ACTION_APPROVE_BONUS,
    EVENT_APPROVED,
    EVENT_REJECTED,
    EVENT_SCREEN_TIME_ZERO,
    EVENT_SUBMITTED,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REJECTED,
)


def dt(year, month, day, hour=12, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


def child_sensor_state(hass, child_id, suffix):
    for state in hass.states.async_all("sensor"):
        if state.attributes.get("child_id") == child_id and state.entity_id.endswith(suffix):
            return state.state
    raise AssertionError(f"sensor {suffix} not found")


async def test_full_flow(manager, admin_user, child_user, child, notify_services, hass, freezer):
    freezer.move_to("2026-12-28 10:00:00+00:00")
    await manager.update_settings(notify_devices=["mobile_app_phone_parent"], approve_bonus=2)
    entity = "binary_sensor.phone_interactive"
    hass.states.async_set(entity, "off")
    await manager.update_child(child["id"], screen_entities=[entity])
    await hass.async_block_till_done()

    events = {"submitted": [], "approved": [], "rejected": [], "zero": []}
    hass.bus.async_listen(EVENT_SUBMITTED, lambda e: events["submitted"].append(e.data))
    hass.bus.async_listen(EVENT_APPROVED, lambda e: events["approved"].append(e.data))
    hass.bus.async_listen(EVENT_REJECTED, lambda e: events["rejected"].append(e.data))
    hass.bus.async_listen(EVENT_SCREEN_TIME_ZERO, lambda e: events["zero"].append(e.data))

    chore = await manager.add_chore(
        child["id"], title="Tidy room", points=3, early_bonus=2, due_time="18:00", repeat="daily"
    )
    # Child presses Done before due time
    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 10))
    await hass.async_block_till_done()
    assert sub["status"] == STATUS_PENDING
    assert pts.ledger_balance(manager.data, child["id"]) == 0  # no points before approval
    assert events["submitted"]
    payload = notify_services["mobile_app_phone_parent"].await_args_list[0].args[0].data
    assert payload["data"]["actions"][0]["action"] == f"{ACTION_APPROVE}:{sub['id']}"
    assert payload["data"]["actions"][1]["action"] == f"{ACTION_APPROVE_BONUS}:{sub['id']}:2"
    assert child_sensor_state(hass, child["id"], "_pending_chores") == "1"
    assert child_sensor_state(hass, child["id"], "_points") == "0"

    # Parent approves with +2 bonus
    await manager.approve_submission(sub["id"], 2, admin_user.id, now=dt(2026, 12, 28, 11))
    await hass.async_block_till_done()
    assert sub["status"] == STATUS_APPROVED
    assert pts.ledger_balance(manager.data, child["id"]) == 7  # 3 + 2 early + 2 bonus
    assert events["approved"][-1]["points"] == 7
    assert child_sensor_state(hass, child["id"], "_points") == "7"
    assert child_sensor_state(hass, child["id"], "_pending_chores") == "0"

    # Child buys 10 minutes for 2 points
    result = await manager.buy_minutes(child["id"], 10, now=dt(2026, 12, 28, 12))
    await hass.async_block_till_done()
    assert result["price"] == 2
    assert pts.ledger_balance(manager.data, child["id"]) == 5
    assert child_sensor_state(hass, child["id"], "_screen_minutes_left") == "10"

    # Screen turns on at 12:00, tick to 12:10 uses all 10 minutes -> zero alert
    freezer.move_to("2026-12-28 12:00:00+00:00")
    hass.states.async_set(entity, "on")
    await hass.async_block_till_done()
    await manager.tick_screen_time(dt(2026, 12, 28, 12, 10))
    await hass.async_block_till_done()
    assert events["zero"] and events["zero"][-1]["child_id"] == child["id"]
    assert child_sensor_state(hass, child["id"], "_screen_minutes_left") == "0"
    assert child_sensor_state(hass, child["id"], "_screen_minutes_used_today") == "10"
    page = manager.get_child_page_data(child, now=dt(2026, 12, 28, 12, 10))
    assert page["time_is_up"] is True
    assert page["over_minutes"] == 0

    # 5 more minutes are over minutes
    await manager.tick_screen_time(dt(2026, 12, 28, 12, 15))
    await hass.async_block_till_done()
    page = manager.get_child_page_data(child, now=dt(2026, 12, 28, 12, 15))
    assert page["over_minutes"] == 5
    assert page["used_today"] == 15
    # Stop screen
    freezer.move_to("2026-12-28 12:15:00+00:00")
    hass.states.async_set(entity, "off")
    await hass.async_block_till_done()

    # Report reflects the day
    report = manager.get_report(child["id"], "this_week", now=dt(2026, 12, 28, 13))
    summary = report["summary"]
    assert summary["chores_approved"] == 1
    assert summary["points_earned"] == 7
    assert summary["points_spent"] == 2
    assert summary["points_balance"] == 5
    assert summary["minutes_bought"] == 10
    assert summary["minutes_used"] == 15
    assert summary["over_minutes"] == 5

    # Reject -> retry -> approve path with no points before approval
    chore2 = await manager.add_chore(child["id"], title="Dishes", points=2)
    sub2 = await manager.submit_done(child["id"], chore2["id"], now=dt(2026, 12, 28, 13))
    await manager.reject_submission(
        sub2["id"], "still dirty", admin_user.id, now=dt(2026, 12, 28, 14)
    )
    await hass.async_block_till_done()
    assert events["rejected"]
    assert pts.ledger_balance(manager.data, child["id"]) == 5
    retry = await manager.submit_done(child["id"], chore2["id"], now=dt(2026, 12, 28, 15))
    assert retry["id"] != sub2["id"]
    assert retry["status"] == STATUS_PENDING
    assert pts.ledger_balance(manager.data, child["id"]) == 5
    await manager.approve_submission(retry["id"], 0, admin_user.id, now=dt(2026, 12, 28, 16))
    await hass.async_block_till_done()
    assert pts.ledger_balance(manager.data, child["id"]) == 7
    # Two Done notifications: original + retry
    calls = notify_services["mobile_app_phone_parent"].await_args_list
    messages = [c.args[0].data.get("message") for c in calls]
    assert sum(1 for m in messages if m.startswith("Dishes")) == 2
    assert any("used all screen time" in m for m in messages)
