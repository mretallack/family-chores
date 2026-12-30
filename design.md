# Family Chores — Design

Status: draft v0.7 — 2026-12-30 (feedback round 2: separate chore editor, screens entity picker, multi-child chore creation, setting help text)
Repo: `/home/mark/git/family-chores` (branch `main`; remote `origin` is https://github.com/mretallack/family-chores.git, pushed 2026-12-28)

Install target: Home Assistant at home over HTTPS. HA reports version 2026.12.3, timezone `Europe/London`, `config_dir` `/config`.

## 1. Goal

A simple family chore system built around Home Assistant.

A child taps **Done** on a chore. A parent **approves** it. The child collects **points**. Points buy **screen time**, and HA records the screen time used from the child's device.

Home Assistant is the core. It stores the data and handles parent approval. The child sees only the child page.

## 2. Requirements

### Must

| # | Requirement |
|---|---|
| R1 | Simple. The child page "just works": one screen, big buttons, nothing to learn. |
| R2 | Child side is Android only. |
| R3 | Child presses **Done** on a chore. A parent approves or rejects. Only approval gives points. |
| R4 | The child collects a running points balance. |
| R5 | Points can be spent on screen time. HA tracks and records the screen time used. |
| R6 | Home Assistant is the source of truth and where parents approve. |
| R7 | The child page shows only the child side. HA's other pages (lights, automations) may stay open. |
| R8 | Local first. Works on home Wi-Fi. No cloud account, no subscription. |
| R9 | Small and easy to keep working. |

### Should (later is fine)

- More than one child, each with their own chores, points and history.
- A short history the child and parents can see.
- A scheduled chore can be reported once per day. A template chore can be reported many times a day.
- Bonus points and manual point adjustments by a parent.
- Reports for parents (see 6.5).
- Chores appear from HA sensors (e.g. dishwasher done) — later.

### Not now

- Locking or turning off screens when time runs out.
- Pocket money or real money. Points are for screen time only.
- Recipes, family calendar, lessons, shopping list, and the rest of the add-on's features.

## 3. Child side: decision

The children's Android devices already have the Home Assistant companion app. So the child side is a **Home Assistant custom panel** inside that app.

- **One child page for all children.** One panel, one web page, one set of code. No per-child copies.
- The page asks HA who is logged in. HA user → child → that child's data. No name picker or child switch.
- Each child has a **non-admin HA user**. A child with no linked child record sees nothing on the child page beyond a short "no chores linked" note.
- **The parent side is a separate HA dashboard**, not part of the child panel. It is for parent HA users (admin or not). The server checks the parent list; a non-parent who opens it sees a short "Parents only" note. See 6.4.
- **No kiosk or hidden HA menus.** Other HA pages stay as they are: they hold lights, automations and similar. The chores are guarded on the server (section 7): a child cannot approve, reject, adjust, edit chores, or see another child's data.
- **Page header:** both pages (child and parent) have a top bar with the page title, a **Home** button that goes to `/`, and a **Back** button. Back calls `history.back()` when there is history to go back to; otherwise it goes to `/` like Home. Swipe-back still works.
- Screen-pinning the HA app on the phone is optional, to help the child stay on the page.
- A PWA or a small sideloaded Android app was considered as a fallback if the panel approach does not suit. Neither is needed now.

## 4. Architecture

Three parts.

1. **HA custom integration `family_chores`** — the core.
   - Config flow: pick the parent HA users. Any HA user who is not a linked child can be a parent; admins are ticked by default; at least one parent is required. Children and chores are added afterwards on the parent page.
   - Storage: HA `Store` in `.storage/family_chores` (JSON, local to HA, backed up with HA).
   - Entities: sensors per child for points balance, pending count, screen-time minutes left, screen-time minutes used today.
   - Services: parent services `approve`, `reject`, `add_chore`, `edit_chore`, `adjust_points`, `adjust_minutes`; child-facing services `submit_done`, `buy_minutes`.
   - Child API: HA WebSocket commands, authenticated as the HA user. The integration checks the child user may only act for their own child.
   - Child panel: one custom panel registered by the integration, showing the child page for the logged-in child user. A user with no linked child sees a short "no chores linked" note.
   - Parent dashboard: a separate HA dashboard registered by the integration, open to parent HA users only (checked on the server by the parent list). See 6.4.
   - Events for automations: `family_chores_submitted`, `family_chores_approved`, `family_chores_rejected`, `family_chores_screen_time_zero`.
   - Live updates: open pages subscribe over HA WebSocket; every change is pushed to the child page and parent dashboard. Refresh on focus is a fallback.

2. **Child page** (child panel, child user).
   - Points balance.
   - Chores to do with big **Done** buttons. Template chores show an **"I have done this"** button. While a template Done waits the card says **Waiting**. After approval the card stays and shows **Done N today**; the button is there again after the answer. Due time and early bonus shown where set.
   - What is waiting for a parent, approved history, and reject reasons.
   - Screen-time section: minutes left, minutes used today, and **Buy 10 / 20 / 30 min** buttons with their point price. No timer buttons: HA counts from the linked device.

3. **Parent side** (separate HA dashboard, parent user).
   - **Parent dashboard** with sections in 6.4: Waiting, Children, Today, Chores, History, Adjust, Reports, Settings (6.7). The Chores tab lists chores first with **Add chore** at the bottom; add and edit open a full-page view inside the panel, not an inline form in the list (Q23). Children can pick screen entities from a searchable list instead of typing ids (Q24). Add chore can copy the new chore to several children at once, one independent copy per child (Q25). Settings carry a short help line under each option (Q26).
   - **Parent notifications** on ticked HA app devices for a new Done and for screen time at zero. Done notifications carry **Approve**, **Approve +2**, **Reject**.
   - **Parent settings on the parent page**: which HA users are parents, which HA app devices get alerts, the points-to-minutes rate, and the approve-bonus amount.
   - Services can also be called from Developer Tools or automations.

Flow:

```
Child taps Done (or "I have done this" for a template chore)
  -> server checks: own chore, scheduled today or template
     - scheduled chore: no Done waiting or approved for it today
     - template chore: no Done waiting for it
  -> snapshot name, points, early bonus; mark pending
  -> parents notified: Approve / Approve +2 / Reject
  -> parent taps Approve
  -> ledger: +points (+ early bonus if pressed before due + parent bonus)
  -> child page shows Approved and the new balance
  -> template chore stays on the page and shows Done N today; child can tap it again

Parent taps Reject
  -> chore goes back to the child's list; child may press Done again the same day
  -> optional parent reason shown to the child

Child taps Buy 20 min
  -> points -N; minutes pool +20

Linked screen turns on (HA entity)
  -> minutes count against the pool, once even if two screens are on
  -> pool reaches zero: parents notified; child page says time is up
  -> time after zero is recorded as over minutes
```

### 4.1 Where it runs and how it is installed

It is a **Home Assistant custom integration**. It runs inside Home Assistant, not as a separate service on this PC. It is installed and updated from GitHub through Home Assistant's Marketplace / HACS custom-repository flow, not by copying files by hand.

Repo shape for that:

- `custom_components/family_chores/` holds the integration (`manifest.json` with the version, translations, the panel, the code).
- `hacs.json` at the repo root.
- A GitHub release for each version, with the manifest version bumped.
- README.md and an MIT LICENSE before the repo is published.

| Piece | Where it lives |
|---|---|
| Core code | In the GitHub repo under `custom_components/family_chores/`; Marketplace installs it into HA's `custom_components` |
| Data | HA storage, `.storage/family_chores` (backed up with HA) |
| Entities | Normal HA sensors and services, made by the integration |
| Child page | One HA custom panel for children, served by HA's own frontend |
| Parent page | Separate HA dashboard, parent users only, served by HA's own frontend |
| Parent alerts | HA `mobile_app` notifications |

Install, once:

1. The repo is on GitHub (`mretallack/family-chores`), pushed to `main`.
2. In Home Assistant, open **Marketplace / HACS → Add custom repository**, paste the repo URL, choose category **Integration**.
3. Install **Family Chores**.
4. Restart Home Assistant.
5. **Settings → Devices & services → Add integration → Family Chores.** Pick the parent HA users. Any HA user (admin or not) can be picked; admins are ticked by default.

Then add children, chores, screens and notification devices on the parent page.

Update: bump the manifest version, publish a GitHub release, update in Marketplace / HACS, restart HA.

This PC is used to write and store the code (git). It is not needed at runtime. If the PC is off, chores still work. No MQTT broker, no MQTT discovery, no separate web server, no second login, no SSH path into HA needed.

### 4.2 Standalone PC app + MQTT — considered, not chosen

The house pattern (GPStracker, OvenThermometer) would be a Python service on this PC with `config.yaml` and paho-mqtt + HA discovery. It fits a sensor device, but fits this app badly:

- Points and minutes publish fine as sensors. **Approval does not fit**: every pending Done has its own id, and MQTT discovery makes static entities.
- Parent notifications need the HA REST API plus a token, not the built-in `mobile_app` notify.
- The child page would be a second web server on the PC. HA's login would not reach an iframe, so it would need its own secret link per child.
- The PC would have to stay on, and data would live outside HA's backup.

Here HA is the core, so one custom integration is simpler and uses HA users, notifications and storage directly.

## 5. Data model

| Store | Fields |
|---|---|
| `children` | id, name, ha_user_id, colour, icon, screen_entities (list of HA entity ids), active, created_at, zero_alert_armed |
| `chores` | id, child_id, title, icon, note, points, early_bonus, repeat (one_off / daily / weekdays / template), weekdays, due_date, due_time, hide_after_due, active, archived, created_at |
| `submissions` | id, chore_id, child_id, status (pending/approved/rejected), created_at (pressed time), decided_at, decided_by, early_earned, bonus_points, reject_reason, snapshot (title, points, early_bonus, due_at, day, icon, note) |
| `ledger` | id, child_id, delta_points, reason (chore / early_bonus / parent_bonus / screen_time / adjustment), ref_id, at, note |
| `screen_credits` | id, child_id, minutes, points_spent, at, note |
| `screen_usage` | id, child_id, entity_id, started_at, ended_at, minutes, over_minutes, day |
| `screen_sessions` | per active child: started_at, last_at, entity_id (open on-period across restarts and ticks) |
| `settings` | parents (HA user ids), notify_devices (notify service names), minutes_per_point, approve_bonus |

- Points balance = sum of ledger deltas. Never below zero.
- Minutes pool = sum of credits − minutes used. Never below zero; minutes over are kept as **over** usage.
- A screen usage that spans midnight is split across the two days.

## 6. Rules

- **Earning:** an approved chore credits its points once. Pending or rejected gives nothing.
- **Approving:** only a parent HA user can approve, reject, adjust points or minutes, or edit chores. A child user is refused.
- **Rejecting:** no points. The chore returns to the child's list with an optional short reason.
- **Day:** a day is the calendar day in HA's local timezone, reset at midnight. A Done belongs to the day it was pressed; approval later still counts it to that day. Daily chores come back at midnight. Template chores never go away. Early bonus, "used today", reports and missed all use this day.
- **History:** the child sees their own approved chores, point changes and screen time; parents see all children.

### 6.1 Several children, kept apart

Each child gets their own **Home Assistant user**. The integration stores which HA user belongs to which child (`children.ha_user_id`).

The child's identity comes from the HA login on that device. It never comes from a name picker or a number in the page. The same single child page serves every child; only the data shown changes.

- The child page lists only chores where `chore.child_id` is the logged-in child.
- The server checks on every call: Done, buy, etc. A request naming another child's chore or submission is refused, even if the page is edited by hand.
- No child can see another child's balance, history, screen time or chores.
- Parents use parent HA users (admin or non-admin). They see all children and can act for all. Each child user is separate from the parent list: a user cannot be both a parent and a linked child.

| Action | Child (own) | Other child | Parent |
|---|---|---|---|
| See chores and points | Yes | No | All children |
| Press Done | Own chores only | Refused | No |
| Approve or reject | No | No | Yes |
| Buy or use screen time | Own points only | No | Adjust |
| Edit chores, settings | No | No | Yes |

A shared device would need a login switch between children. Do not do that: give each child their own HA user and device. Every child needs their own `ha_user_id`; a child HA user with no link sees nothing.

### 6.2 What a chore has

Every chore belongs to one child. A chore created for several children at once is stored as one copy per child, each with its own id, history and Done; the copies are not linked (Q25). Each chore has:

| Field | Needed | What it does |
|---|---|---|
| Name | Yes | What the child sees, e.g. "Tidy room". |
| Points | Yes | Reward for one approval. |
| Repeat | Yes | One-off, every day, chosen weekdays, or template (any time). |
| Icon or picture | No | A picture the child knows. |
| Short note | No | One line of how-to, e.g. "toys in the box". |
| Due date and time | No | Deadline. After it the chore shows "late". |
| Early bonus | No | Extra points if done before the due time. Needs a due time. |
| Hide when late | No | If set, the chore leaves the page at the deadline. |
| Active | Yes | Off hides the chore; old history stays. |

Repeat choices:

- **One-off** — shows until done and approved. Optional due date.
- **Every day** — shows each day, once a day. Comes back at midnight.
- **Chosen weekdays** — shows only on those days (e.g. Mon and Thu). Pick one day for weekly.
- **Template (ad hoc)** — always shown. No schedule, no due date, no end date. For things like "Take the dog out". Can be done many times in one day. Each Done is a normal Done and each approval pays points. A template chore is never late and never missed. Due time, early bonus and hide when late do not apply to a template chore.

Rules:

- A chore does not cost points; it **gives** points.
- For daily, weekday and one-off chores, a child can have one Done per chore per day: while it waits or after it is approved, they cannot press Done again for it that day. After a reject they can retry the same day, with no limit.
- For a template chore, a child can have one Done waiting at a time. They cannot press Done again until that Done is approved or rejected; after an answer they can press it again the same day, with no limit.
- A rejected chore goes back to the child's list. The child can try again the same day, with no limit. Each new Done notifies parents again.
- **Snapshot on Done:** a waiting Done keeps the name, points and early bonus it had when pressed. Later edits apply to future Dones.
- Turning a chore off stops new Dones; waiting ones stay and can still be answered.
- Chores are archived, never hard-deleted. Old history stays.
- A due time never approves or rejects by itself. It only marks the chore late. "Hide when late" takes it off the page.
- A one-off chore whose due date passes unapproved is **missed** in reports, but stays on the child page marked late unless "Hide when late" is set. It can still be done late.
- A template chore is never missed. Every approved template Done counts in reports and pays its points. On the child page its button reads **"I have done this"**. The card stays: while waiting it says **Waiting**; after approval it shows **Done N today** and the button is there again.
- Saving a chore as a template clears `due_date`, `due_time`, `early_bonus` and `hide_after_due`. Changing a template back to another repeat starts with those fields empty. A waiting Done keeps its snapshot.
- A Done stays waiting until a parent answers. No expiry, no reminder in v1.
- Parent can edit points, repeat, due time or active flag at any time; past approvals keep what they were paid.

Not in the first version: photo proof, truly shared chores where two children share one chore and one history (creating independent copies for several children is in Q25), streak bonuses, supervisor tasks.

### 6.3 Bonus points

Bonus points are extra points on top of a chore's usual points. They join the same balance and buy screen time the same way. Each bonus gets its own ledger line, so the child can see where it came from.

**1. Early bonus (set on the chore).** Optional, and needs a due time. The child gets extra points if they press **Done** before the due time (e.g. +2). The press time counts, not the approval time. The child's page shows it beside the chore, e.g. "3 +2 if done by 18:00". A rejected chore pays nothing.

**2. Parent bonus (given at approval).** Optional. On approval a parent can add extra points. The notification has **Approve** and **Approve +2** (the amount is a setting, default 2). A parent can give any amount from the parent page or the `family_chores.approve` service. History shows it clearly: "Tidy room 3 + 2 bonus".

**3. Streak bonus (later).** Extra points after N scheduled days in a row. Only scheduled days count. A missed day resets the streak.

Rules:

- A bonus is paid only when a parent approves. Pressing Done never pays by itself.
- Points for one approval = base points + early bonus (if earned) + parent bonus.
- Ledger lines are separate: `chore`, `early_bonus`, `parent_bonus`.
- A parent can change points by hand at any time, plus or minus. Balance never goes below zero: a minus adjustment only takes what exists.
- Editing a chore's points later does not change old approvals.

### 6.4 Parent view

A **separate HA dashboard**, its own item called "Family Chores (Parents)". It is registered by the integration for parent HA users (admin or non-admin). HA has no per-user sidebar setting for custom panels, so the sidebar item is visible to every logged-in user; the page asks the server if the user is a parent. A non-parent sees a short "Parents only" note and no data. The server still checks every parent action is from a parent HA user (section 7). Parents open it in the HA app or a browser, the same as any HA dashboard.

Both the parent page and the child page have a top bar with the page title, a **Home** button (goes to `/`) and a **Back** button. Back uses `history.back()` when there is history; otherwise it goes to `/` like Home.

| Section | What a parent sees and does |
|---|---|
| Waiting | Every pending Done, all children: who, chore, points, early bonus, when pressed. Buttons Approve, Approve +2, Reject (with optional reason). |
| Children | Each child: points balance, minutes left, minutes used today, over minutes, chores waiting. Add a child, edit screens with a searchable entity picker (Q24), rename, change colour, archive. |
| Today | Per child, each chore: to do, waiting, approved, late or missed. Template chores show waiting, or "N approved today". |
| Chores | The list of chores first (all chores, as now, each with its child chip), with **Add chore** at the bottom. Edit, turn off or archive one from the list. Add and edit open a full-page view inside the panel; top bar **Back** and **Cancel** return to the list without saving (Q23). Full field list from 6.2. |
| History | Recent points, screen-time and screen-usage changes per child. |
| Adjust | Give or take points by hand with a reason. Give or remove screen minutes. |
| Reports | See 6.5. |
| Settings | Parents list, notify devices, rate, approve bonus. See 6.7. |

**Chores page layout and editor (Q23).** The Chores tab shows the chore list at the top (the existing "All chores" card, each row with its child chip and the off/archived labels) and the **Add chore** button at the bottom of the card. Tapping **Add chore** or **Edit** opens a full-page view in the same panel: only the chore form is shown, scrolled to the top, and the tab bar is hidden so the form is not mixed into the list. Opening the editor adds one browser history entry, so the phone back gesture also returns to the list. In the editor the top bar **Back**, the **Cancel** button and the phone back gesture all return to the list without saving; Save returns to the list after saving. Editing shows the child's name (not changeable) so a parent knows which copy they are editing. If no child is active, Add chore is disabled with a short note.

Adding a chore, in the parent view:

1. Tap **Add chore** at the bottom of the Chores list.
2. Tick one or more active children (default: the only child, or the first one), type the name, pick points.
3. Pick repeat: one-off, every day, chosen weekdays, or template (ad hoc, any time).
4. Optional: picture, note, due time, early bonus, hide when late. These are hidden for a template chore; saving as template clears them.
5. Save. One independent copy is created per ticked child in one server call (`child_ids`), each with its own id, submissions and history (Q25). Each copy shows on its child's page straight away. A child may already have a chore with the same name; that is allowed.
6. Editing a copy later changes only that child's copy. To give the chore to another child, use **Add chore** again and tick that child.

**Screens picker (Q24).** On the Children tab, each child's **Screens** field is a picker, not a comma-separated text box. It lists HA entities that can be on or off (`binary_sensor`, `switch`, `input_boolean`) with their friendly names and entity ids, a search box, and a tick box per entity. Ticked entities are saved as `screen_entities`. Typing in the search box only hides rows; ticks already made are kept. Each child has their own search text and ticks. Already saved entity ids stay listed even if the entity is missing from HA right now (marked missing), so a removal is visible and can be unticked.

Who counts as a parent:

- The integration stores a list of parent HA users. Any HA user can be a parent, admin or non-admin. Set it at install: pick users, with all administrators ticked by default; at least one parent is required. The list is editable on the parent page (Settings); removing the last parent is refused.
- System users (`system_generated`) never show in the parent or child pickers.
- A user in the parent list cannot be linked as a child, and a linked child cannot be added as a parent.
- Parent checks happen on the server for every parent action and for parent page data. A non-parent user gets "no". A child user gets "no".
- No extra PIN. The HA login protects the parent view. A PIN can be added later if wanted.

Monitoring from normal HA dashboards (optional): each child has sensors for points, pending count and screen time, plus events when a Done is pressed, approved or rejected. Parents can add these to their own dashboards or automations.

### 6.5 Reporting

A **Reports** tab on the parent page. Pick a child and a range: this week, last week, this month, or two dates.

| Report | What it shows |
|---|---|
| Summary | Points earned, points spent, balance; chores approved; chores missed; minutes bought and used; over minutes |
| Day by day | One row or small bar per day: chores approved, points, screen minutes |
| By chore | Each chore: times approved, times missed, points paid |
| History | Every ledger line and screen session in the range |

Rules:

- Built from stored submissions, ledger and screen usage. No extra data is saved for reports.
- **Missed**: a scheduled day ends with no approved submission for that chore. A one-off is missed when its due date passes unapproved. A one-off with no due date is never missed. A rejected chore with no later approval counts as missed for that day. A template chore is never missed. Its approvals and points count in the summary and by-chore report.
- Parents can also add these numbers to their own HA dashboards through normal HA history, since points and minutes are sensors.
- Later: a weekly summary notification to parents (e.g. Sunday evening) and a simple chart.

### 6.6 Adding children

Children are Home Assistant users first. The integration links each child to one HA user. It never creates HA users.

To add a child:

1. Make sure the child has an HA user, set to non-admin. (The kids already have these.) If not: **Settings → People → Users → Add user**.
2. On the Family Chores parent page, open **Children → Add child**.
3. Pick the HA user from the list. Only non-admin users who are not parents and have no child linked yet are shown. System users never show.
4. Type the child's name (default the user's name). Pick a colour and icon.
5. Save.
6. Add chores for the child on the **Chores** tab.
7. On the child's device, open the HA app → Family Chores. Their page loads their own chores.

