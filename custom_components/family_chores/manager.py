"""Family Chores data manager: storage, rules, notifications and screen time."""

from __future__ import annotations

import copy
import logging
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store

from . import points as pts
from .const import (
    ACTION_APPROVE,
    ACTION_APPROVE_BONUS,
    ACTION_REJECT,
    BUY_PACKS,
    DEFAULT_APPROVE_BONUS,
    DEFAULT_MINUTES_PER_POINT,
    EVENT_APPROVED,
    EVENT_MOBILE_APP_ACTION,
    EVENT_REJECTED,
    EVENT_SCREEN_TIME_ZERO,
    EVENT_SUBMITTED,
    REASON_ADJUSTMENT,
    REPEAT_DAILY,
    REPEAT_ONCE,
    REPEAT_TEMPLATE,
    REPEAT_WEEKDAYS,
    REPEATS,
    SIGNAL_UPDATED,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REJECTED,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .day import (
    as_local,
    day_str,
    iso,
    local_day,
    local_now,
    parse_date,
    parse_datetime,
    split_by_day,
)
from .points import InsufficientPointsError, add_credit, add_ledger, ledger_balance
from .schedule import (
    chore_deadline,
    chore_scheduled_on,
    chore_status_on_day,
    has_approved_submission,
    is_missed_one_off,
    is_visible_on_child_page,
    pending_for_chore,
    submission_for_day,
)
from .submissions import approve_submission, make_submission, reject_submission

_LOGGER = logging.getLogger(__name__)


class AlreadyDecidedError(ValueError):
    """Raised when a submission was already answered."""


class PermissionDenied(ValueError):
    """Raised when a user may not do an action."""


def _default_data() -> dict[str, Any]:
    return {
        "version": STORAGE_VERSION,
        "children": {},
        "chores": {},
        "submissions": {},
        "ledger": [],
        "screen_credits": [],
        "screen_usage": [],
        "screen_sessions": {},
        "settings": {
            "parents": [],
            "notify_devices": [],
            "minutes_per_point": DEFAULT_MINUTES_PER_POINT,
            "approve_bonus": DEFAULT_APPROVE_BONUS,
        },
    }


def _normalise_data(raw: dict[str, Any] | None, entry_parents: list[str]) -> dict[str, Any]:
    data = _default_data()
    if not isinstance(raw, dict):
        data["settings"]["parents"] = list(entry_parents)
        return data
    for key in data:
        if key == "settings":
            continue
        if key in raw and raw[key] is not None:
            data[key] = raw[key]
    settings = raw.get("settings") or {}
    for key, default in data["settings"].items():
        value = settings.get(key, default)
        if value is None:
            value = default
        data["settings"][key] = value
    if not data["settings"]["parents"]:
        data["settings"]["parents"] = list(entry_parents)
    for child in data["children"].values():
        child.setdefault("screen_entities", [])
        child.setdefault("active", True)
        child.setdefault("colour", "#4e79a7")
        child.setdefault("icon", "mdi:account")
        child.setdefault("zero_alert_armed", True)
    return data


class FamilyChoresManager:
    """Owns the stored data and all chore operations."""

    def __init__(self, hass: HomeAssistant, entry: Any) -> None:
        self.hass = hass
        self.entry = entry
        self.store: Store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self.data: dict[str, Any] = _default_data()
        self._unsub_screens: Any = None
        self._unsub_interval: Any = None
        self._unsub_midnight: Any = None
        self._unsub_action: Any = None

    # ------------------------------------------------------------------ lifecycle

    async def async_load(self) -> None:
        raw = await self.store.async_load()
        entry_parents = list((self.entry.data or {}).get("parents", []))
        self.data = _normalise_data(raw, entry_parents)

    async def async_start(self) -> None:
        self._unsub_midnight = async_track_time_change(
            self.hass, self._async_midnight, hour=0, minute=0, second=0
        )
        self._unsub_action = self.hass.bus.async_listen(
            EVENT_MOBILE_APP_ACTION, self._async_on_mobile_action
        )
        await self.async_resubscribe_screens()
        await self.async_sync_screen_sessions()

    async def async_stop(self) -> None:
        for unsub in (
            self._unsub_screens,
            self._unsub_interval,
            self._unsub_midnight,
            self._unsub_action,
        ):
            if unsub:
                unsub()
        self._unsub_screens = None
        self._unsub_interval = None
        self._unsub_midnight = None
        self._unsub_action = None

    async def async_save(self) -> None:
        await self.store.async_save(self.data)
        async_dispatcher_send(self.hass, SIGNAL_UPDATED)

    # ------------------------------------------------------------------ helpers

    @property
    def settings(self) -> dict[str, Any]:
        return self.data["settings"]

    def is_parent(self, user_id: str | None) -> bool:
        return bool(user_id) and user_id in self.settings.get("parents", [])

    def child_for_user(self, user_id: str | None) -> dict[str, Any] | None:
        if not user_id:
            return None
        for child in self.data["children"].values():
            if child.get("ha_user_id") == user_id and child.get("active", True):
                return child
        return None

    def get_child(self, child_id: str) -> dict[str, Any]:
        child = self.data["children"].get(child_id)
        if child is None:
            raise ValueError("unknown_child")
        return child

    def _require_child(self, child_id: str) -> dict[str, Any]:
        return self.get_child(child_id)

    def _parents_payload(self) -> list[str]:
        return list(self.settings.get("parents", []))

    async def available_parent_users(self) -> list[dict[str, Any]]:
        linked = {c.get("ha_user_id") for c in self.data["children"].values()}
        users = []
        for user in await self.hass.auth.async_get_users():
            if getattr(user, "system_generated", False):
                continue
            if user.id not in linked:
                users.append({"id": user.id, "name": user.name})
        return users

    async def available_child_users(self) -> list[dict[str, Any]]:
        linked = {c.get("ha_user_id") for c in self.data["children"].values()}
        parents = set(self.settings.get("parents", []))
        users = []
        for user in await self.hass.auth.async_get_users():
            if getattr(user, "system_generated", False):
                continue
            if (
                not getattr(user, "is_admin", False)
                and user.id not in linked
                and user.id not in parents
            ):
                users.append({"id": user.id, "name": user.name})
        return users

    # ------------------------------------------------------------------ children

    def _clean_screen_entities(self, entities: Any) -> list[str]:
        if not isinstance(entities, list) or any(not isinstance(e, str) for e in entities):
            raise ValueError("bad_screen_entities")
        cleaned: list[str] = []
        for raw in entities:
            entity_id = raw.strip()
            if "." not in entity_id:
                raise ValueError("bad_screen_entities")
            domain = entity_id.split(".", 1)[0]
            state = self.hass.states.get(entity_id)
            if (
                state is None
                or domain not in ("binary_sensor", "switch", "input_boolean")
                or state.state not in ("on", "off", "unknown", "unavailable")
            ):
                raise ValueError("bad_screen_entities")
            if entity_id not in cleaned:
                cleaned.append(entity_id)
        return cleaned

    async def add_child(
        self,
        ha_user_id: str,
        name: str,
        colour: str = "#4e79a7",
        icon: str = "mdi:account",
        screen_entities: list[str] | None = None,
    ) -> dict[str, Any]:
        user = await self.hass.auth.async_get_user(ha_user_id)
        if user is None or getattr(user, "system_generated", False):
            raise ValueError("unknown_user")
        if getattr(user, "is_admin", False):
            raise ValueError("admin_cannot_be_child")
        if ha_user_id in self.settings.get("parents", []):
            raise ValueError("parent_cannot_be_child")
        if any(c.get("ha_user_id") == ha_user_id for c in self.data["children"].values()):
            raise ValueError("already_linked")
        screens = self._clean_screen_entities(list(screen_entities or []))
        child_name = (name or user.name or "Child").strip()
        if len(child_name) > 100:
            raise ValueError("name_too_long")
        child_id = pts.new_id()
        child = {
            "id": child_id,
            "name": child_name,
            "ha_user_id": ha_user_id,
            "colour": colour or "#4e79a7",
            "icon": icon or "mdi:account",
            "screen_entities": screens,
            "active": True,
            "created_at": iso(local_now()),
            "zero_alert_armed": True,
        }
        self.data["children"][child_id] = child
        await self.async_save()
        await self.async_refresh_screen_tracking()
        return child

    async def update_child(self, child_id: str, **fields: Any) -> dict[str, Any]:
        child = self._require_child(child_id)
        changed_screens = False
        if fields.get("name") is not None:
            name = str(fields["name"]).strip()
            if not name:
                raise ValueError("name_required")
            if len(name) > 100:
                raise ValueError("name_too_long")
            child["name"] = name
        if fields.get("colour") is not None:
            child["colour"] = str(fields["colour"])
        if fields.get("icon") is not None:
            child["icon"] = str(fields["icon"])
        if fields.get("screen_entities") is not None:
            child["screen_entities"] = self._clean_screen_entities(fields["screen_entities"])
            changed_screens = True
        await self.async_save()
        if changed_screens:
            await self.async_refresh_screen_tracking()
        return child

    async def archive_child(self, child_id: str, active: bool = False) -> dict[str, Any]:
        child = self._require_child(child_id)
        child["active"] = bool(active)
        if not active:
            await self._close_session(child_id)
        await self.async_save()
        await self.async_refresh_screen_tracking()
        return child

    # ------------------------------------------------------------------ chores

    def _validate_chore_fields(self, fields: dict[str, Any]) -> dict[str, Any]:
        repeat = fields.get("repeat", REPEAT_ONCE)
        if repeat not in REPEATS:
            raise ValueError("bad_repeat")
        points_value = int(fields.get("points", 0))
        if points_value < 0:
            raise ValueError("bad_points")
        if repeat == REPEAT_TEMPLATE:
            early_bonus = 0
            due_time = None
            due_date = None
            hide_after_due = False
            weekdays = []
        else:
            early_bonus = int(fields.get("early_bonus") or 0)
            if early_bonus < 0:
                raise ValueError("bad_early_bonus")
            due_time = fields.get("due_time") or None
            if due_time is not None:
                try:
                    hours, minutes = (int(p) for p in str(due_time).split(":"))
                    if not (0 <= hours < 24 and 0 <= minutes < 60):
                        raise ValueError
                except (ValueError, TypeError):
                    raise ValueError("bad_due_time") from None
            due_date = fields.get("due_date") or None
            if due_date is not None:
                parse_date(due_date)
            if early_bonus > 0 and not due_time:
                raise ValueError("early_bonus_needs_due_time")
            hide_after_due = bool(fields.get("hide_after_due", False))
            if hide_after_due and not (due_date or due_time):
                raise ValueError("hide_when_late_needs_due")
            weekdays = fields.get("weekdays") or []
            if repeat == REPEAT_WEEKDAYS:
                if not weekdays or any(int(d) not in range(7) for d in weekdays):
                    raise ValueError("bad_weekdays")
            else:
                weekdays = []
        title = str(fields.get("title", "")).strip()
        if not title:
            raise ValueError("title_required")
        if len(title) > 200:
            raise ValueError("title_too_long")
        note = str(fields.get("note") or "")
        if len(note) > 500:
            raise ValueError("note_too_long")
        return {
            "title": title,
            "points": points_value,
            "repeat": repeat,
            "weekdays": [int(d) for d in weekdays],
            "early_bonus": early_bonus,
            "due_date": due_date,
            "due_time": due_time,
            "hide_after_due": hide_after_due,
            "note": note,
            "icon": str(fields.get("icon") or ""),
            "active": bool(fields.get("active", True)),
        }

    async def add_chore(self, child_id: str, **fields: Any) -> dict[str, Any]:
        self._require_child(child_id)
        clean = self._validate_chore_fields(fields)
        chore_id = pts.new_id()
        chore = {
            "id": chore_id,
            "child_id": child_id,
            "archived": False,
            "created_at": iso(local_now()),
            **clean,
        }
        self.data["chores"][chore_id] = chore
        await self.async_save()
        return chore

    async def add_chore_for_children(
        self, child_ids: list[str], **fields: Any
    ) -> list[dict[str, Any]]:
        """Add one independent chore copy per child in a single save."""
        unique = list(dict.fromkeys(child_ids or []))
        if not unique:
            raise ValueError("no_children")
        for child_id in unique:
            child = self._require_child(child_id)
            if not child.get("active", True):
                raise ValueError("child_inactive")
        clean = self._validate_chore_fields(fields)
        created_at = iso(local_now())
        created = []
        for child_id in unique:
            chore_id = pts.new_id()
            chore = {
                "id": chore_id,
                "child_id": child_id,
                "archived": False,
                "created_at": created_at,
                **copy.deepcopy(clean),
            }
            self.data["chores"][chore_id] = chore
            created.append(chore)
        await self.async_save()
        return created

    async def update_chore(self, chore_id: str, **fields: Any) -> dict[str, Any]:
        chore = self.data["chores"].get(chore_id)
        if chore is None:
            raise ValueError("unknown_chore")
        if chore.get("archived"):
            raise ValueError("chore_archived")
        merged = dict(chore)
        for key, value in fields.items():
            merged[key] = value
        clean = self._validate_chore_fields(merged)
        chore.update(clean)
        await self.async_save()
        return chore

    async def set_chore_active(self, chore_id: str, active: bool) -> dict[str, Any]:
        return await self.update_chore(chore_id, active=bool(active))

    async def archive_chore(self, chore_id: str) -> dict[str, Any]:
        chore = self.data["chores"].get(chore_id)
        if chore is None:
            raise ValueError("unknown_chore")
        chore["archived"] = True
        chore["active"] = False
        await self.async_save()
        return chore

    # ------------------------------------------------------------------ submissions

    async def submit_done(
        self, child_id: str, chore_id: str, now: datetime | None = None
    ) -> dict[str, Any]:
        now = as_local(now) if now else local_now()
        child = self._require_child(child_id)
        if not child.get("active", True):
            raise ValueError("child_inactive")
        chore = self.data["chores"].get(chore_id)
        if chore is None:
            raise ValueError("unknown_chore")
        if chore.get("child_id") != child_id:
            raise PermissionDenied("not_your_chore")
        if chore.get("archived") or not chore.get("active", True):
            raise ValueError("chore_inactive")
        today = local_day(now)
        if not chore_scheduled_on(chore, today):
            raise ValueError("not_scheduled_today")
        day_s = today.isoformat()
        repeat = chore.get("repeat", REPEAT_ONCE)
        if repeat == REPEAT_TEMPLATE:
            if pending_for_chore(self.data, chore_id):
                raise ValueError("already_pending")
        elif repeat == REPEAT_ONCE:
            if has_approved_submission(self.data, chore_id):
                raise ValueError("already_done")
            if pending_for_chore(self.data, chore_id):
                raise ValueError("already_pending")
        else:
            if submission_for_day(self.data, chore_id, day_s, STATUS_PENDING):
                raise ValueError("already_pending")
            if submission_for_day(self.data, chore_id, day_s, STATUS_APPROVED):
                raise ValueError("already_done")

        deadline = chore_deadline(chore, today)
        submission = make_submission(chore, now, deadline)
        self.data["submissions"][submission["id"]] = submission
        await self.async_save()
        snapshot = submission["snapshot"]
        self.hass.bus.async_fire(
            EVENT_SUBMITTED,
            {
                "submission_id": submission["id"],
                "child_id": child_id,
                "chore_id": chore_id,
                "points": snapshot["points"],
                "early_earned": submission["early_earned"],
                "day": snapshot["day"],
            },
        )
        await self.async_notify_done(submission, child)
        return submission

    async def approve_submission(
        self,
        submission_id: str,
        bonus_points: int | None = None,
        decided_by: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        now = as_local(now) if now else local_now()
        submission = self.data["submissions"].get(submission_id)
        if submission is None:
            raise ValueError("unknown_submission")
        if submission.get("status") != STATUS_PENDING:
            raise AlreadyDecidedError(submission.get("status", "decided"))
        bonus = 0 if bonus_points is None else int(bonus_points)
        if bonus < 0:
            raise ValueError("bad_bonus")
        approve_submission(self.data, submission, decided_by, bonus, now)
        await self.async_save()
        self.hass.bus.async_fire(
            EVENT_APPROVED,
            {
                "submission_id": submission_id,
                "child_id": submission["child_id"],
                "chore_id": submission["chore_id"],
                "points": self._submission_total(submission),
                "bonus_points": bonus,
            },
        )
        return submission

    async def reject_submission(
        self,
        submission_id: str,
        reason: str | None = None,
        decided_by: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        now = as_local(now) if now else local_now()
        submission = self.data["submissions"].get(submission_id)
        if submission is None:
            raise ValueError("unknown_submission")
        if submission.get("status") != STATUS_PENDING:
            raise AlreadyDecidedError(submission.get("status", "decided"))
        if reason is not None and len(reason.strip()) > 200:
            raise ValueError("reason_too_long")
        reject_submission(submission, decided_by, reason, now)
        await self.async_save()
        self.hass.bus.async_fire(
            EVENT_REJECTED,
            {
                "submission_id": submission_id,
                "child_id": submission["child_id"],
                "chore_id": submission["chore_id"],
                "reason": submission.get("reject_reason"),
            },
        )
        return submission

    @staticmethod
    def _submission_total(submission: dict[str, Any]) -> int:
        snapshot = submission.get("snapshot") or {}
        total = int(snapshot.get("points", 0))
        if submission.get("early_earned"):
            total += int(snapshot.get("early_bonus", 0))
        total += int(submission.get("bonus_points", 0) or 0)
        return total

    # ------------------------------------------------------------------ adjustments & buying

    async def adjust_points(
        self,
        child_id: str,
        delta: int,
        reason: str | None = None,
        now: datetime | None = None,
    ) -> int:
        self._require_child(child_id)
        balance = ledger_balance(self.data, child_id)
        actual = int(delta)
        if actual < 0:
            actual = -min(abs(actual), balance)
        if actual == 0:
            return 0
        add_ledger(
            self.data,
            child_id,
            actual,
            REASON_ADJUSTMENT,
            ref_id=None,
            at=iso(as_local(now) if now else local_now()),
            note=reason,
        )
        await self.async_save()
        return actual

    async def adjust_minutes(
        self, child_id: str, delta: int, reason: str | None = None, now: datetime | None = None
    ) -> int:
        child = self._require_child(child_id)
        delta = int(delta)
        if delta > 0:
            add_credit(
                self.data,
                child_id,
                delta,
                0,
                at=iso(as_local(now) if now else local_now()),
                note=reason,
            )
            child["zero_alert_armed"] = True
            actual = delta
        elif delta < 0:
            pool = pts.minutes_pool(self.data, child_id)
            actual = -min(abs(delta), pool)
            if actual != 0:
                add_credit(
                    self.data,
                    child_id,
                    actual,
                    0,
                    at=iso(as_local(now) if now else local_now()),
                    note=reason,
                )
        else:
            actual = 0
        await self.async_save()
        return actual

    async def buy_minutes(
        self, child_id: str, minutes: int, now: datetime | None = None
    ) -> dict[str, Any]:
        child = self._require_child(child_id)
        if int(minutes) not in BUY_PACKS:
            raise ValueError("bad_pack")
        price, credit = pts.buy_minutes(self.data, child_id, int(minutes))
        child["zero_alert_armed"] = True
        await self.async_save()
        return {"price": price, "credit": credit, "minutes": int(minutes)}

    # ------------------------------------------------------------------ settings

    async def update_settings(self, **fields: Any) -> dict[str, Any]:
        if fields.get("parents") is not None:
            parents = list(dict.fromkeys(fields["parents"]))
            if not parents:
                raise ValueError("parents_required")
            linked = {c.get("ha_user_id") for c in self.data["children"].values()}
            for user_id in parents:
                user = await self.hass.auth.async_get_user(user_id)
                if user is None or getattr(user, "system_generated", False):
                    raise ValueError("unknown_user")
                if user_id in linked:
                    raise ValueError("child_cannot_be_parent")
            self.settings["parents"] = parents
        if fields.get("notify_devices") is not None:
            devices = fields["notify_devices"]
            if not isinstance(devices, list) or any(not isinstance(d, str) for d in devices):
                raise ValueError("bad_notify_devices")
            self.settings["notify_devices"] = list(dict.fromkeys(devices))
        if fields.get("minutes_per_point") is not None:
            value = int(fields["minutes_per_point"])
            if value <= 0:
                raise ValueError("bad_rate")
            self.settings["minutes_per_point"] = value
        if fields.get("approve_bonus") is not None:
            value = int(fields["approve_bonus"])
            if value < 0:
                raise ValueError("bad_approve_bonus")
            self.settings["approve_bonus"] = value
        await self.async_save()
        return dict(self.settings)

    def notify_devices_available(self) -> list[str]:
        services = self.hass.services.async_services().get("notify", {})
        return sorted(name for name in services if name.startswith("mobile_app_"))

    async def async_notify_parents(
        self, title: str, message: str, data: dict[str, Any] | None = None
    ) -> None:
        payload: dict[str, Any] = {"title": title, "message": message}
        if data:
            payload["data"] = data
        for service in list(self.settings.get("notify_devices", [])):
            if not self.hass.services.has_service("notify", service):
                continue
            await self.hass.services.async_call("notify", service, payload, blocking=False)

    async def async_notify_done(self, submission: dict[str, Any], child: dict[str, Any]) -> None:
        snapshot = submission.get("snapshot") or {}
        title = f"{child['name']} pressed Done"
        message = f"{snapshot.get('title', 'Chore')} (+{snapshot.get('points', 0)} points)"
        if submission.get("early_earned") and snapshot.get("early_bonus"):
            message += f", early bonus +{snapshot['early_bonus']}"
        bonus = pts.approve_bonus_default(self.data)
        actions = [
            {"action": f"{ACTION_APPROVE}:{submission['id']}", "title": "Approve"},
            {
                "action": f"{ACTION_APPROVE_BONUS}:{submission['id']}:{bonus}",
                "title": f"Approve +{bonus}",
            },
            {"action": f"{ACTION_REJECT}:{submission['id']}", "title": "Reject"},
        ]
        await self.async_notify_parents(
            title,
            message,
            {"actions": actions, "tag": f"family_chores_{submission['id']}"},
        )

    async def _async_notify_zero(self, child: dict[str, Any]) -> None:
        self.hass.bus.async_fire(
            EVENT_SCREEN_TIME_ZERO, {"child_id": child["id"], "name": child["name"]}
        )
        await self.async_notify_parents(
            "Family Chores", f"{child['name']} has used all screen time"
        )

    async def _async_already_decided(self, submission: dict[str, Any]) -> None:
        try:
            from homeassistant.components import persistent_notification

            persistent_notification.async_create(
                self.hass,
                f"This chore was already {submission.get('status')}.",
                title="Family Chores",
            )
        except Exception:  # pragma: no cover - notification is best effort
            _LOGGER.debug("Could not create persistent notification")

    async def _async_on_mobile_action(self, event: Any) -> None:
        action = (event.data or {}).get("action") or ""
        user_id = getattr(getattr(event, "context", None), "user_id", None)
        if user_id and not self.is_parent(user_id):
            return
        if action.startswith(ACTION_APPROVE_BONUS + ":"):
            parts = action.split(":")
            if len(parts) < 3:
                return
            submission_id, bonus = parts[1], int(parts[2])
            await self._handle_action("approve", submission_id, user_id, bonus)
        elif action.startswith(ACTION_APPROVE + ":"):
            submission_id = action.split(":", 1)[1]
            await self._handle_action("approve", submission_id, user_id, None)
        elif action.startswith(ACTION_REJECT + ":"):
            submission_id = action.split(":", 1)[1]
            await self._handle_action("reject", submission_id, user_id, None)

    async def _handle_action(
        self, kind: str, submission_id: str, user_id: str | None, bonus: int | None
    ) -> None:
        submission = self.data["submissions"].get(submission_id)
        if submission is None:
            return
        if submission.get("status") != STATUS_PENDING:
            await self._async_already_decided(submission)
            return
        try:
            if kind == "approve":
                await self.approve_submission(submission_id, bonus, user_id)
            else:
                await self.reject_submission(submission_id, None, user_id)
        except (AlreadyDecidedError, ValueError):
            await self._async_already_decided(submission)

    # ------------------------------------------------------------------ screen tracking

    async def async_resubscribe_screens(self) -> None:
        if self._unsub_screens:
            self._unsub_screens()
            self._unsub_screens = None
        entities: list[str] = []
        for child in self.data["children"].values():
            if child.get("active", True):
                entities.extend(child.get("screen_entities") or [])
        entities = list(dict.fromkeys(entities))
        if entities:
            self._unsub_screens = async_track_state_change_event(
                self.hass, entities, self._async_on_screen_state
            )

    async def async_refresh_screen_tracking(self) -> None:
        await self.async_resubscribe_screens()
        await self.async_sync_screen_sessions()
        await self._ensure_screen_timer()

    def _screen_on_entity(self, child: dict[str, Any]) -> str | None:
        for entity_id in child.get("screen_entities") or []:
            state = self.hass.states.get(entity_id)
            if state is not None and state.state == STATE_ON:
                return entity_id
        return None

    def _screen_on_for_child(self, child: dict[str, Any]) -> bool:
        return self._screen_on_entity(child) is not None

    async def async_sync_screen_sessions(self, now: datetime | None = None) -> None:
        now = as_local(now) if now else local_now()
        sessions = self.data.setdefault("screen_sessions", {})
        changed = False
        for child in self.data["children"].values():
            if not child.get("active", True):
                if child["id"] in sessions:
                    await self._close_session(child["id"], now)
                    changed = True
                continue
            active_entity = self._screen_on_entity(child)
            session = sessions.get(child["id"])
            if active_entity and not session:
                sessions[child["id"]] = {
                    "started_at": iso(now),
                    "last_at": iso(now),
                    "entity_id": active_entity,
                }
                changed = True
                await self._maybe_zero_alert(child, starting=True)
            elif not active_entity and session:
                await self._close_session(child["id"], now)
                changed = True
        if changed:
            await self.async_save()
        await self._ensure_screen_timer()

    async def _ensure_screen_timer(self) -> None:
        sessions = self.data.get("screen_sessions") or {}
        if sessions and self._unsub_interval is None:
            self._unsub_interval = async_track_time_interval(
                self.hass, self._async_screen_tick, timedelta(seconds=60)
            )
        elif not sessions and self._unsub_interval is not None:
            self._unsub_interval()
            self._unsub_interval = None

    async def _async_on_screen_state(self, event: Any) -> None:
        entity_id = (event.data or {}).get("entity_id")
        now = local_now()
        touched = False
        for child in self.data["children"].values():
            if not child.get("active", True):
                continue
            if entity_id not in (child.get("screen_entities") or []):
                continue
            touched = True
            active_entity = self._screen_on_entity(child)
            session = self.data.setdefault("screen_sessions", {}).get(child["id"])
            if active_entity and not session:
                self.data["screen_sessions"][child["id"]] = {
                    "started_at": iso(now),
                    "last_at": iso(now),
                    "entity_id": active_entity,
                }
                await self._maybe_zero_alert(child, starting=True)
            elif not active_entity and session:
                await self._close_session(child["id"], now)
        if touched:
            await self.async_save()
            await self._ensure_screen_timer()

    async def _async_screen_tick(self, now: datetime) -> None:
        await self.tick_screen_time(now)

    async def tick_screen_time(self, now: datetime | None = None) -> None:
        """Record whole minutes for every open screen session up to now."""
        now = as_local(now) if now else local_now()
        sessions = self.data.setdefault("screen_sessions", {})
        changed = False
        for child_id in list(sessions):
            child = self.data["children"].get(child_id)
            if child is None:
                sessions.pop(child_id, None)
                changed = True
                continue
            session = sessions[child_id]
            last_at = parse_datetime(session.get("last_at") or session["started_at"])
            segments = split_by_day(last_at, now)
            if not segments:
                continue
            for day_value, seg_start, seg_end, minutes in segments:
                await self._record_usage(
                    child,
                    session.get("entity_id", "screen"),
                    day_value,
                    seg_start,
                    seg_end,
                    minutes,
                )
            session["last_at"] = iso(segments[-1][2])
            changed = True
        if changed:
            await self.async_save()
        await self._ensure_screen_timer()

    async def _record_usage(
        self,
        child: dict[str, Any],
        entity_id: str,
        day_value: str,
        seg_start: datetime,
        seg_end: datetime,
        minutes: int,
    ) -> None:
        pool_before = pts.minutes_pool(self.data, child["id"])
        over = max(0, minutes - pool_before)
        row = {
            "id": pts.new_id(),
            "child_id": child["id"],
            "entity_id": entity_id,
            "started_at": iso(seg_start),
            "ended_at": iso(seg_end),
            "minutes": int(minutes),
            "over_minutes": int(over),
            "day": day_value,
        }
        self.data.setdefault("screen_usage", []).append(row)
        if pts.minutes_pool(self.data, child["id"]) == 0:
            await self._maybe_zero_alert(child, starting=pool_before <= 0)

    async def _maybe_zero_alert(self, child: dict[str, Any], starting: bool) -> None:
        if pts.minutes_pool(self.data, child["id"]) > 0:
            return
        if not child.get("zero_alert_armed", True):
            return
        child["zero_alert_armed"] = False
        await self._async_notify_zero(child)

    async def _close_session(self, child_id: str, now: datetime | None = None) -> None:
        now = as_local(now) if now else local_now()
        sessions = self.data.setdefault("screen_sessions", {})
        session = sessions.pop(child_id, None)
        if not session:
            return
        child = self.data["children"].get(child_id)
        if child is None:
            return
        last_at = parse_datetime(session.get("last_at") or session["started_at"])
        for day_value, seg_start, seg_end, minutes in split_by_day(last_at, now):
            await self._record_usage(
                child,
                session.get("entity_id", "screen"),
                day_value,
                seg_start,
                seg_end,
                minutes,
            )
        await self._ensure_screen_timer()

    async def _async_midnight(self, _now: datetime) -> None:
        async_dispatcher_send(self.hass, SIGNAL_UPDATED)

    # ------------------------------------------------------------------ views

    def _early_text(self, chore: dict[str, Any], day: date) -> str | None:
        if int(chore.get("early_bonus") or 0) <= 0:
            return None
        deadline = chore_deadline(chore, day)
        if deadline is None:
            return None
        return f"+{chore['early_bonus']} if done by {deadline.strftime('%H:%M')}"

    def _submission_view(self, submission: dict[str, Any]) -> dict[str, Any]:
        snapshot = submission.get("snapshot") or {}
        return {
            "id": submission["id"],
            "child_id": submission["child_id"],
            "chore_id": submission["chore_id"],
            "status": submission["status"],
            "created_at": submission.get("created_at"),
            "decided_at": submission.get("decided_at"),
            "early_earned": submission.get("early_earned", False),
            "bonus_points": submission.get("bonus_points", 0),
            "reject_reason": submission.get("reject_reason"),
            "title": snapshot.get("title", ""),
            "points": snapshot.get("points", 0),
            "early_bonus": snapshot.get("early_bonus", 0),
            "due_at": snapshot.get("due_at"),
            "day": snapshot.get("day"),
        }

    def get_child_page_data(
        self, child: dict[str, Any], now: datetime | None = None
    ) -> dict[str, Any]:
        now = as_local(now) if now else local_now()
        today = local_day(now)
        day_s = today.isoformat()
        child_id = child["id"]
        chores = []
        for chore in self.data["chores"].values():
            if chore.get("child_id") != child_id:
                continue
            if not is_visible_on_child_page(self.data, chore, today, now):
                continue
            pending = self._pending_for_child_chore(child_id, chore["id"], day_s, chore)
            repeat = chore.get("repeat", REPEAT_ONCE)
            status = "waiting" if pending else "to_do"
            deadline = chore_deadline(chore, today)
            if not pending and repeat != REPEAT_TEMPLATE and deadline and now > deadline:
                status = "late"
            approved_today = 0
            if repeat == REPEAT_TEMPLATE:
                approved_today = sum(
                    1
                    for s in self.data["submissions"].values()
                    if s.get("chore_id") == chore["id"]
                    and s.get("status") == STATUS_APPROVED
                    and (s.get("snapshot") or {}).get("day") == day_s
                )
            chores.append(
                {
                    "id": chore["id"],
                    "title": chore["title"],
                    "icon": chore.get("icon", ""),
                    "note": chore.get("note", ""),
                    "points": int(chore.get("points", 0)),
                    "early_bonus": int(chore.get("early_bonus", 0)),
                    "early_text": self._early_text(chore, today),
                    "due_at": iso(deadline) if deadline else None,
                    "status": status,
                    "repeat": repeat,
                    "approved_today": approved_today,
                }
            )
        chores.sort(key=lambda c: c["title"])

        submissions = [
            self._submission_view(s)
            for s in self.data["submissions"].values()
            if s.get("child_id") == child_id
        ]
        submissions.sort(key=lambda s: s.get("created_at") or "", reverse=True)
        waiting = [s for s in submissions if s["status"] == STATUS_PENDING]
        history_submissions = [
            s for s in submissions if s["status"] in (STATUS_APPROVED, STATUS_REJECTED)
        ]
        ledger = [row for row in self.data.get("ledger", []) if row.get("child_id") == child_id]
        ledger.sort(key=lambda r: r.get("at") or "", reverse=True)
        usage = [
            row for row in self.data.get("screen_usage", []) if row.get("child_id") == child_id
        ]
        usage.sort(key=lambda r: r.get("started_at") or "", reverse=True)
        credits = [
            row for row in self.data.get("screen_credits", []) if row.get("child_id") == child_id
        ]
        credits.sort(key=lambda r: r.get("at") or "", reverse=True)

        return {
            "linked": True,
            "child": {
                "id": child_id,
                "name": child["name"],
                "colour": child.get("colour", "#4e79a7"),
                "icon": child.get("icon", "mdi:account"),
            },
            "points": ledger_balance(self.data, child_id),
            "minutes_left": pts.minutes_pool(self.data, child_id),
            "used_today": pts.used_today(self.data, child_id, day_s),
            "over_minutes": pts.total_over(self.data, child_id),
            "time_is_up": pts.minutes_pool(self.data, child_id) == 0,
            "minutes_per_point": pts.minutes_per_point(self.data),
            "buy_packs": [
                {"minutes": m, "price": pts.price_in_points(m, pts.minutes_per_point(self.data))}
                for m in BUY_PACKS
            ],
            "chores": chores,
            "waiting": waiting,
            "history": history_submissions,
            "ledger": ledger,
            "screen_credits": credits,
            "screen_usage": usage,
        }

    def _pending_for_child_chore(
        self, child_id: str, chore_id: str, day_s: str, chore: dict[str, Any]
    ) -> dict[str, Any] | None:
        repeat = chore.get("repeat", REPEAT_ONCE)
        if repeat in (REPEAT_ONCE, REPEAT_TEMPLATE):
            return pending_for_chore(self.data, chore_id)
        return submission_for_day(self.data, chore_id, day_s, STATUS_PENDING)

    async def get_parent_data(self, now: datetime | None = None) -> dict[str, Any]:
        now = as_local(now) if now else local_now()
        today = local_day(now)
        day_s = today.isoformat()
        children = []
        for child in self.data["children"].values():
            child_id = child["id"]
            children.append(
                {
                    "id": child_id,
                    "name": child["name"],
                    "ha_user_id": child.get("ha_user_id"),
                    "colour": child.get("colour", "#4e79a7"),
                    "icon": child.get("icon", "mdi:account"),
                    "active": child.get("active", True),
                    "screen_entities": list(child.get("screen_entities") or []),
                    "points": ledger_balance(self.data, child_id),
                    "minutes_left": pts.minutes_pool(self.data, child_id),
                    "used_today": pts.used_today(self.data, child_id, day_s),
                    "over_minutes": pts.total_over(self.data, child_id),
                    "pending_count": sum(
                        1
                        for s in self.data["submissions"].values()
                        if s.get("child_id") == child_id and s.get("status") == STATUS_PENDING
                    ),
                }
            )

        child_names = {c["id"]: c["name"] for c in self.data["children"].values()}
        waiting = [
            {
                **self._submission_view(s),
                "child_name": child_names.get(s.get("child_id"), "?"),
            }
            for s in sorted(
                self.data["submissions"].values(), key=lambda s: s.get("created_at") or ""
            )
            if s.get("status") == STATUS_PENDING
        ]

        today_view = []
        for child in self.data["children"].values():
            if not child.get("active", True):
                continue
            items = []
            for chore in self.data["chores"].values():
                if chore.get("child_id") != child["id"] or chore.get("archived"):
                    continue
                status = chore_status_on_day(self.data, chore, today, today, now)
                if status == "not_scheduled":
                    continue
                repeat = chore.get("repeat", REPEAT_ONCE)
                approved_today = 0
                if repeat == REPEAT_TEMPLATE:
                    approved_today = sum(
                        1
                        for s in self.data["submissions"].values()
                        if s.get("chore_id") == chore["id"]
                        and s.get("status") == STATUS_APPROVED
                        and (s.get("snapshot") or {}).get("day") == day_s
                    )
                items.append(
                    {
                        "chore_id": chore["id"],
                        "title": chore["title"],
                        "points": int(chore.get("points", 0)),
                        "status": status,
                        "repeat": repeat,
                        "approved_today": approved_today,
                    }
                )
            earlier_waiting = [
                {
                    **self._submission_view(s),
                    "child_name": child["name"],
                }
                for s in sorted(
                    self.data["submissions"].values(),
                    key=lambda s: s.get("created_at") or "",
                )
                if s.get("child_id") == child["id"]
                and s.get("status") == STATUS_PENDING
                and (s.get("snapshot") or {}).get("day", "") < day_s
            ]
            today_view.append(
                {
                    "child_id": child["id"],
                    "name": child["name"],
                    "chores": items,
                    "earlier_waiting": earlier_waiting,
                }
            )

        chores = []
        for chore in self.data["chores"].values():
            chores.append(
                {
                    "id": chore["id"],
                    "child_id": chore["child_id"],
                    "title": chore["title"],
                    "points": chore.get("points", 0),
                    "early_bonus": chore.get("early_bonus", 0),
                    "repeat": chore.get("repeat", REPEAT_ONCE),
                    "weekdays": list(chore.get("weekdays") or []),
                    "due_date": chore.get("due_date"),
                    "due_time": chore.get("due_time"),
                    "hide_after_due": chore.get("hide_after_due", False),
                    "note": chore.get("note", ""),
                    "icon": chore.get("icon", ""),
                    "active": chore.get("active", True),
                    "archived": chore.get("archived", False),
                }
            )

        history = []
        for row in self.data.get("ledger", []):
            history.append(
                {
                    "type": "ledger",
                    **row,
                    "child_name": child_names.get(row.get("child_id"), "?"),
                }
            )
        for row in self.data.get("screen_usage", []):
            history.append(
                {
                    "type": "usage",
                    **row,
                    "child_name": child_names.get(row.get("child_id"), "?"),
                }
            )
        for row in self.data.get("screen_credits", []):
            history.append(
                {
                    "type": "credit",
                    **row,
                    "child_name": child_names.get(row.get("child_id"), "?"),
                }
            )
        history.sort(key=lambda r: r.get("at") or r.get("started_at") or "", reverse=True)

        return {
            "children": children,
            "waiting": waiting,
            "today": today_view,
            "chores": chores,
            "history": history[:200],
            "available_users": await self.available_child_users(),
            "settings": {
                "parents": self._parents_payload(),
                "parent_users": await self.available_parent_users(),
                "notify_devices": list(self.settings.get("notify_devices", [])),
                "notify_devices_available": self.notify_devices_available(),
                "minutes_per_point": pts.minutes_per_point(self.data),
                "approve_bonus": pts.approve_bonus_default(self.data),
            },
            "approve_bonus": pts.approve_bonus_default(self.data),
            "minutes_per_point": pts.minutes_per_point(self.data),
        }

    # ------------------------------------------------------------------ reports

    def _resolve_range(
        self, range_key: str, start: str | None, end: str | None, today: date
    ) -> tuple[date, date]:
        if range_key == "this_week":
            start_d = today - timedelta(days=today.weekday())
            return start_d, today
        if range_key == "last_week":
            monday = today - timedelta(days=today.weekday() + 7)
            return monday, monday + timedelta(days=6)
        if range_key == "this_month":
            return today.replace(day=1), today
        if range_key == "custom":
            if not start or not end:
                raise ValueError("start_and_end_required")
            start_d = parse_date(start)
            end_d = parse_date(end)
            if end_d < start_d:
                raise ValueError("bad_range")
            return start_d, end_d
        raise ValueError("bad_range")

    def get_report(
        self,
        child_id: str,
        range_key: str = "this_week",
        start: str | None = None,
        end: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        self._require_child(child_id)
        now = as_local(now) if now else local_now()
        today = local_day(now)
        start_d, end_d = self._resolve_range(range_key, start, end, today)
        start_s, end_s = start_d.isoformat(), end_d.isoformat()

        submissions = [
            s for s in self.data["submissions"].values() if s.get("child_id") == child_id
        ]
        approved_in_range = [
            s
            for s in submissions
            if s.get("status") == STATUS_APPROVED
            and start_s <= (s.get("snapshot") or {}).get("day", "") <= end_s
        ]

        chores = [c for c in self.data["chores"].values() if c.get("child_id") == child_id]

        by_chore: dict[str, dict[str, Any]] = {}
        for chore in chores:
            approved = [s for s in approved_in_range if s.get("chore_id") == chore["id"]]
            points_paid = sum(self._submission_total(s) for s in approved)
            missed = 0
            repeat = chore.get("repeat", REPEAT_ONCE)
            if repeat == REPEAT_TEMPLATE:
                missed = 0
            elif repeat == REPEAT_ONCE:
                if chore.get("due_date"):
                    due = parse_date(chore["due_date"])
                    if start_d <= due <= end_d and is_missed_one_off(self.data, chore, today):
                        missed = 1
                    elif (
                        start_d <= due <= end_d
                        and due < today
                        and not any(
                            s.get("chore_id") == chore["id"] and s.get("status") == STATUS_APPROVED
                            for s in submissions
                        )
                    ):
                        missed = 1
            else:
                created = chore.get("created_at")
                cursor = start_d
                if created:
                    try:
                        cursor = max(start_d, local_day(parse_datetime(created)))
                    except ValueError:
                        cursor = start_d
                while cursor <= min(end_d, today - timedelta(days=1)):
                    if chore_scheduled_on(chore, cursor):
                        if not self._approved_on_day(submissions, chore["id"], cursor.isoformat()):
                            missed += 1
                    cursor += timedelta(days=1)
            by_chore[chore["id"]] = {
                "chore_id": chore["id"],
                "title": chore["title"],
                "approved": len(approved),
                "missed": missed,
                "points_paid": points_paid,
            }

        ledger_in_range = []
        earned = 0
        spent = 0
        for row in self.data.get("ledger", []):
            if row.get("child_id") != child_id:
                continue
            row_day = local_day(parse_datetime(row["at"])).isoformat() if row.get("at") else ""
            if not (start_s <= row_day <= end_s):
                continue
            ledger_in_range.append(row)
            delta = int(row.get("delta_points", 0))
            if delta >= 0:
                earned += delta
            else:
                spent += -delta

        credits_in_range = [
            row
            for row in self.data.get("screen_credits", [])
            if row.get("child_id") == child_id
            and start_s
            <= (local_day(parse_datetime(row["at"])).isoformat() if row.get("at") else "")
            <= end_s
        ]
        usage_in_range = [
            row
            for row in self.data.get("screen_usage", [])
            if row.get("child_id") == child_id and start_s <= row.get("day", "") <= end_s
        ]
        minutes_bought = sum(int(r.get("minutes", 0)) for r in credits_in_range)
        minutes_used = sum(int(r.get("minutes", 0)) for r in usage_in_range)
        over_minutes = sum(int(r.get("over_minutes", 0)) for r in usage_in_range)

        day_by_day = []
        cursor = start_d
        while cursor <= end_d:
            d_s = cursor.isoformat()
            approved_count = sum(
                1 for s in approved_in_range if (s.get("snapshot") or {}).get("day") == d_s
            )
            points_that_day = sum(
                int(r.get("delta_points", 0))
                for r in ledger_in_range
                if r.get("at")
                and local_day(parse_datetime(r["at"])).isoformat() == d_s
                and int(r.get("delta_points", 0)) > 0
            )
            minutes_day = sum(
                int(r.get("minutes", 0)) for r in usage_in_range if r.get("day") == d_s
            )
            day_by_day.append(
                {
                    "date": d_s,
                    "chores_approved": approved_count,
                    "points": points_that_day,
                    "screen_minutes": minutes_day,
                }
            )
            cursor += timedelta(days=1)

        history = []
        for row in ledger_in_range:
            history.append({"type": "ledger", **row})
        for row in usage_in_range:
            history.append({"type": "usage", **row})
        for row in credits_in_range:
            history.append({"type": "credit", **row})
        history.sort(key=lambda r: r.get("at") or r.get("started_at") or "", reverse=True)

        return {
            "child_id": child_id,
            "range": {"key": range_key, "start": start_s, "end": end_s},
            "summary": {
                "points_earned": earned,
                "points_spent": spent,
                "points_balance": ledger_balance(self.data, child_id),
                "chores_approved": len(approved_in_range),
                "chores_missed": sum(v["missed"] for v in by_chore.values()),
                "minutes_bought": minutes_bought,
                "minutes_used": minutes_used,
                "over_minutes": over_minutes,
            },
            "day_by_day": day_by_day,
            "by_chore": sorted(by_chore.values(), key=lambda v: v["title"]),
            "history": history,
        }

    @staticmethod
    def _approved_on_day(submissions: list[dict[str, Any]], chore_id: str, day_value: str) -> bool:
        return any(
            s.get("chore_id") == chore_id
            and s.get("status") == STATUS_APPROVED
            and (s.get("snapshot") or {}).get("day") == day_value
            for s in submissions
        )
