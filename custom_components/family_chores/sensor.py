"""Sensors per child."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import points as pts
from .api import get_manager
from .const import DOMAIN, SIGNAL_UPDATED, STATUS_PENDING
from .day import day_str

KINDS = {
    "points": "Points",
    "pending": "Pending chores",
    "minutes_left": "Screen minutes left",
    "used_today": "Screen minutes used today",
}


async def async_setup_entry(
    hass: HomeAssistant, entry: Any, async_add_entities: AddEntitiesCallback
) -> None:
    """Create sensors for every child."""
    manager = get_manager(hass)
    if manager is None:
        return
    entities: list[ChildSensor] = []
    known_children: set[str] = set()

    def add_children() -> None:
        new_entities = []
        for child_id, child in manager.data["children"].items():
            if child_id in known_children:
                continue
            known_children.add(child_id)
            for kind in KINDS:
                new_entities.append(ChildSensor(manager, child_id, kind))
        if new_entities:
            entities.extend(new_entities)
            async_add_entities(new_entities)

    add_children()

    @callback
    def on_update() -> None:
        add_children()
        for entity in list(entities):
            if entity.hass is not None:
                entity.async_write_ha_state()

    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_UPDATED, on_update))


class ChildSensor(SensorEntity):
    """A read-only number for one child."""

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, manager, child_id: str, kind: str) -> None:
        self._manager = manager
        self._child_id = child_id
        self._kind = kind
        self._attr_unique_id = f"{DOMAIN}_{child_id}_{kind}"
        self._attr_name = KINDS[kind]
        self._attr_icon = {
            "points": "mdi:star-circle",
            "pending": "mdi:clipboard-clock",
            "minutes_left": "mdi:timer-sand",
            "used_today": "mdi:phone-clock",
        }.get(kind)

    @property
    def _child(self) -> dict[str, Any] | None:
        return self._manager.data["children"].get(self._child_id)

    @property
    def device_info(self) -> DeviceInfo | None:
        child = self._child
        if child is None:
            return None
        return DeviceInfo(
            identifiers={(DOMAIN, self._child_id)},
            name=f"Family Chores {child.get('name', 'Child')}",
            manufacturer="Family Chores",
        )

    @property
    def native_value(self) -> int | None:
        child = self._child
        if child is None:
            return None
        data = self._manager.data
        if self._kind == "points":
            return pts.ledger_balance(data, self._child_id)
        if self._kind == "pending":
            return sum(
                1
                for s in data["submissions"].values()
                if s.get("child_id") == self._child_id and s.get("status") == STATUS_PENDING
            )
        if self._kind == "minutes_left":
            return pts.minutes_pool(data, self._child_id)
        if self._kind == "used_today":
            return pts.used_today(data, self._child_id, day_str())
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        child = self._child
        if child is None:
            return {}
        data = self._manager.data
        return {
            "child_id": self._child_id,
            "child_name": child.get("name"),
            "over_minutes": pts.total_over(data, self._child_id),
        }
