"""Config and options flows."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.family_chores.const import DOMAIN
from custom_components.family_chores.manager import FamilyChoresManager


async def test_config_flow_pick_parents(hass, admin_user, second_admin_user, child_user):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"
    schema = result["data_schema"].schema
    parents_key = next(k for k in schema if str(k) == "parents")
    multi = schema[parents_key]
    # All non-system users can be parents; admins are ticked by default
    assert set(parents_key.default()) == {admin_user.id, second_admin_user.id}
    assert set(multi.options) == {admin_user.id, second_admin_user.id, child_user.id}

    # Submitting empty parents is refused
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={"parents": []}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"parents": "required"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={"parents": [admin_user.id, second_admin_user.id]},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "Family Chores"
    assert result["data"] == {"parents": [admin_user.id, second_admin_user.id]}


async def test_config_flow_allows_non_admin_parent(hass, child_user, admin_user):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={"parents": [admin_user.id, child_user.id]}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"] == {"parents": [admin_user.id, child_user.id]}


async def test_config_flow_single_instance(hass, entry):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_options_flow_menu_and_parents(
    hass, manager, entry, admin_user, second_admin_user, child_user
):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == FlowResultType.MENU
    assert result["step_id"] == "init"
    assert result["menu_options"] == ["parents", "add_child"]

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"next_step_id": "parents"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "parents"

    # Empty list refused
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"parents": []}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"parents": "required"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={"parents": [admin_user.id, second_admin_user.id]},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert manager.settings["parents"] == [admin_user.id, second_admin_user.id]


async def test_options_flow_parents_non_admin_and_linked_child(
    hass, manager, entry, admin_user, unlinked_user, child_user, child
):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"next_step_id": "parents"}
    )
    schema = result["data_schema"].schema
    parents_key = next(k for k in schema if str(k) == "parents")
    options = set(schema[parents_key].options)
    assert unlinked_user.id in options
    assert admin_user.id in options
    assert child_user.id not in options
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"parents": [admin_user.id, unlinked_user.id]}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert manager.settings["parents"] == [admin_user.id, unlinked_user.id]


async def test_options_flow_parents_update_error(hass, manager, entry, admin_user, monkeypatch):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"next_step_id": "parents"}
    )
    with patch.object(manager, "update_settings", AsyncMock(side_effect=ValueError("bad"))):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], user_input={"parents": [admin_user.id]}
        )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "invalid"}


async def test_options_flow_add_child(hass, manager, entry, unlinked_user):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"next_step_id": "add_child"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "add_child"
    options = next(iter(result["data_schema"].schema.values())).container
    assert unlinked_user.id in options

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"ha_user_id": unlinked_user.id, "name": " Guest Kid "}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    child = next(iter(manager.data["children"].values()))
    assert child["name"] == "Guest Kid"
    assert child["ha_user_id"] == unlinked_user.id


async def test_options_flow_add_child_default_name(hass, manager, entry, unlinked_user):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"next_step_id": "add_child"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"ha_user_id": unlinked_user.id}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    child = next(iter(manager.data["children"].values()))
    assert child["name"] == unlinked_user.name


async def test_options_flow_add_child_errors_and_no_users(
    hass, manager, entry, unlinked_user, child
):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"next_step_id": "add_child"}
    )
    with patch.object(manager, "add_child", AsyncMock(side_effect=ValueError("bad"))):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], user_input={"ha_user_id": unlinked_user.id}
        )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "invalid"}

    # Link the only unlinked non-admin user: no available users left
    await manager.add_child(unlinked_user.id, "Guest")
    # Create a fresh flow
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"next_step_id": "add_child"}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "no_available_users"


async def test_options_flow_add_child_manager_not_loaded(hass, admin_user, unlinked_user):
    entry = MockConfigEntry(domain=DOMAIN, data={"parents": [admin_user.id]}, unique_id="unloaded")
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"next_step_id": "add_child"}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "not_loaded"


async def test_options_flow_parents_without_manager_uses_entry_data(hass, admin_user, entry):
    # Set up then unload so manager is gone but entry data still exists
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"next_step_id": "parents"}
    )
    assert result["type"] == FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"parents": [admin_user.id]}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
