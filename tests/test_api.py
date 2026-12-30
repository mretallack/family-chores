"""WebSocket API end-to-end and permissions."""

from __future__ import annotations

from custom_components.family_chores import points as pts


async def _ws_call(ws, payload):
    await ws.send_json_auto_id(payload)
    return await ws.receive_json()


async def test_child_page_and_permissions(
    manager, admin_user, child_user, unlinked_user, child, second_child, ws_client_factory
):
    admin_ws = await ws_client_factory(admin_user)
    child_ws = await ws_client_factory(child_user)
    unlinked_ws = await ws_client_factory(unlinked_user)
    resp = await _ws_call(unlinked_ws, {"type": "family_chores/get_child_page"})
    assert resp["success"] is True
    assert resp["result"] == {"linked": False}

    # A parent admin is not a child either
    resp = await _ws_call(admin_ws, {"type": "family_chores/get_child_page"})
    assert resp["success"] is True
    assert resp["result"] == {"linked": False}

    chore = await manager.add_chore(child["id"], title="Tidy", points=2)
    other = await manager.add_chore(second_child["id"], title="Other", points=1)

    resp = await _ws_call(child_ws, {"type": "family_chores/get_child_page"})
    assert resp["success"] is True
    page = resp["result"]
    assert page["linked"] is True
    assert page["child"]["name"] == "Alex"
    assert [c["id"] for c in page["chores"]] == [chore["id"]]
    assert page["chores"][0]["title"] == "Tidy"
    assert page["points"] == 0

    # Child cannot read parent data
    resp = await _ws_call(child_ws, {"type": "family_chores/get_parent_data"})
    assert resp["success"] is False
    assert resp["error"]["code"] == "unauthorized"

    # Unlinked child cannot submit or buy
    resp = await _ws_call(
        unlinked_ws, {"type": "family_chores/submit_done", "chore_id": chore["id"]}
    )
    assert resp["success"] is False
    assert resp["error"]["code"] == "unauthorized"
    resp = await _ws_call(unlinked_ws, {"type": "family_chores/buy_minutes", "minutes": 10})
    assert resp["success"] is False
    assert resp["error"]["code"] == "unauthorized"

    # Parent cannot use child submit either
    resp = await _ws_call(admin_ws, {"type": "family_chores/submit_done", "chore_id": chore["id"]})
    assert resp["success"] is False
    assert resp["error"]["code"] == "unauthorized"

    # Own Done accepted
    resp = await _ws_call(child_ws, {"type": "family_chores/submit_done", "chore_id": chore["id"]})
    assert resp["success"] is True
    sub_id = resp["result"]["submission"]["id"]
    assert resp["result"]["submission"]["status"] == "pending"

    # Another child's chore is refused
    resp = await _ws_call(child_ws, {"type": "family_chores/submit_done", "chore_id": other["id"]})
    assert resp["success"] is False
    assert resp["error"]["code"] == "unauthorized"

    # Repeat Done while pending refused
    resp = await _ws_call(child_ws, {"type": "family_chores/submit_done", "chore_id": chore["id"]})
    assert resp["success"] is False
    assert resp["error"]["code"] == "already_pending"

    # Child cannot approve/reject/edit/read report
    for payload in (
        {"type": "family_chores/approve", "submission_id": sub_id},
        {"type": "family_chores/reject", "submission_id": sub_id},
        {"type": "family_chores/add_chore", "child_id": child["id"], "title": "X", "points": 1},
        {"type": "family_chores/update_chore", "chore_id": chore["id"], "title": "X"},
        {"type": "family_chores/archive_chore", "chore_id": chore["id"]},
        {"type": "family_chores/add_child", "ha_user_id": unlinked_user.id},
        {"type": "family_chores/update_child", "child_id": child["id"], "name": "X"},
        {"type": "family_chores/archive_child", "child_id": child["id"]},
        {"type": "family_chores/adjust_points", "child_id": child["id"], "delta": 5},
        {"type": "family_chores/adjust_minutes", "child_id": child["id"], "delta": 5},
        {"type": "family_chores/update_settings", "approve_bonus": 1},
        {"type": "family_chores/get_report", "child_id": child["id"]},
    ):
        resp = await _ws_call(child_ws, payload)
        assert resp["success"] is False, payload
        assert resp["error"]["code"] == "unauthorized", payload