Rules:

- One HA user links to one child. One-to-one.
- A child must be a non-admin HA user. Admin users cannot be linked as children. A parent user cannot be linked as a child. A linked child cannot be added as a parent.
- The same form is also in **Settings → Devices & services → Family Chores → Configure**, in case a parent is not using the parent page.
- A user not linked as a child sees "no chores linked" on the child page. A user not in the parent list sees "Parents only" on the parent page. A parent needs no child link.
- **Archive child**: hides them and stops their list. Old history stays. Their HA user is not touched. A parent can link them again later.
- A newly linked child with no chores sees "No chores yet".

### 6.7 Screen time tracking and alerts

**What counts.** On the parent page, each child has a **Screens** list: HA entities that count as screen time, picked from a searchable entity list (Q24). For an Android phone, pick the HA app `binary_sensor.<device>_interactive` (screen on). A TV or console entity can be added too.

**Counting.** While any linked screen is on, the integration counts minutes. Two linked screens on at once still count once. All phone screen-on time counts, including pressing Done, checking points and lock-screen glances. Each on period is stored. HA's own clock is used, so a closed page or an HA restart does not lose time. The child page shows minutes left and minutes used today.

**Buying.** Points buy minutes at the rate set on the parent page. The default is **1 point = 5 minutes**. Minutes go into the child's minute pool. The rate is one parent-page setting; minutes never expire. There is no daily cap on buying: the points balance is the limit. If the rate does not divide evenly, the price **rounds up** to the next whole point (e.g. 10 min at 3 min per point = 3.33 points, charged 4).

