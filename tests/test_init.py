"""Integration setup, panels, static files and unload."""

from __future__ import annotations

from homeassistant.components import frontend
from homeassistant.helpers import entity_registry as er

from custom_components.family_chores import async_setup
from custom_components.family_chores.const import (
    DOMAIN,
    PANEL_CHILD_ELEMENT,
    PANEL_CHILD_URL,
    PANEL_PARENT_ELEMENT,
    PANEL_PARENT_URL,
    STATIC_URL_PATH,
    VERSION,
)


async def test_async_setup_sets_domain_data(hass):
    assert DOMAIN not in hass.data
    assert await async_setup(hass, {}) is True
    assert isinstance(hass.data[DOMAIN], dict)


async def test_panels_registered_for_all_users(manager, hass):
    panels = hass.data[frontend.DATA_PANELS]
    child = panels[PANEL_CHILD_URL]
    parent = panels[PANEL_PARENT_URL]
    assert child.require_admin is False
    assert parent.require_admin is False
    assert child.sidebar_title == "Family Chores"
    assert parent.sidebar_title == "Family Chores (Parents)"
    assert child.component_name == "custom"
    assert child.config["_panel_custom"]["name"] == PANEL_CHILD_ELEMENT
    assert parent.config["_panel_custom"]["name"] == PANEL_PARENT_ELEMENT
    assert child.config["mode"] == "child"
    assert parent.config["mode"] == "parent"
    for panel in (child, parent):
        assert (
            panel.config["_panel_custom"]["module_url"] == f"{STATIC_URL_PATH}/panel.js?v={VERSION}"
        )
        assert panel.config["_panel_custom"]["embed_iframe"] is False


async def test_static_panel_js_served(manager, hass_client):
    client = await hass_client()
    resp = await client.get(f"{STATIC_URL_PATH}/panel.js")
    assert resp.status == 200
    text = await resp.text()
    assert "family-chores-child-panel" in text
    assert "family-chores-parent-panel" in text
    assert "I have done this" in text
    assert "Parents only." in text
    assert "Template (any time)" in text
    assert "history.back()" in text
    assert 'data-action="back"' in text
    assert 'data-action="home"' in text
    assert "Done ${esc(c.approved_today)} today" in text
    assert "approved today" in text
    assert 'data-action="add-chore">Add chore</button>' in text
    assert 'data-action="cancel-edit-chore"' in text
    assert 'name="child_ids"' in text
    assert "Each ticked child gets their own separate copy of this chore." in text
    assert "child_ids = childIds" in text
    assert "history.pushState" in text
    assert 'window.addEventListener("popstate"' in text
    assert "SCREEN_DOMAINS" in text
    assert "data-screen-search" in text
    assert "data-screen-picker" in text
    assert "input[name=screen_entities]:checked" in text
    assert (
        "When a child presses Done, or a child runs out of screen time, Home Assistant sends a "
        "notification to each ticked phone or tablet through the Home Assistant app."
    ) in text
    assert "Each alert goes once to each ticked device." in text
    assert "Users who can approve chores and open this page." in text
    assert "How many screen minutes one point buys." in text
    assert "Extra points on the quick-approve button." in text


async def test_unload_removes_panels_services_and_entities(hass, entry, manager, child):
    await hass.async_block_till_done()
    assert PANEL_CHILD_URL in hass.data[frontend.DATA_PANELS]
    assert PANEL_PARENT_URL in hass.data[frontend.DATA_PANELS]
    registry = er.async_get(hass)
    entities = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert len(entities) == 4
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert PANEL_CHILD_URL not in hass.data[frontend.DATA_PANELS]
    assert PANEL_PARENT_URL not in hass.data[frontend.DATA_PANELS]
    assert DOMAIN not in hass.data
    assert not hass.services.has_service(DOMAIN, "approve")


async def test_midnight_timer_registered(manager, hass):
    # Midnight listener and mobile action listener are attached
    assert manager._unsub_midnight is not None
    assert manager._unsub_action is not None
    await manager.async_stop()
    assert manager._unsub_midnight is None
    assert manager._unsub_action is None
    assert manager._unsub_screens is None
    assert manager._unsub_interval is None
    # Stopping twice is safe
    await manager.async_stop()


async def test_panel_registration_is_idempotent_across_reload(hass, entry, child_user):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    manager = hass.data[DOMAIN]["manager"]
    await manager.add_child(child_user.id, "Alex")
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert PANEL_CHILD_URL in hass.data[frontend.DATA_PANELS]
    assert PANEL_PARENT_URL in hass.data[frontend.DATA_PANELS]