async def test_parent_websocket_actions(
    manager,
    admin_user,
    child_user,
    second_child_user,
    unlinked_user,
    child,
    ws_client_factory,
    hass,
):
    hass.states.async_set("binary_sensor.sam", "off")
    admin_ws = await ws_client_factory(admin_user)

    resp = await _ws_call(admin_ws, {"type": "family_chores/get_parent_data"})
    assert resp["success"] is True
    data = resp["result"]
    assert len(data["children"]) == 1
    assert data["children"][0]["name"] == "Alex"

    # Add second child via WS
    resp = await _ws_call(
        admin_ws,
        {
            "type": "family_chores/add_child",
            "ha_user_id": second_child_user.id,
            "name": "Sam",
            "colour": "#123456",
            "icon": "mdi:account-child",
            "screen_entities": ["binary_sensor.sam"],
        },
    )
    assert resp["success"] is True
    sam = resp["result"]["child"]
    assert sam["name"] == "Sam"
    assert sam["screen_entities"] == ["binary_sensor.sam"]

    # Add child with admin user refused
    resp = await _ws_call(
        admin_ws, {"type": "family_chores/add_child", "ha_user_id": admin_user.id}
    )
    assert resp["success"] is False
    assert resp["error"]["code"] == "admin_cannot_be_child"

    # Update child
    resp = await _ws_call(
        admin_ws,
        {
            "type": "family_chores/update_child",
            "child_id": sam["id"],
            "name": "Sammy",
            "colour": "#654321",
            "icon": "mdi:star",
            "screen_entities": [],
        },
    )
    assert resp["success"] is True
    assert resp["result"]["child"]["name"] == "Sammy"
    resp = await _ws_call(
        admin_ws,
        {"type": "family_chores/update_child", "child_id": sam["id"], "name": ""},
    )
    assert resp["success"] is False
    assert resp["error"]["code"] == "name_required"

    # Archive and reactivate child
    resp = await _ws_call(admin_ws, {"type": "family_chores/archive_child", "child_id": sam["id"]})
    assert resp["success"] is True
    assert resp["result"]["child"]["active"] is False
    resp = await _ws_call(
        admin_ws,
        {"type": "family_chores/archive_child", "child_id": sam["id"], "active": True},
    )
    assert resp["success"] is True
    assert resp["result"]["child"]["active"] is True

    # Chores add/update/archive
    resp = await _ws_call(
        admin_ws,
        {
            "type": "family_chores/add_chore",
            "child_id": child["id"],
            "title": "Tidy",
            "points": 3,
            "repeat": "daily",
            "early_bonus": 2,
            "due_time": "18:00",
        },
    )
    assert resp["success"] is True
    chore = resp["result"]["chore"]
    assert chore["title"] == "Tidy"
    resp = await _ws_call(
        admin_ws,
        {"type": "family_chores/add_chore", "child_id": child["id"], "title": "", "points": 1},
    )
    assert resp["success"] is False
    assert resp["error"]["code"] == "title_required"
    resp = await _ws_call(
        admin_ws,
        {
            "type": "family_chores/update_chore",
            "chore_id": chore["id"],
            "title": "Tidier",
            "points": 4,
        },
    )
    assert resp["success"] is True
    assert resp["result"]["chore"]["points"] == 4
    resp = await _ws_call(
        admin_ws, {"type": "family_chores/archive_chore", "chore_id": chore["id"]}
    )
    assert resp["success"] is True
    assert resp["result"]["chore"]["archived"] is True
    resp = await _ws_call(admin_ws, {"type": "family_chores/archive_chore", "chore_id": "missing"})
    assert resp["success"] is False
    assert resp["error"]["code"] == "unknown_chore"

    # Add a fresh chore and submit/approve/reject via WS
    resp = await _ws_call(
        admin_ws,
        {"type": "family_chores/add_chore", "child_id": child["id"], "title": "Bins", "points": 5},
    )
    chore2 = resp["result"]["chore"]
    # Child submits via manager (child WS tested above)
    sub = await manager.submit_done(child["id"], chore2["id"])
    resp = await _ws_call(
        admin_ws, {"type": "family_chores/approve", "submission_id": sub["id"], "bonus_points": 2}
    )
    assert resp["success"] is True
    assert resp["result"]["submission"]["status"] == "approved"
    assert resp["result"]["submission"]["bonus_points"] == 2
    assert pts.ledger_balance(manager.data, child["id"]) == 7
    # Second approval gives already_decided
    resp = await _ws_call(admin_ws, {"type": "family_chores/approve", "submission_id": sub["id"]})
    assert resp["success"] is False
    assert resp["error"]["code"] == "already_decided"

    # Reject via WS with reason
    resp = await _ws_call(
        admin_ws,
        {
            "type": "family_chores/add_chore",
            "child_id": child["id"],
            "title": "Dishes",
            "points": 2,
        },
    )
    chore3 = resp["result"]["chore"]
    sub2 = await manager.submit_done(child["id"], chore3["id"])
    resp = await _ws_call(
        admin_ws, {"type": "family_chores/reject", "submission_id": sub2["id"], "reason": "not yet"}
    )
    assert resp["success"] is True
    assert resp["result"]["submission"]["reject_reason"] == "not yet"
    resp = await _ws_call(admin_ws, {"type": "family_chores/reject", "submission_id": sub2["id"]})
    assert resp["success"] is False
    assert resp["error"]["code"] == "already_decided"

    # Adjust points/minutes
    resp = await _ws_call(
        admin_ws,
        {
            "type": "family_chores/adjust_points",
            "child_id": child["id"],
            "delta": -100,
            "reason": "x",
        },
    )
    assert resp["success"] is True
    assert resp["result"]["actual"] == -7
    resp = await _ws_call(
        admin_ws, {"type": "family_chores/adjust_minutes", "child_id": child["id"], "delta": 20}
    )
    assert resp["success"] is True
    assert resp["result"]["actual"] == 20

    # Buy minutes as the child through WS
    child_ws = await ws_client_factory(child_user)
    # no points now: buy refused
    resp = await _ws_call(child_ws, {"type": "family_chores/buy_minutes", "minutes": 10})
    assert resp["success"] is False
    assert resp["error"]["code"] == "insufficient_points"
    resp = await _ws_call(child_ws, {"type": "family_chores/buy_minutes", "minutes": 15})
    assert resp["success"] is False
    assert resp["error"]["code"] == "bad_pack"
    await manager.adjust_points(child["id"], 2)
    resp = await _ws_call(child_ws, {"type": "family_chores/buy_minutes", "minutes": 10})
    assert resp["success"] is True
    assert resp["result"]["price"] == 2
    assert pts.minutes_pool(manager.data, child["id"]) == 30

    # Settings
    resp = await _ws_call(
        admin_ws,
        {
            "type": "family_chores/update_settings",
            "parents": [admin_user.id],
            "notify_devices": [],
            "minutes_per_point": 3,
            "approve_bonus": 4,
        },
    )
    assert resp["success"] is True
    assert resp["result"]["settings"]["minutes_per_point"] == 3
    assert resp["result"]["settings"]["approve_bonus"] == 4
    resp = await _ws_call(
        admin_ws, {"type": "family_chores/update_settings", "minutes_per_point": 0}
    )
    assert resp["success"] is False
    assert resp["error"]["code"] == "bad_rate"

    # Reports
    resp = await _ws_call(admin_ws, {"type": "family_chores/get_report", "child_id": child["id"]})
    assert resp["success"] is True
    assert resp["result"]["summary"]["chores_approved"] == 1
    resp = await _ws_call(
        admin_ws,
        {"type": "family_chores/get_report", "child_id": child["id"], "range": "custom"},
    )
    assert resp["success"] is False
    assert resp["error"]["code"] == "start_and_end_required"

    # Unknown child/chore/submission error paths
    resp = await _ws_call(admin_ws, {"type": "family_chores/get_report", "child_id": "nope"})
    assert resp["success"] is False
    assert resp["error"]["code"] == "unknown_child"
    resp = await _ws_call(admin_ws, {"type": "family_chores/approve", "submission_id": "nope"})
    assert resp["success"] is False
    assert resp["error"]["code"] == "unknown_submission"


