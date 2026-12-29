"""Service registrations, permissions and actions."""

from __future__ import annotations

import pytest
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError

from custom_components.family_chores import points as pts
from custom_components.family_chores.const import DOMAIN, STATUS_APPROVED, STATUS_REJECTED


async def test_services_registered_and_unregistered(hass, entry, manager):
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
        assert hass.services.has_service(DOMAIN, name)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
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
        assert not hass.services.has_service(DOMAIN, name)


async def test_parent_services_with_parent_context(manager, admin_user, child, hass):
    ctx = Context(user_id=admin_user.id)
    await hass.services.async_call(
        DOMAIN,
        "add_chore",
        {
            "child_id": child["id"],
            "title": "Tidy",
            "points": 3,
            "repeat": "daily",
            "early_bonus": 2,
            "due_time": "18:00",
            "note": "toys",
            "icon": "mdi:bed",
            "weekdays": [0, 1],
            "due_date": "2026-12-28",
            "hide_after_due": False,
        },
        blocking=True,
        context=ctx,
    )
    chore = next(iter(manager.data["chores"].values()))
    assert chore["title"] == "Tidy"
    assert chore["weekdays"] == []

    await hass.services.async_call(
        DOMAIN,
        "edit_chore",
        {"chore_id": chore["id"], "title": "Tidier", "points": 4, "early_bonus": 0},
        blocking=True,
        context=ctx,
    )
    assert manager.data["chores"][chore["id"]]["title"] == "Tidier"
    assert manager.data["chores"][chore["id"]]["points"] == 4

    await hass.services.async_call(
        DOMAIN,
        "adjust_points",
        {"child_id": child["id"], "delta": 5, "reason": "helper"},
        blocking=True,
        context=ctx,
    )
    assert pts.ledger_balance(manager.data, child["id"]) == 5
    await hass.services.async_call(
        DOMAIN,
        "adjust_minutes",
        {"child_id": child["id"], "delta": 10, "reason": "bonus"},
        blocking=True,
        context=ctx,
    )
    assert pts.minutes_pool(manager.data, child["id"]) == 10

    sub = await manager.submit_done(child["id"], chore["id"])
    await hass.services.async_call(
        DOMAIN,
        "approve",
        {"submission_id": sub["id"], "bonus_points": 1},
        blocking=True,
        context=ctx,
    )
    assert manager.data["submissions"][sub["id"]]["status"] == STATUS_APPROVED
    assert pts.ledger_balance(manager.data, child["id"]) == 10

    chore2 = await manager.add_chore(child["id"], title="Bins", points=1)
    sub2 = await manager.submit_done(child["id"], chore2["id"])
    await hass.services.async_call(
        DOMAIN,
        "reject",
        {"submission_id": sub2["id"], "reason": "again"},
        blocking=True,
        context=ctx,
    )
    assert manager.data["submissions"][sub2["id"]]["status"] == STATUS_REJECTED
    assert manager.data["submissions"][sub2["id"]]["reject_reason"] == "again"

    # approve without bonus points gives no bonus
    sub3 = await manager.submit_done(child["id"], chore2["id"])
    await hass.services.async_call(
        DOMAIN, "approve", {"submission_id": sub3["id"]}, blocking=True, context=ctx
    )
    assert manager.data["submissions"][sub3["id"]]["bonus_points"] == 0


async def test_parent_services_allowed_without_user_context(manager, child, hass):
    # Automations and Developer Tools have no HA user context
    await hass.services.async_call(
        DOMAIN,
        "adjust_points",
        {"child_id": child["id"], "delta": 2},
        blocking=True,
        context=Context(),
    )
    assert pts.ledger_balance(manager.data, child["id"]) == 2
    chore = await manager.add_chore(child["id"], title="Tidy", points=1)
    sub = await manager.submit_done(child["id"], chore["id"])
    await hass.services.async_call(
        DOMAIN,
        "approve",
        {"submission_id": sub["id"]},
        blocking=True,
        context=Context(),
    )
    assert manager.data["submissions"][sub["id"]]["status"] == STATUS_APPROVED


async def test_parent_services_refuse_child_and_non_parent(
    manager, child_user, unlinked_user, second_admin_user, child, hass
):
    for user_id in (child_user.id, unlinked_user.id, second_admin_user.id):
        ctx = Context(user_id=user_id)
        for domain_service, data in (
            ("approve", {"submission_id": "x"}),
            ("reject", {"submission_id": "x"}),
            ("add_chore", {"child_id": child["id"], "title": "X", "points": 1}),
            ("edit_chore", {"chore_id": "x", "title": "Y"}),
            ("adjust_points", {"child_id": child["id"], "delta": 1}),
            ("adjust_minutes", {"child_id": child["id"], "delta": 1}),
        ):
            with pytest.raises(HomeAssistantError, match="unauthorized"):
                await hass.services.async_call(
                    DOMAIN, domain_service, data, blocking=True, context=ctx
                )


