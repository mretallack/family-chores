"""Parent notifications and notification actions."""

from __future__ import annotations

from datetime import datetime

from homeassistant.core import Context
from homeassistant.util import dt as dt_util

from custom_components.family_chores import points as pts
from custom_components.family_chores.const import (
    ACTION_APPROVE,
    ACTION_APPROVE_BONUS,
    ACTION_REJECT,
    EVENT_MOBILE_APP_ACTION,
    REPEAT_ONCE,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REJECTED,
)


def dt(year, month, day, hour=12, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


def notify_payloads(notify_services, name):
    mock = notify_services[name]
    payloads = []
    for call in mock.await_args_list:
        data = call.args[0].data
        payloads.append(data)
    return payloads


async def test_notify_device_discovery_and_fanout(manager, notify_services, child):
    await manager.update_settings(
        notify_devices=["mobile_app_phone_parent", "mobile_app_missing", "mobile_app_tablet_parent"]
    )
    available = manager.notify_devices_available()
    assert available == ["mobile_app_phone_parent", "mobile_app_tablet_parent"]
    await manager.async_notify_parents("Hello", "World", {"tag": "x"})
    await manager.hass.async_block_till_done()
    for name in ("mobile_app_phone_parent", "mobile_app_tablet_parent"):
        payloads = notify_payloads(notify_services, name)
        assert len(payloads) == 1
        assert payloads[0]["title"] == "Hello"
        assert payloads[0]["message"] == "World"
        assert payloads[0]["data"] == {"tag": "x"}
    # Unticked devices get nothing
    await manager.update_settings(notify_devices=["mobile_app_phone_parent"])
    await manager.async_notify_parents("Again", "Once")
    await manager.hass.async_block_till_done()
    assert len(notify_payloads(notify_services, "mobile_app_phone_parent")) == 2
    assert len(notify_payloads(notify_services, "mobile_app_tablet_parent")) == 1


async def test_done_notification_actions_and_ticked_only(
    manager, notify_services, child, second_child
):
    await manager.update_settings(notify_devices=["mobile_app_phone_parent"], approve_bonus=3)
    chore = await manager.add_chore(
        child["id"], title="Tidy room", points=3, early_bonus=2, due_time="18:00"
    )
    other = await manager.add_chore(second_child["id"], title="Other", points=1)
    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 10))
    await manager.hass.async_block_till_done()
    payloads = notify_payloads(notify_services, "mobile_app_phone_parent")
    assert len(payloads) == 1
    payload = payloads[0]
    assert "Alex" in payload["title"]
    assert "Tidy room" in payload["message"]
    assert "3" in payload["message"]
    assert "early bonus +2" in payload["message"]
    actions = payload["data"]["actions"]
    assert [a["title"] for a in actions] == ["Approve", "Approve +3", "Reject"]
    assert actions[0]["action"] == f"{ACTION_APPROVE}:{sub['id']}"
    assert actions[1]["action"] == f"{ACTION_APPROVE_BONUS}:{sub['id']}:3"
    assert actions[2]["action"] == f"{ACTION_REJECT}:{sub['id']}"
    assert payload["data"]["tag"] == f"family_chores_{sub['id']}"
    assert notify_payloads(notify_services, "mobile_app_tablet_parent") == []

    # Retry after reject sends another notification for the new submission
    await manager.reject_submission(sub["id"], "Again", "parent", now=dt(2026, 12, 28, 11))
    sub2 = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 12))
    await manager.hass.async_block_till_done()
    payloads = notify_payloads(notify_services, "mobile_app_phone_parent")
    assert len(payloads) == 2
    assert payloads[1]["data"]["actions"][0]["action"] == f"{ACTION_APPROVE}:{sub2['id']}"

    # Other child's submission is independent
    sub_other = await manager.submit_done(second_child["id"], other["id"], now=dt(2026, 12, 28, 10))
    await manager.hass.async_block_till_done()
    assert sub_other["id"] != sub["id"]
    assert len(notify_payloads(notify_services, "mobile_app_phone_parent")) == 3


async def test_done_notification_without_early_bonus(manager, notify_services, child):
    await manager.update_settings(notify_devices=["mobile_app_phone_parent"])
    chore = await manager.add_chore(child["id"], title="Dishes", points=2)
    await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 10))
    await manager.hass.async_block_till_done()
    payload = notify_payloads(notify_services, "mobile_app_phone_parent")[0]
    assert "early" not in payload["message"]
    assert "Dishes (+2 points)" in payload["message"]