async def test_live_updates_push_to_child_and_parent(
    manager, admin_user, child_user, child, ws_client_factory, hass
):
    admin_ws = await ws_client_factory(admin_user)
    child_ws = await ws_client_factory(child_user)
    chore = await manager.add_chore(child["id"], title="Tidy", points=2)
    for ws in (admin_ws, child_ws):
        await ws.send_json_auto_id({"type": "family_chores/subscribe_updates"})
        resp = await ws.receive_json()
        assert resp["success"] is True

    sub = await manager.submit_done(child["id"], chore["id"])
    # Both connections get an update event
    for ws in (admin_ws, child_ws):
        msg = await ws.receive_json()
        assert msg["type"] == "event"
        assert msg["event"]["event"] == "updated"

    await manager.approve_submission(sub["id"], 0, admin_user.id)
    for ws in (admin_ws, child_ws):
        msg = await ws.receive_json()
        assert msg["type"] == "event"


async def test_non_admin_parent_access_and_non_parent_refusal(
    manager, admin_user, child_user, unlinked_user, child, ws_client_factory
):
    guest_ws = await ws_client_factory(unlinked_user)
    resp = await _ws_call(guest_ws, {"type": "family_chores/get_parent_data"})
    assert resp["success"] is False
    assert resp["error"]["code"] == "unauthorized"
    assert resp["error"]["message"] == "parent only"

    await manager.update_settings(parents=[admin_user.id, unlinked_user.id])
    resp = await _ws_call(guest_ws, {"type": "family_chores/get_parent_data"})
    assert resp["success"] is True
    assert resp["result"]["children"][0]["name"] == "Alex"

    resp = await _ws_call(
        guest_ws,
        {
            "type": "family_chores/add_chore",
            "child_id": child["id"],
            "title": "Via parent",
            "points": 2,
        },
    )
    assert resp["success"] is True

    # A linked child is still refused parent data
    child_ws = await ws_client_factory(child_user)
    resp = await _ws_call(child_ws, {"type": "family_chores/get_parent_data"})
    assert resp["success"] is False
    assert resp["error"]["code"] == "unauthorized"


