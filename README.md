# Family Chores

A small Home Assistant custom integration for family chores.

A child taps **Done** on their own child page. A parent **approves** it. The child collects **points**. Points buy **screen time**, and Home Assistant records the screen time used from the child's device.

- Child side: one HA custom panel (`/family-chores`) for the logged-in non-admin HA user, in the Home Assistant Android companion app.
- Parent side: a separate HA dashboard (`/family-chores-parents`) registered by the integration and checked on the server against the parent user list (admin or non-admin).
- Both pages have a top bar with the page title, **Back** and **Home** buttons.
- Source of truth: Home Assistant. Data is stored in `.storage/family_chores` (local, backed up with HA). No cloud service.

## Requirements

- Home Assistant 2026.2 or newer.
- Home Assistant Android companion app on each child's device.
- One non-admin HA user per child, and one or more HA users as parents (admin or non-admin).
- For screen-time tracking on an Android phone: the HA companion app's screen-on entity, usually `binary_sensor.<device>_interactive`.

## Install

1. In HACS (or the Home Assistant Marketplace), add this repository `mretallack/family-chores` as a custom repository of type **Integration**, or install the integration from the repository's latest release.
2. Restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration → Family Chores**.
4. Pick the parent HA users and save. Any non-system HA user can be picked (admins are ticked by default); at least one parent is required. The integration creates its storage, sensors, child panel and parent dashboard.

The integration is also available from **Settings → Devices & services → Family Chores → Configure** to edit parents or add a child without opening the parent dashboard.

**Sidebar visibility:** Home Assistant has no per-user sidebar setting for custom panels, so both **Family Chores** and **Family Chores (Parents)** appear in the sidebar for every logged-in user. The data is guarded on the server: a user who is not a parent sees **Parents only** on the parent page, and a user with no linked child sees **No chores linked to this account** on the child page.

### Manual install

Copy `custom_components/family_chores/` into your HA `config/custom_components/` folder, restart HA, then add the integration.

## First setup

Children and chores are added after the integration is set up.

1. Make sure each child has a non-admin HA user (**Settings → People → Users → Add user**). The integration never creates HA users.
2. Open **Family Chores (Parents)** in the HA sidebar as a parent user.
3. **Children → Add child**: pick the non-admin HA user (only unlinked non-admin users who are not parents are listed), type a name, pick a colour and icon, and save. Admin users and parents cannot be linked as children.
4. **Children → Screens**: use the search box and tick the child's screen entities (for Android, `binary_sensor.<device>_interactive`), then save. The picker lists on/off entities from HA (`binary_sensor`, `switch` or `input_boolean`). Any linked screen on counts, once per child even if two are on at once.
5. **Chores → Add chore** (at the bottom of the chores list): tick one or more children, then set the name, points, repeat (one-off, every day, chosen weekdays, or template), and optionally icon, note, due date/time, early bonus (needs a due time), hide when late, and active. Each ticked child gets their own independent copy of the chore. For a template chore the due and late fields are hidden and cleared on save.
6. **Settings**: choose which HA users are parents (admin or non-admin, not linked children; at least one parent is kept), tick the `mobile_app` notify devices that should get alerts, set the rate (minutes per point, default **5**) and the **Approve +N** bonus (default **2**). Each setting has a short help line under it.

### Child devices

1. Sign in to the HA companion app on the child's phone with the child's HA user.
2. Open **Family Chores** in the app's menu. The page uses the logged-in user and shows only that child's chores, points, screen time and history. There is no child picker.
3. Optional: pin the HA app or the Family Chores page on the phone so it is easy to find.
4. An HA user with no linked child sees "No chores linked to this account." A newly linked child with no chores sees "No chores yet."

A child can only submit Done for their own chores and buy screen time with their own points. Parent actions, other children's data, approvals and settings are refused on the server.

## How it works

