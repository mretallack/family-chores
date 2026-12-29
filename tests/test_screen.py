"""Screen-time tracking, pool maths, zero alerts and over minutes."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.util import dt as dt_util

from custom_components.family_chores import points as pts
from custom_components.family_chores.const import EVENT_SCREEN_TIME_ZERO


def dt(year, month, day, hour=12, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


async def test_screen_on_off_records_usage(manager, child, hass):
    await manager.update_settings(notify_devices=[])
    entity = "binary_sensor.phone_interactive"
    hass.states.async_set(entity, "off")
    child = await manager.update_child(child["id"], screen_entities=[entity])
    assert "binary_sensor.phone_interactive" in [
        e for c in manager.data["children"].values() for e in c["screen_entities"]
    ]
    await hass.async_block_till_done()
    trades = dt(2026, 12, 28, 9, 0)
    await manager.async_sync_screen_sessions(trades)
    assert manager.data["screen_sessions"] == {}

    # Turn on via state change at frozen-ish explicit times
    session = {
        child["id"]: {
            "started_at": trades.isoformat(),
            "last_at": trades.isoformat(),
            "entity_id": entity,
        }
    }
    manager.data["screen_sessions"].update(session)
    await manager.tick_screen_time(trades + timedelta(minutes=25))
    assert pts.total_used(manager.data, child["id"]) == 25
    assert pts.used_today(manager.data, child["id"], "2026-12-28") == 25
    row = manager.data["screen_usage"][-1]
    assert row["entity_id"] == entity
    assert row["minutes"] == 25
    assert row["over_minutes"] == 25  # no minutes bought
    # ticking again at same time adds nothing
    await manager.tick_screen_time(trades + timedelta(minutes=25))
    assert len(manager.data["screen_usage"]) == 1
    # close session records remainder
    await manager._close_session(child["id"], trades + timedelta(minutes=30))
    assert child["id"] not in manager.data["screen_sessions"]
    assert pts.total_used(manager.data, child["id"]) == 30
    assert manager._unsub_interval is None


async def test_state_change_events_start_and_stop_session(manager, child, hass):
    await manager.update_settings(notify_devices=[])
    entity = "binary_sensor.phone_interactive"
    hass.states.async_set(entity, "off")
    hass.states.async_set("binary_sensor.tablet_interactive", "off")
    await manager.update_child(
        child["id"], screen_entities=[entity, "binary_sensor.tablet_interactive"]
    )
    await hass.async_block_till_done()
    assert manager.data["screen_sessions"] == {}
    hass.states.async_set(entity, "on")
    await hass.async_block_till_done()
    assert child["id"] in manager.data["screen_sessions"]
    # second screen on counts once
    hass.states.async_set("binary_sensor.tablet_interactive", "on")
    await hass.async_block_till_done()
    assert len(manager.data["screen_sessions"]) == 1
    # first screen off while second still on keeps the session
    hass.states.async_set(entity, "off")
    await hass.async_block_till_done()
    assert child["id"] in manager.data["screen_sessions"]
    # file entity unrelated ignored
    hass.states.async_set("binary_sensor.other", "on")
    await hass.async_block_till_done()
    assert child["id"] in manager.data["screen_sessions"]
    # second screen off closes
    hass.states.async_set("binary_sensor.tablet_interactive", "off")
    await hass.async_block_till_done()
    assert manager.data["screen_sessions"] == {}
    assert manager._unsub_interval is None


async def test_unavailable_and_unknown_count_as_off(manager, child, hass):
    await manager.update_settings(notify_devices=[])
    entity = "binary_sensor.phone_interactive"
    hass.states.async_set(entity, "off")
    await manager.update_child(child["id"], screen_entities=[entity])
    hass.states.async_set(entity, STATE_UNAVAILABLE)
    await manager.async_sync_screen_sessions(dt(2026, 12, 28, 9))
    assert manager.data["screen_sessions"] == {}
    hass.states.async_set(entity, STATE_UNKNOWN)
    await manager.async_sync_screen_sessions(dt(2026, 12, 28, 9, 1))
    assert manager.data["screen_sessions"] == {}
    hass.states.async_set(entity, "on")
    await manager.async_sync_screen_sessions(dt(2026, 12, 28, 9, 2))
    assert child["id"] in manager.data["screen_sessions"]
    # turning unavailable closes and records
    hass.states.async_set(entity, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert manager.data["screen_sessions"] == {}


async def test_multiple_screens_overlap_counts_once(manager, child, hass):
    await manager.update_settings(notify_devices=[])
    hass.states.async_set("binary_sensor.one", "off")
    hass.states.async_set("binary_sensor.two", "off")
    await manager.update_child(
        child["id"], screen_entities=["binary_sensor.one", "binary_sensor.two"]
    )
    hass.states.async_set("binary_sensor.one", "on")
    hass.states.async_set("binary_sensor.two", "on")
    await hass.async_block_till_done()
    assert len(manager.data["screen_sessions"]) == 1
    await manager.tick_screen_time(dt(2026, 12, 28, 12, 10))
    # session started at real now, so only check there is one session and <= one row per day
    assert len(manager.data["screen_sessions"]) == 1


async def test_restart_resumes_open_session(hass, entry, admin_user, child_user):
    import importlib

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    manager = hass.data["family_chores"]["manager"]
    await manager.update_settings(notify_devices=[])
    child = await manager.add_child(child_user.id, "Alex")
    entity = "binary_sensor.phone_interactive"
    hass.states.async_set(entity, "on")
    await manager.update_child(child["id"], screen_entities=[entity])
    await hass.async_block_till_done()
    assert child["id"] in manager.data["screen_sessions"]
    started = manager.data["screen_sessions"][child["id"]]["started_at"]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    manager2 = hass.data["family_chores"]["manager"]
    # session restarted from persisted start; if entity is still on it resumes
    assert manager2.data["screen_sessions"][child["id"]]["started_at"] == started


async def test_midnight_split_and_delete_entity_while_on(manager, child, hass, freezer):
    freezer.move_to("2026-12-29 00:30:00+00:00")
    await manager.update_settings(notify_devices=[])
    entity = "binary_sensor.phone_interactive"
    hass.states.async_set(entity, "off")
    await manager.update_child(child["id"], screen_entities=[entity])
    await hass.async_block_till_done()
    # Start at 23:30 day 1 manually
    manager.data["screen_sessions"][child["id"]] = {
        "started_at": dt(2026, 12, 28, 23, 30).isoformat(),
        "last_at": dt(2026, 12, 28, 23, 30).isoformat(),
        "entity_id": entity,
    }
    await manager.tick_screen_time(dt(2026, 12, 29, 0, 30))
    days = [r["day"] for r in manager.data["screen_usage"]]
    assert days == ["2026-12-28", "2026-12-29"]
    assert [r["minutes"] for r in manager.data["screen_usage"]] == [30, 30]
    # Deleting entity while on closes and records
    await manager.update_child(child["id"], screen_entities=[])
    assert manager.data["screen_sessions"] == {}
    assert pts.total_used(manager.data, child["id"]) == 60


async def test_archive_child_closes_session(manager, child, hass):
    await manager.update_settings(notify_devices=[])
    entity = "binary_sensor.phone_interactive"
    hass.states.async_set(entity, "off")
    await manager.update_child(child["id"], screen_entities=[entity])
    hass.states.async_set(entity, "on")
    await hass.async_block_till_done()
    assert child["id"] in manager.data["screen_sessions"]
    await manager.archive_child(child["id"])
    assert manager.data["screen_sessions"] == {}
    assert manager._unsub_interval is None


async def test_zero_alert_fires_once_then_rearms(manager, child, notify_services, hass):
    await manager.update_settings(notify_devices=["mobile_app_phone_parent"])
    alerts = []
    hass.bus.async_listen(EVENT_SCREEN_TIME_ZERO, lambda e: alerts.append(e.data))
    entity = "binary_sensor.phone_interactive"
    hass.states.async_set(entity, "off")
    await manager.update_child(child["id"], screen_entities=[entity])
    hass.states.async_set(entity, "on")
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    assert len(alerts) == 1
    assert alerts[0]["child_id"] == child["id"]
    assert alerts[0]["name"] == "Alex"
    calls = notify_services["mobile_app_phone_parent"].await_args_list
    assert len(calls) == 1
    assert "used all screen time" in calls[0].args[0].data["message"]
    # Usage while still zero does not repeat the alert
    manager.data["screen_sessions"][child["id"]] = {
        "started_at": dt(2026, 12, 28, 9).isoformat(),
        "last_at": dt(2026, 12, 28, 9).isoformat(),
        "entity_id": entity,
    }
    await manager.tick_screen_time(dt(2026, 12, 28, 9, 5))
    await hass.async_block_till_done()
    assert len(alerts) == 1
    # Adding minutes re-arms; using them up alerts again
    await manager.adjust_minutes(child["id"], 10)
    assert manager.data["children"][child["id"]]["zero_alert_armed"] is True
    await manager.tick_screen_time(dt(2026, 12, 28, 9, 20))
    await hass.async_block_till_done()
    assert len(alerts) == 2


async def test_over_minutes_and_used_today(manager, child, hass):
    await manager.update_settings(notify_devices=[])
    entity = "binary_sensor.phone_interactive"
    hass.states.async_set(entity, "off")
    await manager.update_child(child["id"], screen_entities=[entity])
    await hass.async_block_till_done()
    manager.data["screen_sessions"][child["id"]] = {
        "started_at": dt(2026, 12, 28, 9).isoformat(),
        "last_at": dt(2026, 12, 28, 9).isoformat(),
        "entity_id": entity,
    }
    await manager.tick_screen_time(dt(2026, 12, 28, 9, 10))
    row = manager.data["screen_usage"][0]
    assert row["minutes"] == 10
    assert row["over_minutes"] == 10  # pool was 0
    page = manager.get_child_page_data(child, now=dt(2026, 12, 28, 10))
    assert page["time_is_up"] is True
    assert page["over_minutes"] == 10
    assert page["used_today"] == 10
    assert page["minutes_left"] == 0
    # Buy 10 minutes: pool 10, prior over minutes stay recorded
    await manager.adjust_points(child["id"], 2)
    await manager.buy_minutes(child["id"], 10)
    assert pts.minutes_pool(manager.data, child["id"]) == 10
    assert pts.total_over(manager.data, child["id"]) == 10
    # Tick another 4 minutes uses pool
    await manager.tick_screen_time(dt(2026, 12, 28, 9, 14))
    assert pts.minutes_pool(manager.data, child["id"]) == 6
    assert manager.data["screen_usage"][-1]["over_minutes"] == 0


async def test_tick_removes_stale_session_and_timer(manager, child, hass):
    await manager.update_settings(notify_devices=[])
    manager.data["screen_sessions"]["ghost"] = {
        "started_at": dt(2026, 12, 28, 9).isoformat(),
        "last_at": dt(2026, 12, 28, 9).isoformat(),
        "entity_id": "binary_sensor.x",
    }
    await manager.tick_screen_time(dt(2026, 12, 28, 9, 5))
    assert "ghost" not in manager.data["screen_sessions"]
    assert manager._unsub_interval is None


async def test_inactive_child_events_ignored_and_missing_child_session(manager, child, hass):
    await manager.update_settings(notify_devices=[])
    entity = "binary_sensor.phone_interactive"
    hass.states.async_set(entity, "off")
    await manager.update_child(child["id"], screen_entities=[entity])
    await manager.archive_child(child["id"])
    hass.states.async_set(entity, "on")
    await hass.async_block_till_done()
    assert manager.data["screen_sessions"] == {}
    # Session for deleted child closes cleanly
    manager.data["screen_sessions"]["ghost"] = {
        "started_at": dt(2026, 12, 28, 9).isoformat(),
        "last_at": dt(2026, 12, 28, 9).isoformat(),
        "entity_id": entity,
    }
    await manager._close_session("ghost", dt(2026, 12, 28, 9, 5))
    assert "ghost" not in manager.data["screen_sessions"]