async def test_template_chore_websocket_flow(
    manager, admin_user, child_user, child, ws_client_factory
):
    admin_ws = await ws_client_factory(admin_user)
    child_ws = await ws_client_factory(child_user)
    resp = await _ws_call(
        admin_ws,
        {
            "type": "family_chores/add_chore",
            "child_id": child["id"],
            "title": "Take the dog out",
            "points": 2,
            "repeat": "template",
            "due_date": "2026-12-30",
            "due_time": "18:00",
            "early_bonus": 2,
            "hide_after_due": True,
        },
    )
    assert resp["success"] is True
    chore = resp["result"]["chore"]
    assert chore["repeat"] == "template"
    assert chore["due_date"] is None
    assert chore["due_time"] is None
    assert chore["early_bonus"] == 0
    assert chore["hide_after_due"] is False

    resp = await _ws_call(child_ws, {"type": "family_chores/get_child_page"})
    assert resp["success"] is True
    card = next(c for c in resp["result"]["chores"] if c["id"] == chore["id"])
    assert card["repeat"] == "template"
    assert card["status"] == "to_do"
    assert card["approved_today"] == 0

    resp = await _ws_call(child_ws, {"type": "family_chores/submit_done", "chore_id": chore["id"]})
    assert resp["success"] is True
    sub_id = resp["result"]["submission"]["id"]
    resp = await _ws_call(child_ws, {"type": "family_chores/submit_done", "chore_id": chore["id"]})
    assert resp["success"] is False
    assert resp["error"]["code"] == "already_pending"

    resp = await _ws_call(admin_ws, {"type": "family_chores/approve", "submission_id": sub_id})
    assert resp["success"] is True

    resp = await _ws_call(child_ws, {"type": "family_chores/get_child_page"})
    card = next(c for c in resp["result"]["chores"] if c["id"] == chore["id"])
    assert card["status"] == "to_do"
    assert card["approved_today"] == 1

    # Can press again the same day after an approval
    resp = await _ws_call(child_ws, {"type": "family_chores/submit_done", "chore_id": chore["id"]})
    assert resp["success"] is True