async def test_mobile_action_approve_and_bonus(manager, admin_user, child, hass):
    chore = await manager.add_chore(
        child["id"], title="Tidy", points=3, early_bonus=2, due_time="18:00"
    )
    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 10))
    hass.bus.async_fire(
        EVENT_MOBILE_APP_ACTION,
        {"action": f"{ACTION_APPROVE_BONUS}:{sub['id']}:3"},
        context=Context(user_id=admin_user.id),
    )
    await hass.async_block_till_done()
    assert manager.data["submissions"][sub["id"]]["status"] == STATUS_APPROVED
    assert manager.data["submissions"][sub["id"]]["bonus_points"] == 3
    assert pts.ledger_balance(manager.data, child["id"]) == 8


async def test_mobile_action_approve_plain_and_reject(manager, admin_user, child, hass):
    chore = await manager.add_chore(child["id"], title="Tidy", points=3, repeat=REPEAT_ONCE)
    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 10))
    hass.bus.async_fire(
        EVENT_MOBILE_APP_ACTION,
        {"action": f"{ACTION_APPROVE}:{sub['id']}"},
        context=Context(user_id=admin_user.id),
    )
    await hass.async_block_till_done()
    assert manager.data["submissions"][sub["id"]]["status"] == STATUS_APPROVED
    assert manager.data["submissions"][sub["id"]]["bonus_points"] == 0

    chore2 = await manager.add_chore(child["id"], title="Bins", points=1, repeat=REPEAT_ONCE)
    sub2 = await manager.submit_done(child["id"], chore2["id"], now=dt(2026, 12, 28, 10))
    hass.bus.async_fire(
        EVENT_MOBILE_APP_ACTION,
        {"action": f"{ACTION_REJECT}:{sub2['id']}"},
    )
    await hass.async_block_till_done()
    assert manager.data["submissions"][sub2["id"]]["status"] == STATUS_REJECTED


async def test_mobile_action_ignores_non_parent_and_bad_actions(
    manager, admin_user, child, child_user, hass
):
    chore = await manager.add_chore(child["id"], title="Tidy", points=3)
    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 10))
    # Child context is ignored
    hass.bus.async_fire(
        EVENT_MOBILE_APP_ACTION,
        {"action": f"{ACTION_APPROVE}:{sub['id']}"},
        context=Context(user_id=child_user.id),
    )
    # Unknown action and malformed bonus are ignored
    hass.bus.async_fire(
        EVENT_MOBILE_APP_ACTION,
        {"action": "something_else"},
        context=Context(user_id=admin_user.id),
    )
    hass.bus.async_fire(
        EVENT_MOBILE_APP_ACTION,
        {"action": f"{ACTION_APPROVE_BONUS}:{sub['id']}"},
        context=Context(user_id=admin_user.id),
    )
    hass.bus.async_fire(EVENT_MOBILE_APP_ACTION, {}, context=Context(user_id=admin_user.id))
    await hass.async_block_till_done()
    assert manager.data["submissions"][sub["id"]]["status"] == STATUS_PENDING


async def test_mobile_action_stale_and_already_decided(manager, admin_user, child, hass):
    chore = await manager.add_chore(child["id"], title="Tidy", points=3)
    sub = await manager.submit_done(child["id"], chore["id"], now=dt(2026, 12, 28, 10))
    await manager.approve_submission(sub["id"], 0, admin_user.id, now=dt(2026, 12, 28, 11))
    hass.bus.async_fire(
        EVENT_MOBILE_APP_ACTION,
        {"action": f"{ACTION_APPROVE}:{sub['id']}"},
        context=Context(user_id=admin_user.id),
    )
    await hass.async_block_till_done()
    assert manager.data["submissions"][sub["id"]]["status"] == STATUS_APPROVED
    assert pts.ledger_balance(manager.data, child["id"]) == 3
    # Unknown submission is ignored cleanly
    hass.bus.async_fire(
        EVENT_MOBILE_APP_ACTION,
        {"action": f"{ACTION_APPROVE}:missing"},
        context=Context(user_id=admin_user.id),
    )
    await hass.async_block_till_done()
    # Direct handler path with already decided rejects too
    await manager._handle_action("reject", sub["id"], admin_user.id, None)
    assert manager.data["submissions"][sub["id"]]["status"] == STATUS_APPROVED
