"""WebSocket commands for Family Chores."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN, SIGNAL_UPDATED
from .manager import AlreadyDecidedError, FamilyChoresManager, PermissionDenied
from .points import InsufficientPointsError


def get_manager(hass: HomeAssistant) -> FamilyChoresManager | None:
    """Return the loaded manager, if any."""
    return (hass.data.get(DOMAIN) or {}).get("manager")


def _send_error(connection, msg, err: Exception) -> None:
    message = str(err) or err.__class__.__name__
    if isinstance(err, PermissionDenied):
        connection.send_error(msg["id"], "unauthorized", message)
    elif isinstance(err, InsufficientPointsError):
        connection.send_error(msg["id"], "insufficient_points", message)
    elif isinstance(err, AlreadyDecidedError):
        connection.send_error(msg["id"], "already_decided", f"already {message}")
    else:
        code = message.split()[0].strip("'\"") if message.split() else "error"
        connection.send_error(msg["id"], code, message)


def _parent_manager(hass: HomeAssistant, connection, msg) -> FamilyChoresManager | None:
    manager = get_manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Family Chores is not loaded")
        return None
    if not manager.is_parent(getattr(connection.user, "id", None)):
        connection.send_error(msg["id"], "unauthorized", "parent only")
        return None
    return manager


@websocket_api.websocket_command({"type": f"{DOMAIN}/get_child_page"})
@websocket_api.async_response
async def ws_get_child_page(hass, connection, msg) -> None:
    """Return the child page data for the logged-in child user."""
    manager = get_manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Family Chores is not loaded")
        return
    child = manager.child_for_user(getattr(connection.user, "id", None))
    if child is None:
        connection.send_result(msg["id"], {"linked": False})
        return
    connection.send_result(msg["id"], manager.get_child_page_data(child))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/submit_done",
        vol.Required("chore_id"): str,
    }
)
@websocket_api.async_response
async def ws_submit_done(hass, connection, msg) -> None:
    """Child presses Done on their own chore."""
    manager = get_manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Family Chores is not loaded")
        return
    child = manager.child_for_user(getattr(connection.user, "id", None))
    if child is None:
        connection.send_error(msg["id"], "unauthorized", "no linked child")
        return
    try:
        submission = await manager.submit_done(child["id"], msg["chore_id"])
    except Exception as err:  # noqa: BLE001 - converted to websocket error
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], {"submission": manager._submission_view(submission)})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/buy_minutes",
        vol.Required("minutes"): vol.All(vol.Coerce(int), vol.Range(min=1)),
    }
)
@websocket_api.async_response
async def ws_buy_minutes(hass, connection, msg) -> None:
    """Child buys a screen-time pack."""
    manager = get_manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Family Chores is not loaded")
        return
    child = manager.child_for_user(getattr(connection.user, "id", None))
    if child is None:
        connection.send_error(msg["id"], "unauthorized", "no linked child")
        return
    try:
        result = await manager.buy_minutes(child["id"], msg["minutes"])
    except Exception as err:  # noqa: BLE001
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({"type": f"{DOMAIN}/get_parent_data"})
@websocket_api.async_response
async def ws_get_parent_data(hass, connection, msg) -> None:
    """Return all parent dashboard data."""
    manager = _parent_manager(hass, connection, msg)
    if manager is None:
        return
    connection.send_result(msg["id"], await manager.get_parent_data())


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/add_child",
        vol.Required("ha_user_id"): str,
        vol.Optional("name"): str,
        vol.Optional("colour"): str,
        vol.Optional("icon"): str,
        vol.Optional("screen_entities"): [str],
    }
)
@websocket_api.async_response
async def ws_add_child(hass, connection, msg) -> None:
    """Link a non-admin HA user as a child."""
    manager = _parent_manager(hass, connection, msg)
    if manager is None:
        return
    try:
        child = await manager.add_child(
            msg["ha_user_id"],
            msg.get("name", ""),
            msg.get("colour", "#4e79a7"),
            msg.get("icon", "mdi:account"),
            msg.get("screen_entities"),
        )
    except Exception as err:  # noqa: BLE001
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], {"child": child})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/update_child",
        vol.Required("child_id"): str,
        vol.Optional("name"): str,
        vol.Optional("colour"): str,
        vol.Optional("icon"): str,
        vol.Optional("screen_entities"): [str],
    }
)
@websocket_api.async_response
async def ws_update_child(hass, connection, msg) -> None:
    """Edit a child's name, colour, icon or screens."""
    manager = _parent_manager(hass, connection, msg)
    if manager is None:
        return
    fields = {key: msg[key] for key in ("name", "colour", "icon", "screen_entities") if key in msg}
    try:
        child = await manager.update_child(msg["child_id"], **fields)
    except Exception as err:  # noqa: BLE001
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], {"child": child})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/archive_child",
        vol.Required("child_id"): str,
        vol.Optional("active", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_archive_child(hass, connection, msg) -> None:
    """Archive or reactivate a child."""
    manager = _parent_manager(hass, connection, msg)
    if manager is None:
        return
    try:
        child = await manager.archive_child(msg["child_id"], msg["active"])
    except Exception as err:  # noqa: BLE001
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], {"child": child})


