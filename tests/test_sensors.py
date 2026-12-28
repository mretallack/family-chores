"""Per-child sensors."""

from __future__ import annotations

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_send

from custom_components.family_chores.const import DOMAIN, SIGNAL_UPDATED
from custom_components.family_chores.day import day_str


def child_sensors(hass, child_id):
    return {
        state.entity_id: state
        for state in hass.states.async_all("sensor")
        if state.attributes.get("child_id") == child_id
    }


def by_suffix(states, suffix):
    return next(state for entity_id, state in states.items() if entity_id.endswith(suffix))


async def test_sensors_created_and_updated(manager, child, second_child, hass):
    await hass.async_block_till_done()
    states = child_sensors(hass, child["id"])
    assert len(states) == 4
    assert all(s.state == "0" for s in states.values())
    assert by_suffix(states, "_points").attributes["child_name"] == "Alex"
    assert by_suffix(states, "_points").attributes["over_minutes"] == 0
    assert {e.rsplit("_", 1)[-1] for e in states}  # entity ids resolved

    chore = await manager.add_chore(child["id"], title="Tidy", points=3)
    sub = await manager.submit_done(child["id"], chore["id"])
    await hass.async_block_till_done()
    states = child_sensors(hass, child["id"])
    assert by_suffix(states, "_pending_chores").state == "1"

    await manager.approve_submission(sub["id"], 0)
    await manager.adjust_minutes(child["id"], 12)
    await hass.async_block_till_done()
    states = child_sensors(hass, child["id"])
    assert by_suffix(states, "_points").state == "3"
    assert by_suffix(states, "_pending_chores").state == "0"
    assert by_suffix(states, "_screen_minutes_left").state == "12"

    second_states = child_sensors(hass, second_child["id"])
    assert len(second_states) == 4
    assert all(s.state == "0" for s in second_states.values())

    devices = dr.async_get(hass).devices
    matching = [d for d in devices.values() if (DOMAIN, child["id"]) in d.identifiers]
    assert len(matching) == 1
    assert matching[0].name == "Family Chores Alex"

    manager.data["screen_usage"].append(
        {
            "id": "u1",
            "child_id": child["id"],
            "minutes": 5,
            "over_minutes": 2,
            "day": day_str(),
        }
    )
    async_dispatcher_send(hass, SIGNAL_UPDATED)
    await hass.async_block_till_done()
    states = child_sensors(hass, child["id"])
    used = by_suffix(states, "_screen_minutes_used_today")
    assert used.state == "5"
    assert used.attributes["over_minutes"] == 2


async def test_sensor_handles_deleted_child(manager, child, hass):
    await hass.async_block_till_done()
    entity_id = by_suffix(child_sensors(hass, child["id"]), "_points").entity_id
    del manager.data["children"][child["id"]]
    async_dispatcher_send(hass, SIGNAL_UPDATED)
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "unknown"