async def test_non_admin_parent_can_use_parent_services(
    manager, admin_user, unlinked_user, child, hass
):
    await manager.update_settings(parents=[admin_user.id, unlinked_user.id])
    ctx = Context(user_id=unlinked_user.id)
    await hass.services.async_call(
        DOMAIN,
        "adjust_points",
        {"child_id": child["id"], "delta": 2, "reason": "helper"},
        blocking=True,
        context=ctx,
    )
    assert pts.ledger_balance(manager.data, child["id"]) == 2
    await hass.services.async_call(
        DOMAIN,
        "add_chore",
        {"child_id": child["id"], "title": "Dog", "points": 1, "repeat": "template"},
        blocking=True,
        context=ctx,
    )
    assert any(c["repeat"] == "template" for c in manager.data["chores"].values())


async def test_template_chore_services(manager, admin_user, child_user, child, hass):
    parent_ctx = Context(user_id=admin_user.id)
    await hass.services.async_call(
        DOMAIN,
        "add_chore",
        {
            "child_id": child["id"],
            "title": "Take the dog out",
            "points": 2,
            "repeat": "template",
            "due_date": "2026-12-30",
            "due_time": "18:00",
            "early_bonus": 2,
            "hide_after_due": True,
        },
        blocking=True,
        context=parent_ctx,
    )
    chore = next(iter(manager.data["chores"].values()))
    assert chore["repeat"] == "template"
    assert chore["due_date"] is None
    assert chore["due_time"] is None
    assert chore["early_bonus"] == 0
    assert chore["hide_after_due"] is False

    child_ctx = Context(user_id=child_user.id)
    await hass.services.async_call(
        DOMAIN, "submit_done", {"chore_id": chore["id"]}, blocking=True, context=child_ctx
    )
    with pytest.raises(HomeAssistantError, match="already_pending"):
        await hass.services.async_call(
            DOMAIN, "submit_done", {"chore_id": chore["id"]}, blocking=True, context=child_ctx
        )
    sub = next(iter(manager.data["submissions"].values()))
    await hass.services.async_call(
        DOMAIN, "approve", {"submission_id": sub["id"]}, blocking=True, context=parent_ctx
    )
    await hass.services.async_call(
        DOMAIN, "submit_done", {"chore_id": chore["id"]}, blocking=True, context=child_ctx
    )
    assert len(manager.data["submissions"]) == 2


async def test_child_services_require_own_linked_child(
    manager, admin_user, child_user, child, second_child, unlinked_user, hass
):
    chore = await manager.add_chore(child["id"], title="Tidy", points=3)
    await manager.adjust_points(child["id"], 2)
    ctx = Context(user_id=child_user.id)
    await hass.services.async_call(
        DOMAIN, "submit_done", {"chore_id": chore["id"]}, blocking=True, context=ctx
    )
    assert len(manager.data["submissions"]) == 1
    await hass.services.async_call(
        DOMAIN, "buy_minutes", {"minutes": 10}, blocking=True, context=ctx
    )
    assert pts.minutes_pool(manager.data, child["id"]) == 10
    # Wrong child chore refused
    other = await manager.add_chore(second_child["id"], title="Other", points=1)
    with pytest.raises(HomeAssistantError, match="not_your_chore"):
        await hass.services.async_call(
            DOMAIN, "submit_done", {"chore_id": other["id"]}, blocking=True, context=ctx
        )
    # Parent, unlinked and no-user contexts refused for child services
    for context in (
        Context(user_id=admin_user.id),
        Context(user_id=unlinked_user.id),
        Context(),
    ):
        for service, data in (
            ("submit_done", {"chore_id": chore["id"]}),
            ("buy_minutes", {"minutes": 10}),
        ):
            with pytest.raises(HomeAssistantError, match="unauthorized"):
                await hass.services.async_call(
                    DOMAIN, service, data, blocking=True, context=context
                )


async def test_service_validation_errors(manager, child, admin_user, hass):
    ctx = Context(user_id=admin_user.id)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            "add_chore",
            {"child_id": child["id"], "title": "", "points": 1},
            blocking=True,
            context=ctx,
        )


async def test_services_require_loaded(hass, admin_user):
    # No config entry: services are not registered at all
    assert not hass.services.has_service(DOMAIN, "approve")