async def test_add_chore_for_several_children_independent_copies(
    manager,
    admin_user,
    child_user,
    second_child_user,
    child,
    second_child,
    ws_client_factory,
):
    admin_ws = await ws_client_factory(admin_user)
    first_ws = await ws_client_factory(child_user)
    second_ws = await ws_client_factory(second_child_user)

    resp = await _ws_call(
        admin_ws,
        {
            "type": "family_chores/add_chore",
            "child_ids": [child["id"], second_child["id"]],
            "title": "Tidy bedroom",
            "points": 3,
            "repeat": "daily",
            "weekdays": [0, 3],
        },
    )
    assert resp["success"] is True
    chores = resp["result"]["chores"]
    assert len(chores) == 2
    assert chores[0]["id"] != chores[1]["id"]
    assert [c["child_id"] for c in chores] == [child["id"], second_child["id"]]
    assert all(c["title"] == "Tidy bedroom" for c in chores)
    # Copies do not share mutable field lists
    assert chores[0]["weekdays"] is not chores[1]["weekdays"]

    # Duplicate child ids are collapsed to one copy
    resp = await _ws_call(
        admin_ws,
        {
            "type": "family_chores/add_chore",
            "child_ids": [child["id"], child["id"]],
            "title": "Only once",
            "points": 1,
        },
    )
    assert resp["success"] is True
    assert len(resp["result"]["chores"]) == 1

    # Each child page shows only their own copy
    resp = await _ws_call(first_ws, {"type": "family_chores/get_child_page"})
    first_ids = [c["id"] for c in resp["result"]["chores"]]
    assert chores[0]["id"] in first_ids
    assert chores[1]["id"] not in first_ids
    resp = await _ws_call(second_ws, {"type": "family_chores/get_child_page"})
    second_ids = [c["id"] for c in resp["result"]["chores"]]
    assert chores[1]["id"] in second_ids
    assert chores[0]["id"] not in second_ids

    # Editing one copy leaves the other unchanged
    resp = await _ws_call(
        admin_ws,
        {
            "type": "family_chores/update_chore",
            "chore_id": chores[0]["id"],
            "title": "Tidy room",
            "points": 5,
        },
    )
    assert resp["success"] is True
    assert manager.data["chores"][chores[0]["id"]]["title"] == "Tidy room"
    assert manager.data["chores"][chores[1]["id"]]["title"] == "Tidy bedroom"
    assert manager.data["chores"][chores[1]["id"]]["points"] == 3
    assert manager.data["chores"][chores[1]["id"]]["weekdays"] == []

    # Archiving one copy leaves the other active
    resp = await _ws_call(
        admin_ws, {"type": "family_chores/archive_chore", "chore_id": chores[0]["id"]}
    )
    assert resp["success"] is True
    assert manager.data["chores"][chores[0]["id"]]["archived"] is True
    assert manager.data["chores"][chores[1]["id"]]["archived"] is False

    # Child can press Done on their own copy, not the other child's
    resp = await _ws_call(
        second_ws, {"type": "family_chores/submit_done", "chore_id": chores[1]["id"]}
    )
    assert resp["success"] is True
    resp = await _ws_call(
        first_ws, {"type": "family_chores/submit_done", "chore_id": chores[1]["id"]}
    )
    assert resp["success"] is False
    assert resp["error"]["code"] == "unauthorized"

    # Validation failures make no copies
    before = len(manager.data["chores"])
    for payload, code in (
        ({"child_ids": [], "title": "X", "points": 1}, "no_children"),
        ({"child_ids": [child["id"], "missing"], "title": "X", "points": 1}, "unknown_child"),
        (
            {"child_id": child["id"], "child_ids": [child["id"]], "title": "X", "points": 1},
            "bad_request",
        ),
        ({"title": "X", "points": 1}, "bad_request"),
        ({"child_ids": [child["id"]], "title": "X", "points": -1}, "bad_points"),
    ):
        resp = await _ws_call(admin_ws, {"type": "family_chores/add_chore", **payload})
        assert resp["success"] is False, payload
        assert resp["error"]["code"] == code, payload

    # Archived child refused, and no copies made for the active child either
    await manager.archive_child(second_child["id"], False)
    resp = await _ws_call(
        admin_ws,
        {
            "type": "family_chores/add_chore",
            "child_ids": [child["id"], second_child["id"]],
            "title": "X",
            "points": 1,
        },
    )
    assert resp["success"] is False
    assert resp["error"]["code"] == "child_inactive"
    assert len(manager.data["chores"]) == before


async def test_websocket_requires_loaded(manager, admin_user, child, ws_client_factory, hass):
    ws = await ws_client_factory(admin_user)
    hass.data["family_chores"].pop("manager")
    for payload in (
        {"type": "family_chores/get_child_page"},
        {"type": "family_chores/submit_done", "chore_id": "x"},
        {"type": "family_chores/buy_minutes", "minutes": 10},
        {"type": "family_chores/get_parent_data"},
        {"type": "family_chores/add_child", "ha_user_id": "x"},
        {"type": "family_chores/buy_minutes", "minutes": 10},
    ):
        resp = await _ws_call(ws, payload)
        assert resp["success"] is False
        assert resp["error"]["code"] == "not_loaded"
