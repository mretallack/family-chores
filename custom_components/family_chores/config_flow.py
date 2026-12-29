"""Config and options flow for Family Chores."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv

from .api import get_manager
from .const import DOMAIN


async def _parent_options(hass, manager=None) -> tuple[dict[str, str], list[str]]:
    """Return selectable parent users and the admin defaults."""
    users = [
        user
        for user in await hass.auth.async_get_users()
        if not getattr(user, "system_generated", False)
    ]
    if manager is not None:
        allowed = {user["id"] for user in await manager.available_parent_users()}
        users = [user for user in users if user.id in allowed]
    options = {user.id: user.name for user in users}
    defaults = [user.id for user in users if getattr(user, "is_admin", False)]
    return options, defaults


class FamilyChoresConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Pick the parent HA users on first install."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Handle the parent selection step."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        options, defaults = await _parent_options(self.hass)
        errors: dict[str, str] = {}
        if user_input is not None:
            parents = list(user_input.get("parents", []))
            if not parents:
                errors["parents"] = "required"
            else:
                return self.async_create_entry(title="Family Chores", data={"parents": parents})
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Optional("parents", default=defaults): cv.multi_select(options)}
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Return the options flow."""
        return FamilyChoresOptionsFlow()


class FamilyChoresOptionsFlow(config_entries.OptionsFlow):
    """Configure parents or add a child from the integration page."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        """Show the options menu."""
        return self.async_show_menu(step_id="init", menu_options=["parents", "add_child"])

    async def async_step_parents(self, user_input: dict[str, Any] | None = None):
        """Edit the parent HA users."""
        manager = get_manager(self.hass)
        options, _defaults = await _parent_options(self.hass, manager)
        current = (
            list(manager.settings.get("parents", []))
            if manager
            else list(self.config_entry.data.get("parents", []))
        )
        errors: dict[str, str] = {}
        if user_input is not None:
            parents = list(user_input.get("parents", []))
            if not parents:
                errors["parents"] = "required"
            elif manager is not None:
                try:
                    await manager.update_settings(parents=parents)
                except ValueError:
                    errors["base"] = "invalid"
                else:
                    return self.async_create_entry(title="", data={})
            else:
                return self.async_create_entry(title="", data={})
        return self.async_show_form(
            step_id="parents",
            data_schema=vol.Schema(
                {vol.Optional("parents", default=current): cv.multi_select(options)}
            ),
            errors=errors,
        )

    async def async_step_add_child(self, user_input: dict[str, Any] | None = None):
        """Link a non-admin HA user as a child."""
        manager = get_manager(self.hass)
        if manager is None:
            return self.async_abort(reason="not_loaded")
        users = await manager.available_child_users()
        options = {user["id"]: user["name"] for user in users}
        if not options:
            return self.async_abort(reason="no_available_users")
        errors: dict[str, str] = {}
        if user_input is not None:
            user_id = user_input["ha_user_id"]
            name = (user_input.get("name") or options.get(user_id, "")).strip()
            try:
                await manager.add_child(user_id, name)
            except ValueError:
                errors["base"] = "invalid"
            else:
                return self.async_create_entry(title="", data={})
        return self.async_show_form(
            step_id="add_child",
            data_schema=vol.Schema(
                {
                    vol.Required("ha_user_id"): vol.In(options),
                    vol.Optional("name"): str,
                }
            ),
            errors=errors,
        )