**At zero.** Parents get a notification ("Alex has used all screen time"). The child page says "Time is up". Time after zero is recorded as **over** minutes. Nothing locks or turns off a device. One alert when the pool runs out; if it is already zero when a screen starts, one alert too. No repeats while it stays zero. Adding minutes arms it again. A parent can give more points or minutes.

**Parent settings, on the parent page:**

| Setting | What it does |
|---|---|
| Parents | Which HA users are parents: add or remove. Help text: "Users who can approve chores and open this page." |
| Notify devices | Which HA app devices get alerts (every `mobile_app` notify device HA knows). Tick or untick. Help text under the option (Q26): "When a child presses Done, or a child runs out of screen time, Home Assistant sends a notification to each ticked phone or tablet through the Home Assistant app. Tick every device a parent uses. Each alert goes once to each ticked device." |
| Rate | Minutes per point. Default 5 (1 point = 5 minutes), so Buy 10 min costs 2 points, 20 min costs 4, 30 min costs 6. Help text: "How many screen minutes one point buys." |
| Approve bonus | The amount on the "Approve +2" button. Help text: "Extra points on the quick-approve button." |

Each setting has a short help line under it, in small muted text, so a parent can tell what it does without guessing (Q26).

All parents get the alerts on all ticked devices. Each alert goes out once per event. A waiting Done that is already decided shows "already approved" or "already rejected" if another parent taps an old notification.

