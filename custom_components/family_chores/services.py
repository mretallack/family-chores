"""Service definitions for Family Chores."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError

from .api import get_manager
from .const import DOMAIN

OPTIONAL_CHORE_FIELDS = {
    vol.Optional("early_bonus"): vol.Coerce(int),
    vol.Optional("repeat"): str,
    vol.Optional("weekdays"): [vol.Coerce(int)],
    vol.Optional("due_date"): vol.Any(str, None),
    vol.Optional("due_time"): vol.Any(str, None),
    vol.Optional("hide_after_due"): bool,
    vol.Optional("note"): str,
    vol.Optional("icon"): str,
    vol.Optional("active"): bool,
}

APPROVE_SCHEMA = vol.Schema(
    {
        vol.Required("submission_id"): str,
        vol.Optional("bonus_points"): vol.Coerce(int),
    }
)
REJECT_SCHEMA = vol.Schema(
    {
        vol.Required("submission_id"): str,
        vol.Optional("reason"): vol.Any(str, None),
    }
)
ADD_CHORE_SCHEMA = vol.Schema(
    {
        vol.Required("child_id"): str,
        vol.Required("title"): str,
        vol.Required("points"): vol.Coerce(int),
        **OPTIONAL_CHORE_FIELDS,
    }
)
EDIT_CHORE_SCHEMA = vol.Schema(
    {
        vol.Required("chore_id"): str,
        vol.Optional("title"): str,
        vol.Optional("points"): vol.Coerce(int),
        **OPTIONAL_CHORE_FIELDS,
    }
)
ADJUST_POINTS_SCHEMA = vol.Schema(
    {
        vol.Required("child_id"): str,
        vol.Required("delta"): vol.Coerce(int),
        vol.Optional("reason"): str,
    }
)
ADJUST_MINUTES_SCHEMA = vol.Schema(
    {
        vol.Required("child_id"): str,
        vol.Required("delta"): vol.Coerce(int),
        vol.Optional("reason"): str,
    }
)
SUBMIT_DONE_SCHEMA = vol.Schema({vol.Required("chore_id"): str})
BUY_MINUTES_SCHEMA = vol.Schema({vol.Required("minutes"): vol.Coerce(int)})


def _manager_for_call(hass: HomeAssistant, call: ServiceCall):
    manager = get_manager(hass)
    if manager is None:
        raise HomeAssistantError("Family Chores is not loaded")
    return manager


def _require_parent(manager, call: ServiceCall) -> None:
    user_id = call.context.user_id
    if user_id is not None and not manager.is_parent(user_id):
        raise HomeAssistantError("unauthorized")


def _child_for_call(manager, call: ServiceCall):
    child = manager.child_for_user(call.context.user_id)
    if child is None:
        raise HomeAssistantError("unauthorized")
    return child


async def _handle_approve(hass: HomeAssistant, call: ServiceCall) -> None:
    manager = _manager_for_call(hass, call)
    _require_parent(manager, call)
    await manager.approve_submission(
        call.data["submission_id"], call.data.get("bonus_points"), call.context.user_id
    )


async def _handle_reject(hass: HomeAssistant, call: ServiceCall) -> None:
    manager = _manager_for_call(hass, call)
    _require_parent(manager, call)
    await manager.reject_submission(
        call.data["submission_id"], call.data.get("reason"), call.context.user_id
    )


async def _handle_add_chore(hass: HomeAssistant, call: ServiceCall) -> None:
    manager = _manager_for_call(hass, call)
    _require_parent(manager, call)
    fields = {k: v for k, v in call.data.items() if k not in ("child_id",)}
    await manager.add_chore(call.data["child_id"], **fields)


async def _handle_edit_chore(hass: HomeAssistant, call: ServiceCall) -> None:
    manager = _manager_for_call(hass, call)
    _require_parent(manager, call)
    fields = {k: v for k, v in call.data.items() if k not in ("chore_id",)}
    await manager.update_chore(call.data["chore_id"], **fields)


async def _handle_adjust_points(hass: HomeAssistant, call: ServiceCall) -> None:
    manager = _manager_for_call(hass, call)
    _require_parent(manager, call)
    await manager.adjust_points(call.data["child_id"], call.data["delta"], call.data.get("reason"))


async def _handle_adjust_minutes(hass: HomeAssistant, call: ServiceCall) -> None:
    manager = _manager_for_call(hass, call)
    _require_parent(manager, call)
    await manager.adjust_minutes(call.data["child_id"], call.data["delta"], call.data.get("reason"))


async def _handle_submit_done(hass: HomeAssistant, call: ServiceCall) -> None:
    manager = _manager_for_call(hass, call)
    child = _child_for_call(manager, call)
    await manager.submit_done(child["id"], call.data["chore_id"])


async def _handle_buy_minutes(hass: HomeAssistant, call: ServiceCall) -> None:
    manager = _manager_for_call(hass, call)
    child = _child_for_call(manager, call)
    await manager.buy_minutes(child["id"], call.data["minutes"])


async def async_register_services(hass: HomeAssistant) -> None:
    """Register Family Chores services once."""
    entries = [
        ("approve", _handle_approve, APPROVE_SCHEMA),
        ("reject", _handle_reject, REJECT_SCHEMA),
        ("add_chore", _handle_add_chore, ADD_CHORE_SCHEMA),
        ("edit_chore", _handle_edit_chore, EDIT_CHORE_SCHEMA),
        ("adjust_points", _handle_adjust_points, ADJUST_POINTS_SCHEMA),
        ("adjust_minutes", _handle_adjust_minutes, ADJUST_MINUTES_SCHEMA),
        ("submit_done", _handle_submit_done, SUBMIT_DONE_SCHEMA),
        ("buy_minutes", _handle_buy_minutes, BUY_MINUTES_SCHEMA),
    ]
    for name, handler, schema in entries:
        if hass.services.has_service(DOMAIN, name):
            continue

        async def _handler(call: ServiceCall, _fn=handler) -> None:
            try:
                await _fn(hass, call)
            except ValueError as err:
                raise HomeAssistantError(str(err)) from err

        hass.services.async_register(DOMAIN, name, _handler, schema=schema)


def async_unregister_services(hass: HomeAssistant) -> None:
    """Unregister Family Chores services."""
    for name in (
        "approve",
        "reject",
        "add_chore",
        "edit_chore",
        "adjust_points",
        "adjust_minutes",
        "submit_done",
        "buy_minutes",
    ):
        if hass.services.has_service(DOMAIN, name):
            hass.services.async_remove(DOMAIN, name)