- **Done**: the chore is snapshotted (name, points, early bonus, due time, day) and waits for a parent. A scheduled chore has one Done per day (waiting or approved); after approval it is done for that day (one-off chores disappear, daily/weekday chores return on their next day). A rejected chore returns to the child and may be tried again the same day with no limit.
- **Template chores**: for ad hoc jobs like "Take the dog out". A template chore is always on the child page with an **I have done this** button; it has no schedule, no due date and no end date. The child can have one Done waiting at a time. After a parent approves or rejects it the child can press again the same day with no limit, and each approval pays points. The card stays: it says Waiting while pending, then shows **Done N today** after approval. Template chores are never late and never missed; their approvals and points count in reports.
- **Page header**: both pages show a top bar with the title, **Back** (browser history, or `/` when there is none) and **Home** (`/`). Swipe-back still works.
- **Chores page and editor**: the parent **Chores** tab shows the chore list first and **Add chore** at the bottom. Add and edit open a full-page view inside the panel. **Back**, **Cancel**, Save and the phone back gesture return to the list.
- **Several children at once**: creating a chore with several children ticked makes one independent copy per child. Each copy has its own id, Done history and edits; changing or archiving one does not touch the others.
- **Early bonus**: earned when Done is pressed before the chore's due time, not when it is approved. It needs a due time on the chore.
- **Parent bonus**: **Approve** pays the chore points; **Approve +N** adds N bonus points (N is the setting); parents can also enter a custom bonus on the parent page or in the approval service/action. Ledger lines are separate: `chore`, `early_bonus`, `parent_bonus`, `screen_time`, `adjustment`.
- **Points**: balance is the sum of ledger lines and never goes below zero. A minus adjustment takes only what exists. Chore edits only affect future Dones.
- **Buying screen time**: packs are 10, 20 or 30 minutes. Price = minutes / `minutes_per_point`, rounded up to a whole point (default rate 5: 10 min = 2 pts, 20 min = 4 pts, 30 min = 6 pts). Minutes never expire and go into the child's minute pool.
- **Screen tracking**: while any linked screen entity is on, HA records the time in whole minutes. Sessions survive closed pages and HA restarts, and a session crossing midnight is split across the two local days. When the pool reaches zero parents are notified once; a screen starting while already at zero also raises one alert. Adding minutes (buy or adjust) re-arms the alert. Time after zero is kept as **over minutes**. HA does not lock or turn off the device.
- **Notifications**: Done alerts go to every ticked `mobile_app` notify device with actions Approve, Approve +N and Reject. Tapping an old action after another parent already answered shows that it was already approved or rejected and pays nothing extra. Reject from a notification has no reason; a reason can be added on the parent page.
- **Days and missed**: a day is the local calendar day in HA's timezone, reset at midnight. A one-off chore whose due date passes unapproved counts as missed in reports but stays on the child page marked late unless **Hide when late** is set; it can still be done late. A one-off with no due date is never missed. A template chore is never missed.

## Parent dashboard sections

| Section | What it does |
|---|---|
| Waiting | Every pending Done across children: Approve, Approve +N, Reject (optional reason), or a custom bonus amount. |
| Children | Per child: points, minutes left, used today, over minutes, waiting count. Add child, rename, change colour/icon, pick screens with a searchable entity list, archive/reactivate. |
| Today | Per child, today's chores: to do, waiting, approved, late or missed, plus pending Dones from earlier days labelled with their press day. Template chores show waiting or **N approved today**. |
| Chores | Chore list first, **Add chore** at the bottom; add and edit open a full-page view. Tick several children when adding to make an independent copy for each. Turn off/on or archive chores. All fields and validation, including template (any time) chores. |
| History | Recent points, screen-time credits and screen usage per child, with reasons and notes. |
| Adjust | Give or take points with a reason; give or remove minutes (clamped to what exists). |
| Reports | Pick a child and range (this week, last week, this month, two dates): summary, day by day, by chore and full history in range. |
| Settings | Parent users (admin or non-admin), mobile_app notify devices, minutes per point, approve bonus. Each setting has a short help line; **Notify devices** explains when alerts are sent and to what. |

## Sensors

Each child gets four sensors (device "Family Chores <name>"):

- `sensor.family_chores_<child>_points` — points balance
- `sensor.family_chores_<child>_pending_chores` — pending Done count
- `sensor.family_chores_<child>_screen_minutes_left` — minutes left in the pool
- `sensor.family_chores_<child>_screen_minutes_used_today` — minutes used today

Attributes include `child_id`, `child_name` and `over_minutes`. Sensors update on every change and at midnight.

## Events

- `family_chores_submitted` — `submission_id`, `child_id`, `chore_id`, `points`, `early_earned`, `day`
- `family_chores_approved` — `submission_id`, `child_id`, `chore_id`, `points`, `bonus_points`
- `family_chores_rejected` — `submission_id`, `child_id`, `chore_id`, `reason`
- `family_chores_screen_time_zero` — `child_id`, `name`

## Services

Parent services: `family_chores.approve`, `family_chores.reject`, `family_chores.add_chore`, `family_chores.edit_chore`, `family_chores.adjust_points`, `family_chores.adjust_minutes`.

Child-facing services: `family_chores.submit_done`, `family_chores.buy_minutes`.

Parent services work for any parent HA user (admin or non-admin) and may be called from automations, scripts or Developer Tools (no HA user context). A call from a child or non-parent HA user is refused. Child-facing services only work for the linked child's own HA user. `repeat` accepts `one_off`, `daily`, `weekdays` or `template`. All services are described in **Developer Tools → Actions**.

## Tests and development

```bash
pip install -r requirements-dev.txt
black --check custom_components tests
isort --check-only custom_components tests
PYTHONPATH=. pytest tests/ -v --cov=custom_components/family_chores --cov-report=term-missing --cov-fail-under=90
```

The tests use `pytest-homeassistant-custom-component` (a fake Home Assistant core in-process) with real HA user fixtures, a temp HA store, mock `mobile_app` notify services and freezegun. CI runs the same checks plus HACS validation and hassfest.

## Screenshots

Screenshots of the child page and parent dashboard will be added after live-device testing (Phase 9 in `tasks.md`).

## Licence

MIT — see [LICENSE](LICENSE).