CHORE_OPTIONAL = {
    vol.Optional("title"): str,
    vol.Optional("points"): vol.Coerce(int),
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


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/add_chore",
        vol.Optional("child_id"): str,
        vol.Optional("child_ids"): [str],
        vol.Required("title"): str,
        vol.Required("points"): vol.Coerce(int),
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
)
@websocket_api.async_response
async def ws_add_chore(hass, connection, msg) -> None:
    """Add a chore for a child."""
    manager = _parent_manager(hass, connection, msg)
    if manager is None:
        return
    fields = {
        key: msg[key]
        for key in (
            "title",
            "points",
            "early_bonus",
            "repeat",
            "weekdays",
            "due_date",
            "due_time",
            "hide_after_due",
            "note",
            "icon",
            "active",
        )
        if key in msg
    }
    has_child = "child_id" in msg
    has_children = "child_ids" in msg
    if has_child and has_children:
        connection.send_error(msg["id"], "bad_request", "give child_id or child_ids, not both")
        return
    if not has_child and not has_children:
        connection.send_error(msg["id"], "bad_request", "child_id or child_ids is required")
        return
    try:
        if has_children:
            chores = await manager.add_chore_for_children(msg["child_ids"], **fields)
            connection.send_result(msg["id"], {"chores": chores})
        else:
            chore = await manager.add_chore(msg["child_id"], **fields)
            connection.send_result(msg["id"], {"chore": chore})
    except Exception as err:  # noqa: BLE001
        _send_error(connection, msg, err)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/update_chore",
        vol.Required("chore_id"): str,
        **CHORE_OPTIONAL,
    }
)
@websocket_api.async_response
async def ws_update_chore(hass, connection, msg) -> None:
    """Edit a chore."""
    manager = _parent_manager(hass, connection, msg)
    if manager is None:
        return
    fields = {
        key: msg[key]
        for key in (
            "title",
            "points",
            "early_bonus",
            "repeat",
            "weekdays",
            "due_date",
            "due_time",
            "hide_after_due",
            "note",
            "icon",
            "active",
        )
        if key in msg
    }
    try:
        chore = await manager.update_chore(msg["chore_id"], **fields)
    except Exception as err:  # noqa: BLE001
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], {"chore": chore})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/archive_chore",
        vol.Required("chore_id"): str,
    }
)
@websocket_api.async_response
async def ws_archive_chore(hass, connection, msg) -> None:
    """Archive a chore."""
    manager = _parent_manager(hass, connection, msg)
    if manager is None:
        return
    try:
        chore = await manager.archive_chore(msg["chore_id"])
    except Exception as err:  # noqa: BLE001
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], {"chore": chore})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/approve",
        vol.Required("submission_id"): str,
        vol.Optional("bonus_points"): vol.Coerce(int),
    }
)
@websocket_api.async_response
async def ws_approve(hass, connection, msg) -> None:
    """Approve a pending Done."""
    manager = _parent_manager(hass, connection, msg)
    if manager is None:
        return
    try:
        submission = await manager.approve_submission(
            msg["submission_id"],
            msg.get("bonus_points"),
            getattr(connection.user, "id", None),
        )
    except Exception as err:  # noqa: BLE001
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], {"submission": manager._submission_view(submission)})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/reject",
        vol.Required("submission_id"): str,
        vol.Optional("reason"): vol.Any(str, None),
    }
)
@websocket_api.async_response
async def ws_reject(hass, connection, msg) -> None:
    """Reject a pending Done."""
    manager = _parent_manager(hass, connection, msg)
    if manager is None:
        return
    try:
        submission = await manager.reject_submission(
            msg["submission_id"],
            msg.get("reason"),
            getattr(connection.user, "id", None),
        )
    except Exception as err:  # noqa: BLE001
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], {"submission": manager._submission_view(submission)})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/adjust_points",
        vol.Required("child_id"): str,
        vol.Required("delta"): vol.Coerce(int),
        vol.Optional("reason"): str,
    }
)
@websocket_api.async_response
async def ws_adjust_points(hass, connection, msg) -> None:
    """Adjust a child's points by hand."""
    manager = _parent_manager(hass, connection, msg)
    if manager is None:
        return
    try:
        actual = await manager.adjust_points(msg["child_id"], msg["delta"], msg.get("reason"))
    except Exception as err:  # noqa: BLE001
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], {"actual": actual})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/adjust_minutes",
        vol.Required("child_id"): str,
        vol.Required("delta"): vol.Coerce(int),
        vol.Optional("reason"): str,
    }
)
@websocket_api.async_response
async def ws_adjust_minutes(hass, connection, msg) -> None:
    """Give or remove screen minutes by hand."""
    manager = _parent_manager(hass, connection, msg)
    if manager is None:
        return
    try:
        actual = await manager.adjust_minutes(msg["child_id"], msg["delta"], msg.get("reason"))
    except Exception as err:  # noqa: BLE001
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], {"actual": actual})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/update_settings",
        vol.Optional("parents"): [str],
        vol.Optional("notify_devices"): [str],
        vol.Optional("minutes_per_point"): vol.Coerce(int),
        vol.Optional("approve_bonus"): vol.Coerce(int),
    }
)
@websocket_api.async_response
async def ws_update_settings(hass, connection, msg) -> None:
    """Update parent settings."""
    manager = _parent_manager(hass, connection, msg)
    if manager is None:
        return
    fields = {
        key: msg[key]
        for key in ("parents", "notify_devices", "minutes_per_point", "approve_bonus")
        if key in msg
    }
    try:
        settings = await manager.update_settings(**fields)
    except Exception as err:  # noqa: BLE001
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], {"settings": settings})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/get_report",
        vol.Required("child_id"): str,
        vol.Optional("range", default="this_week"): vol.In(
            ["this_week", "last_week", "this_month", "custom"]
        ),
        vol.Optional("start"): str,
        vol.Optional("end"): str,
    }
)
@websocket_api.async_response
async def ws_get_report(hass, connection, msg) -> None:
    """Return a report for a child."""
    manager = _parent_manager(hass, connection, msg)
    if manager is None:
        return
    try:
        report = manager.get_report(msg["child_id"], msg["range"], msg.get("start"), msg.get("end"))
    except Exception as err:  # noqa: BLE001
        _send_error(connection, msg, err)
        return
    connection.send_result(msg["id"], report)


@websocket_api.websocket_command({"type": f"{DOMAIN}/subscribe_updates"})
@callback
def ws_subscribe_updates(hass, connection, msg) -> None:
    """Subscribe to change notifications for live page updates."""

    @callback
    def forward() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], {"event": "updated"}))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_UPDATED, forward)
    connection.send_result(msg["id"])


COMMANDS = [
    ws_get_child_page,
    ws_submit_done,
    ws_buy_minutes,
    ws_get_parent_data,
    ws_add_child,
    ws_update_child,
    ws_archive_child,
    ws_add_chore,
    ws_update_chore,
    ws_archive_chore,
    ws_approve,
    ws_reject,
    ws_adjust_points,
    ws_adjust_minutes,
    ws_update_settings,
    ws_get_report,
    ws_subscribe_updates,
]


def async_register_commands(hass: HomeAssistant) -> None:
    """Register all websocket commands."""
    for command in COMMANDS:
        websocket_api.async_register_command(hass, command)