## 7. Security and trust

- Each child has an HA user account (non-admin). The integration checks on the server that a child can only see and act for their own child.
- Parent actions and parent page data require a user in the parent list. A linked child or any other non-parent user gets "no". Parents can be admin or non-admin HA users. Service calls from automations have no HA user; those are allowed, so an automation can approve or adjust, while a child user is still refused.
- The parent dashboard is not hidden by HA admin rights. HA has no per-user sidebar setting for custom panels, so any logged-in user sees the sidebar item. Opening it as a non-parent shows only a "Parents only" note; the server refuses every data call. The server check decides every parent action.
- Nothing runs outside Home Assistant. No external service, no cloud storage.
- The boundary is parental approval, not perfect proof: a child could press Done without doing the chore. That is why parents approve.
- Chores security does not rely on hiding HA menus. A child may see other HA pages (lights, automations), but cannot approve, reject, adjust points, edit chores or see another child's data.

## 8. Open questions

1. ~~How do we put files into HA's config folder?~~ Decided: from GitHub via Marketplace / HACS custom repository. Repo is now `mretallack/family-chores` on GitHub, with `main` pushed.
2. ~~What default rate should we ship?~~ Decided: **1 point = 5 minutes**. Still editable on the parent page.
3. ~~Should parents get a separate HA dashboard?~~ Decided: yes, a **separate HA dashboard** for parent users, checked by the parent list (see 6.4). Later changed by Q21: parents need not be HA admins.
4. Later wants, not decided: pocket money, streak bonus, weekly report alert, chores from HA sensors, auto-stop at zero.

