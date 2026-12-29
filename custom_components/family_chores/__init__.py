"""Family Chores integration."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.helpers.typing import ConfigType

from .api import async_register_commands
from .const import (
    DOMAIN,
    PANEL_CHILD_ELEMENT,
    PANEL_CHILD_URL,
    PANEL_PARENT_ELEMENT,
    PANEL_PARENT_URL,
    STATIC_URL_PATH,
    VERSION,
)
from .manager import FamilyChoresManager
from .services import async_register_services, async_unregister_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["sensor"]
STATIC_DIR = Path(__file__).parent / "frontend"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the integration component."""
    hass.data.setdefault(DOMAIN, {})
    return True


async def _async_register_panels(hass: HomeAssistant) -> None:
    store = hass.data.setdefault(DOMAIN, {})
    if not store.get("static_registered"):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL_PATH, str(STATIC_DIR), False)]
        )
        store["static_registered"] = True
    if not store.get("panels_registered"):
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_CHILD_URL,
            webcomponent_name=PANEL_CHILD_ELEMENT,
            sidebar_title="Family Chores",
            sidebar_icon="mdi:checkbox-marked-circle-outline",
            module_url=f"{STATIC_URL_PATH}/panel.js?v={VERSION}",
            config={"mode": "child"},
            embed_iframe=False,
            require_admin=False,
        )
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_PARENT_URL,
            webcomponent_name=PANEL_PARENT_ELEMENT,
            sidebar_title="Family Chores (Parents)",
            sidebar_icon="mdi:account-group",
            module_url=f"{STATIC_URL_PATH}/panel.js?v={VERSION}",
            config={"mode": "parent"},
            embed_iframe=False,
            require_admin=False,
        )
        store["panels_registered"] = True


async def async_setup_entry(hass: HomeAssistant, entry) -> bool:
    """Set up Family Chores from a config entry."""
    manager = FamilyChoresManager(hass, entry)
    await manager.async_load()
    hass.data.setdefault(DOMAIN, {})["manager"] = manager
    hass.data.setdefault(DOMAIN, {})["entry"] = entry

    await manager.async_start()
    async_register_commands(hass)
    await async_register_services(hass)
    try:
        await _async_register_panels(hass)
    except Exception:  # pragma: no cover - panel setup failure should not break core
        _LOGGER.exception("Could not register Family Chores panels")
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry) -> bool:
    """Unload Family Chores."""
    manager: FamilyChoresManager | None = (hass.data.get(DOMAIN) or {}).get("manager")
    if manager is not None:
        await manager.async_stop()
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        async_unregister_services(hass)
        for path in (PANEL_CHILD_URL, PANEL_PARENT_URL):
            try:
                frontend.async_remove_panel(hass, path)
            except Exception:  # pragma: no cover
                pass
        hass.data.pop(DOMAIN, None)
    return unloaded
