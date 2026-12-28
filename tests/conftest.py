"""Shared fixtures for Family Chores tests."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.family_chores.const import DOMAIN
from custom_components.family_chores.manager import FamilyChoresManager

AUTH_TOKEN_HEADER = "authorization"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable custom integrations in every test."""
    return None


@pytest.fixture(autouse=True)
async def london_timezone(hass: HomeAssistant) -> None:
    """Use the family's local timezone."""
    await hass.config.async_set_time_zone("Europe/London")


async def make_user(hass: HomeAssistant, name: str, admin: bool) -> Any:
    """Create a real HA user."""
    group = GROUP_ID_ADMIN if admin else GROUP_ID_USER
    return await hass.auth.async_create_user(name, group_ids=[group])


async def make_token(hass: HomeAssistant, user: Any) -> str:
    """Create an access token for a user."""
    refresh = await hass.auth.async_create_refresh_token(
        user, "http://127.0.0.1", client_name="test"
    )
    return hass.auth.async_create_access_token(refresh)


@pytest.fixture
async def admin_user(hass: HomeAssistant) -> Any:
    """A parent admin user."""
    return await make_user(hass, "Parent One", True)


@pytest.fixture
async def second_admin_user(hass: HomeAssistant) -> Any:
    """A second parent admin user."""
    return await make_user(hass, "Parent Two", True)


@pytest.fixture
async def child_user(hass: HomeAssistant) -> Any:
    """A non-admin child user."""
    return await make_user(hass, "Alex", False)


@pytest.fixture
async def second_child_user(hass: HomeAssistant) -> Any:
    """A second non-admin child user."""
    return await make_user(hass, "Sam", False)


@pytest.fixture
async def unlinked_user(hass: HomeAssistant) -> Any:
    """A non-admin user with no child record."""
    return await make_user(hass, "Guest", False)


@pytest.fixture
async def notify_services(hass: HomeAssistant) -> dict[str, AsyncMock]:
    """Register mock mobile_app notify services."""
    calls: dict[str, AsyncMock] = {}
    for service in ("mobile_app_phone_parent", "mobile_app_tablet_parent"):
        mock = AsyncMock()
        hass.services.async_register("notify", service, mock)
        calls[service] = mock
    await async_setup_component(hass, "notify", {})
    return calls


@pytest.fixture
async def entry(hass: HomeAssistant, admin_user: Any) -> MockConfigEntry:
    """Create a config entry with the admin parent selected."""
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Family Chores",
        data={"parents": [admin_user.id]},
        options={},
        unique_id=DOMAIN,
    )
    config_entry.add_to_hass(hass)
    return config_entry


@pytest.fixture
async def setup_integration(hass: HomeAssistant, entry: MockConfigEntry) -> FamilyChoresManager:
    """Set up the integration and return its manager."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    manager = hass.data.get(DOMAIN, {}).get("manager")
    assert isinstance(manager, FamilyChoresManager)
    return manager


@pytest.fixture
async def manager(
    setup_integration: FamilyChoresManager,
) -> FamilyChoresManager:
    """The loaded manager."""
    return setup_integration


@pytest.fixture
async def child(manager: FamilyChoresManager, child_user: Any) -> dict[str, Any]:
    """A linked child record."""
    return await manager.add_child(child_user.id, "Alex")


@pytest.fixture
async def second_child(manager: FamilyChoresManager, second_child_user: Any) -> dict[str, Any]:
    """A second linked child record."""
    return await manager.add_child(second_child_user.id, "Sam")


@pytest.fixture
async def ws_client_factory(hass: HomeAssistant, hass_ws_client: Any):
    """Build websocket clients logged in as a given HA user."""

    async def factory(user: Any | None = None):
        token = await make_token(hass, user) if user is not None else None
        return await hass_ws_client(hass, access_token=token)

    return factory