## 9. Build plan

1. Custom integration skeleton + config flow for parent users + storage + sensors.
2. Parent dashboard (separate, parent-list guarded): add a child (link HA user), add and edit chores, waiting list with Approve / Approve +2 / Reject, adjust points/minutes, settings.
3. Child panel: own chores, Done button, points, history, Buy screen time.
4. Parent notifications: Done alerts with buttons; screen-time-zero alert.
5. Screen time tracking from linked entities: count on periods, pool, over minutes, zero alert.
6. Test in the HA companion app on a child's phone and a parent's phone; install steps.
7. Later: Reports tab, streak bonus, weekly report alert, chores from HA sensors.

## 10. Decisions log (from the design review, 2026-12-28)

- **Q1 — Screen time is tracked from the device in HA.** Not a Start/Stop timer on the child page. Parent links the screen entity/entities to the child; HA counts the minutes. Child page shows minutes left and used, no timer buttons.
- **Q2 — At zero, notify parents only.** No auto-stop. Extra minutes are recorded as over. Parents and notification devices are set on the parent page: parent HA users, and the HA app devices to notify. All devices use the HA app.
- **Q3 — Any linked entity counts once.** Screen minutes count while any entity in the child's Screens list is on. Two screens on at once still count once.
- **Q4 — Rate is a parent-page setting; minutes never expire.** No daily cap on buying; points are the limit.
- **Q5 — A day is the calendar day in HA's local timezone, reset at midnight.** Done belongs to press day; later approval counts there. Daily chores reset at midnight. Early bonus, used today, reports and missed use this day.
- **Q6 — A Done stays waiting until a parent answers.** No expiry, no reminder in v1. For a scheduled chore, while a Done waits or is approved, the child cannot press Done for that chore again that day. Later approval counts to the Done's day. Template chores: one waiting Done blocks a new Done across days too. See Q20.
- **Q7 — After a reject, retry the same day with no limit.** Reject sends the chore back to the child; each new Done notifies parents. Optional reject reason shown.
- **Q8 — Snapshot the chore on Done.** Waiting Done keeps name, points, early bonus. Edits apply to future Dones. Turning off stops new Dones only. Never hard-delete; archive.
- **Q9 — No kiosk or hidden HA menus.** Other HA pages are fine. Chores guarded on the server. Screen pinning is optional.
- **Q10 — Count all phone screen-on time.** Pressing Done, checking points and lock-screen glances count too.
- **Q11 — Deploy from GitHub via Marketplace / HACS custom repository.** Not from this PC. Repo needs `custom_components/family_chores/`, `hacs.json`, versioned releases, README and MIT licence when published.
- **Q12 — Default rate: 1 point = 5 minutes.** Set on the parent page; editable at any time. Buy 10 / 20 / 30 min = 2 / 4 / 6 points at the default.
- **Q13 — Parent side is a separate HA dashboard.** Its own dashboard, admin-only in HA, so only admin users see and open it. One child panel for the children. Server-side parent checks still apply. (Changed by Q21: open to any parent user, checked by the parent list.)
- **Q14 — Buy prices round up.** When minutes per point does not divide the 10/20/30 packs evenly, round the point price up to the next whole point.
- **Q15 — Automation calls to parent services are allowed.** A service call with no HA user (automation, script, Developer Tools) is allowed. A call from a child HA user is refused.
- **Q16 — Rate setting is named `minutes_per_point`.** Stores 5 at the default (1 point = 5 minutes). Replaces the misleading `points_per_minute`.
- **Q17 — Missed one-off stays on the child page marked late.** Missed counts in reports; "Hide when late" can still hide it. It can be done late.
- **Q18 — Live page updates are pushed.** Child panel and parent dashboard subscribe over HA WebSocket and re-render on change. Refresh on focus is a fallback; no polling timer.
- **Q19 — Template (ad hoc) chores.** A fourth repeat type `template`: always shown, no schedule, no due date, no end date. For things like "Take the dog out". Can be done many times a day; each approval pays points. Never late, never missed. Due time, early bonus and hide when late do not apply; saving as template clears them. Child page button reads "I have done this". The card stays: waiting shows Waiting; after approval it shows "Done N today". Parent Today shows waiting or "N approved today".
- **Q20 — One waiting Done at a time for a template chore.** The child cannot press it again until the waiting Done is approved or rejected. After an answer they can press again the same day, with no limit.
- **Q21 — Non-admin HA users can be parents.** The parent list can hold any HA user who is not a linked child. Admins are ticked by default at install; at least one parent is required and removing the last parent is refused. System users never show in pickers. A user cannot be both a parent and a linked child; children stay non-admin. The parent page is no longer HA admin-only; the server checks the parent list and a non-parent sees "Parents only". The sidebar item is visible to all users (HA has no per-user sidebar hide for custom panels).
- **Q22 — Page header with Home and Back.** Both the child and parent pages have a top bar with title, a Home button going to `/`, and a Back button. Back calls `history.back()` when there is history; otherwise it goes to `/` like Home. Swipe-back still works.
- **Q23 — Chore list first, separate add/edit view.** On the parent Chores tab the chore list is at the top and **Add chore** is at the bottom. Add and edit open a full-page view inside the same panel, showing only the form, scrolled to the top, with the tab bar hidden. In the editor, top bar **Back**, **Cancel** and the phone back gesture return to the list without saving; Save returns to the list after saving. The editor adds one browser history entry so the phone back gesture works like Back. No inline form in the list; no second HA sidebar panel. Editing shows the child's name as read-only; Add chore ticks one or more active children.
- **Q24 — Screens entity picker.** On the parent Children tab, the Screens field is a searchable list of HA entities (`binary_sensor`, `switch`, `input_boolean`) with friendly names, entity ids and tick boxes, instead of a comma-separated entity-id text box. Searching only hides rows and keeps ticks; each child has their own search text. Saved ids stay listed (marked missing) even if the entity is missing right now. Stored as `screen_entities` as before.
- **Q25 — Create a chore for several children at once.** The Add chore form lets a parent tick one or more children. On save, one independent chore copy is made per child: own id, own submissions, own history, own edits. The copies are not linked, so editing or archiving one child's copy does not touch the others. The parent panel sends one `family_chores/add_chore` WebSocket call with `child_ids` (a list of one or more children); the server validates once and creates all the copies in one storage save, so there is no half-made set. The command still accepts `child_id` for existing callers, and the `family_chores.add_chore` service still takes one child. Editing a chore still edits a single child's copy.
- **Q26 — Short help text for settings.** Each setting on the parent Settings tab has a short muted help line under it. **Notify devices** gets the fuller text explaining that alerts for a new Done and for screen time running out are sent through the Home Assistant app to each ticked phone or tablet, and that each alert goes once per ticked device.
