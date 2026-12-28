# Family Chores — Design

Status: draft v0.1 — 2026-12-28
Repo: `/home/mark/git/family-chores` (local git only, branch `main`, no remote yet)

## 1. Goal

A simple family chore system built around Home Assistant.

A child taps **Done** on a chore. A parent **approves** it. The child collects **points**. Points buy **screen time**, and the screen time used is recorded.

Home Assistant is the core. It stores the data and handles parent approval. The child only ever sees the child side.

## 2. Requirements

### Must

| # | Requirement |
|---|---|
| R1 | Simple. The child page "just works": one screen, big buttons, nothing to learn. |
| R2 | Child side is Android only. |
| R3 | Child presses **Done** on a chore. A parent approves or rejects. Only approval gives points. |
| R4 | The child collects a running points balance. |
| R5 | Points can be spent on screen time. Screen time used is recorded. |
| R6 | Home Assistant is the source of truth and where parents approve. |
| R7 | The child side shows only the child side. No parent controls, no other dashboards. |
| R8 | Local first. Works on home Wi-Fi. No cloud account, no subscription. |
| R9 | Small and easy to keep working. |

### Should (later is fine)

- More than one child, each with their own chores, points and history.
- A short history the child and parents can see.
- A chore can only be reported once per day (or per schedule).
- Bonus points or manual point adjustments by a parent.
- Chores appear from HA sensors (e.g. dishwasher done) — later.

### Not now

- Automatically stopping or locking screens when time runs out.
- Recipes, family calendar, lessons, shopping list, and the rest of the add-on's features.

## 3. Child-side options

Fact: the children's Android devices already have the Home Assistant companion app installed.

| Option | How the child opens it | Lock-down | Verdict |
|---|---|---|---|
| **A. HA companion app + child-only panel** | Child user is logged in to the HA app. Its default page is the Family Chores panel. | Chores guarded on the server. Screen pin the HA app if wanted. | **Preferred.** Nothing new to install. Child user is non-admin. Other HA pages may stay. |
| **B. PWA installed from Chrome** | "Add to Home screen" creates an app icon. | Screen pin the PWA. | Good fallback. Needs HTTPS for a real PWA install. |
| **C. Native Android app (sideload)** | Built APK installed with ADB. | True kiosk / lock task mode. | Most control, most work to build and update. |
| **D. Kiosk browser app** | External app opens the child URL. | Strong kiosk lock. | Extra third-party app. |
| **E. Kids launcher / Family Link** | Restricts which apps can open. | App-level limits. | Not a single-page lock. |

### Recommendation: Option A first, B as fallback

There is **one child page** for all children: one panel, one web page, one set of code. It is not copied per child. Each child sees the same page, filled with their own data: their chores, their points, their screen time.

The page asks Home Assistant who is logged in. It looks up that HA user's child, then loads only that child's data. There is no child picker and no name to choose. The page is the same for every child; the content is not.

It runs inside the HA companion app, logged in as a **child user** who is not an administrator.

- The HA app already holds the child's HA session, so no separate login, token or install.
- The child user is a normal HA user with no admin rights. Parent-only services refuse that user.
- The child's HA user opens the Family Chores panel as their default page. HA's other menus and pages stay: they are for lights and automations. Chores are protected on the server (section 7), not by hiding menus. Screen pinning the HA app is optional.
- Parent approval lives with the parents: their own HA users and phones.

Option B keeps the same child page code. The same page can also become a PWA later, or be wrapped in a tiny Android WebView app (Option C) without a rewrite.

Other HA pages stay open to the child. That is fine: they hold lights, automations and the like. Chores and parent-only actions are guarded on the server.

## 4. Architecture

Three parts:

1. **HA custom integration `family_chores`** — the core.
   - Config flow: pick the parent HA users. Children and chores are added afterwards from the parent page.
   - Storage: HA `Store` in `.storage/family_chores` (JSON, local to HA, backed up with HA).
   - Entities: sensors for each child (points balance, pending count, screen-time minutes bought, screen-time minutes used today).
   - Services (parent only): `approve`, `reject`, `adjust_points`, `reset_screen_time`.
   - Child API: HA WebSocket commands or REST endpoints, authenticated as the HA user. The integration checks that the child user may only act for its own child.
   - Child panel: `panel_custom` panel registered by the integration, showing `child.html` (static assets shipped with the integration). This is the whole child UI.
   - Events fired for automations: `family_chores_submitted`, `family_chores_approved`, `family_chores_rejected`, `family_chores_screen_time_started/stopped`.

2. **Child page** (runs in the HA companion app, child user).
   - One page. Shows: points balance, the chores to do (big Done buttons), what is waiting for a parent, approved history, and a screen-time section.
   - Screen-time section: minutes left, minutes used today, and a **Buy 10 / 20 / 30 min** set of buttons (prices shown in points). No timer buttons: HA counts screen time from the linked device.
   - Updates live (assumes 5–10 s polling or HA subscription; polling is simplest and fine).

3. **Parent side** (inside HA, parent user).
   - **Parent page**: the same custom panel, but for a parent user it shows the parent view (see 6.4). Same login, role decides the view.
   - Actionable notification to the parent's phone when a child presses Done: "Alex — Table set (+3 pt)". Buttons: Approve / Approve +2 / Reject.
   - Fallback: services `family_chores.approve`, `reject`, `add_chore`, `adjust_points` callable from Developer Tools or automations.
   - Sensors per child for HA dashboards: points balance, pending count, screen-time minutes left, minutes used today. Parent dashboards can show these too.

Flow:

```
Child taps Done (child page)
  -> POST done {chore_id}          (child user, own child only)
  -> submission status = pending
  -> HA notification to parent(s) with Approve / Reject
  -> parent taps Approve
  -> service family_chores.approve(submission_id)
  -> ledger entry +points; balance updated
  -> child page sees "Approved" and new balance

Child taps "Buy 20 min" (costs N points)
  -> points balance -N; screen_time available +20 min

Child uses a linked screen (for example, the phone screen is on)
  -> HA sees the linked entity is on
  -> minutes count against the child's screen-time balance
  -> at zero: parents are notified; extra minutes are recorded as over
```

### 4.1 Where it runs and how it is installed

It is a **Home Assistant custom integration**. It runs inside Home Assistant, not as a separate service on this PC.

| Piece | Where it lives |
|---|---|
| Core code | `config/custom_components/family_chores/` in the HA config folder |
| Data | HA storage, `.storage/family_chores` (backed up with HA) |
| Entities | Normal HA sensors and services, made by the integration |
| Child page | A custom HA panel, served by HA's own frontend |
| Parent alerts | HA `mobile_app` notifications |

Install, once:

1. Copy the `family_chores` folder into HA's `config/custom_components/`.
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration → Family Chores.**
4. Add each child, link their HA user, add chores, pick parent users.

Update: copy the new folder, restart HA (or reload the integration when HA allows).

This PC is used to write and store the code (git). It is not needed at runtime. If the PC is off, chores still work. No MQTT broker, no MQTT discovery, no separate web server, no second login.

### 4.2 Standalone PC app + MQTT — considered, not chosen

The house pattern (GPStracker, OvenThermometer) would be a Python service on this PC with `config.yaml` and paho-mqtt + HA discovery. It fits a sensor device, but fits this app badly:

- Points and minutes publish fine as sensors. **Approval does not fit**: every pending submission has its own id, and MQTT discovery makes static entities. Approving from HA would need scripts, dynamic topics, or a REST call back to the PC.
- Parent notifications need the HA REST API plus a token, not the built-in `mobile_app` notify.
- The child page would be a second web server on the PC. To show it in the HA app it would sit in a dashboard iframe. HA's login does not reach an iframe, so the child page would need its own secret link per child. A PWA also needs HTTPS.
- The PC would have to stay on, and data would live outside HA's backup.

So MQTT is only right if this were a hardware/sensor project. Here HA is the core, so one custom integration is simpler and uses HA users, notifications and storage directly.

## 5. Data model

| Store | Fields |
|---|---|
| `children` | id, name, ha_user_id, colour/icon, screen_entities (list of HA entity ids), active |
| `chores` | id, child_id, title, icon, note, points, early_bonus, repeat (one_off / daily / weekdays), weekdays, due_at, hide_after_due, active, created_at |
| `submissions` | id, chore_id, child_id, status (pending/approved/rejected), created_at, decided_at, decided_by, early_earned, bonus_points |
| `ledger` | id, child_id, delta_points, reason (chore / early_bonus / parent_bonus / screen_time / adjustment), ref_id, at |
| `screen_credits` | id, child_id, minutes, points_spent, at (from buying screen time) |
| `screen_usage` | id, child_id, entity_id, started_at, ended_at, minutes, day |
| `settings` | parents (HA user ids), notify_devices (notify service names), points_per_minute, approve_bonus |

Points balance = sum of ledger deltas. Never allowed below zero.

## 6. Rules (proposal)

- **Earning:** an approved chore credits its points once. Pending or rejected gives nothing.
- **Approving:** only a parent HA user (configured list of admin/parent user IDs) can approve, reject or adjust points. The child user cannot.
- **Rejecting:** no points. The child sees it was not approved; can try again if allowed.
- **Spending:** the child buys screen time at a fixed rate configured in HA (e.g. 1 point = 5 min), in simple chunks (10/20/30 min) or a single "Buy" with a chosen amount.
- **Screen time recording:** HA tracks the screen device(s) linked to the child. Minutes count while a linked screen is on. The page shows minutes left and minutes used today. See 6.7.
- **What happens at zero:** parents get a notification. The child page says time is up. Extra time is recorded as over minutes. Nothing locks or stops the device.
- **Parent alerts:** chosen on the parent page: which HA users are parents, and which HA app devices get the notifications.
- **History:** child sees own approved chores and point changes; parent sees all.

Open on screen-time tracking: the timer in the child page is the simplest and needs no extra hardware. Alternative later: let HA sense the child's device/TV state and count screen time automatically.

### 6.1 Several children, kept apart

Each child gets their own **Home Assistant user**. The integration stores which HA user belongs to which child (`children.ha_user_id`).

The child's identity comes from the HA login on that device. It never comes from a name picker or a number in the page. The same single child page serves every child; only the data shown changes.

- The child page lists only chores where `chore.child_id` is the logged-in child.
- The server checks the same on every call: Done, reject, buy screen time, start/stop timer. A request that names another child's chore or submission is refused, even if a child edits the page by hand.
- No child can see another child's balance, history or chores.
- Parents use parent HA users. They see all children and can approve for all.

| Action | Child (own) | Other child | Parent |
|---|---|---|---|
| See chores and points | Yes | No | All children |
| Press Done | Own chores only | Refused | No |
| Approve or reject | No | No | Yes |
| Buy or use screen time | Own points only | No | Adjust |

A shared device would need a login switch between children. Do not do that: give each child their own HA user and device. Every child needs their own `ha_user_id`; a child HA user with no link sees nothing.

### 6.2 What a chore has

Every chore belongs to one child. Each chore has:

| Field | Needed | What it does |
|---|---|---|
| Name | Yes | What the child sees, e.g. "Tidy room". |
| Points | Yes | Time credit for one approval. |
| Repeat | Yes | One-off, every day, or chosen weekdays. |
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

**Cost:** a chore does not cost points. It **gives** points. Points are only spent on screen time. A late or missed chore loses no points; a parent can reject it.

Rules:

- A child can press Done once per chore per day while it is waiting approval.
- A rejected chore goes back to the child's list and can be tried again.
- A due time never approves or rejects by itself. It only marks the chore late. "Hide when late" takes it off the page.
- Each approved chore adds one ledger entry with its points.
- Parent can edit the points, repeat, due time or active flag at any time; past approvals keep the points they got.
- Extra fields today: created date, last done date, number of times done.

Not in the first version: photo proof, shared chores for two children, streak bonuses, and supervisor tasks.

### 6.3 Bonus points

Bonus points are extra points on top of a chore's usual points. They join the same balance and buy screen time the same way. Each bonus gets its own ledger line, so the child can see where it came from.

**1. Early bonus (set on the chore).** Optional, and needs a due time. The child gets extra points if they press **Done** before the due time (e.g. +2). The time that counts is when the child pressed Done, not when the parent approved, so a slow approval never loses it. The child's page shows it beside the chore, e.g. "3 +2 if done by 18:00". A rejected chore pays nothing.

**2. Parent bonus (given at approval).** Optional. When a parent approves, they can add extra points. The approval notification has two approve buttons: **Approve** and **Approve +2** (the amount is a setting, default 2). A parent can also give any amount with the `family_chores.approve` service or from the parent page (6.4). History shows it clearly: "Tidy room 3 + 2 bonus".

**3. Streak bonus (later).** Extra points after N scheduled days in a row. Only scheduled days count. A missed day resets the streak.

Rules:

- A bonus is paid only when a parent approves. Pressing Done never pays by itself.
- Points for one approval = base points + early bonus (if earned) + parent bonus.
- Ledger lines are separate: `chore`, `early_bonus`, `parent_bonus`.
- A parent can still change points by hand at any time, plus or minus.
- If a parent edits a chore's points later, old approvals keep what they were paid.

### 6.4 Parent view

One page for parents, in the same panel and HA app. A parent HA user sees this view; a child user never does (checked on the server).

What it shows:

| Section | What a parent sees and does |
|---|---|
| Waiting | Every pending chore, all children: who, chore, points, early bonus, when pressed. Buttons Approve, Approve +2, Reject. |
| Children | Each child: points balance, screen-time minutes left and used today, timer running or not, chores waiting. Add a child, rename, change colour or archive. |
| Today | Per child, each chore: to do, waiting, approved, or missed. |
| Chores | Add a new chore. Edit or turn off an existing one. Full field list from 6.2. |
| History | Recent points and screen-time changes per child. |
| Adjust | Give or take points by hand with a reason. |

Adding a chore, in the parent view:

1. Open **Add chore**.
2. Pick the child, type the name, pick points.
3. Pick repeat: one-off, every day, or chosen weekdays.
4. Optional: picture, note, due time, early bonus, hide when late.
5. Save. It shows on that child's page straight away.

Who counts as a parent:

- The integration stores a list of parent HA users. Set it at setup: pick users, or default to all administrators.
- Parent checks happen on the server for every parent action. A child user gets "no".
- No extra PIN. The HA login protects the parent view. A PIN can be added later if wanted.

Monitoring from normal HA dashboards (optional): each child has sensors for points, pending count and screen time, plus events when a chore is pressed, approved or rejected. Parents can put those on their own dashboard or automations.

### 6.5 Reporting

Yes: a **Reports** tab on the parent page. Today the design only has the plain History list; this adds real reports built from the same stored records.

Pick a child and a range: this week, last week, this month, or two dates.

| Report | What it shows |
|---|---|
| Summary | Points earned, points spent, balance; chores approved; chores missed; screen minutes bought and used |
| Day by day | One row or small bar per day: chores approved, points, screen minutes |
| By chore | Each chore: times approved, times missed, points paid |
| History | Every ledger line and screen session in the range |

Rules:

- Built from stored submissions, ledger and screen sessions. No extra data is saved for reports.
- **Missed**: a scheduled day ends with no approved submission for that chore. A one-off is missed when its due date passes unapproved. A one-off with no due date is never missed. A rejected chore counts as missed for that day.
- A parent can also see how much screen time was bought and how much was used, side by side.
- Parents can add these numbers to their own HA dashboards through normal HA history, since points and minutes are sensors.
- Later: a weekly summary notification to parents (e.g. Sunday evening) and a simple chart on the Reports tab.

### 6.6 Adding children

Children are Home Assistant users first. The integration links each child to one HA user. It never creates HA users.

To add a child:

1. Make sure the child has an HA user, set to non-admin. (The kids already have these.) If not: **Settings → People → Users → Add user**.
2. On the Family Chores parent page, open **Children → Add child**.
3. Pick the HA user from the list. Only non-admin users with no child linked yet are shown.
4. Type the child's name (default the user's name). Pick a colour and icon.
5. Save.
6. Add chores for the child on the **Chores** tab.
7. On the child's device, open the HA app → Family Chores. Their page loads their own chores.

Rules:

- One HA user links to one child. One-to-one.
- Admin users cannot be linked as children.
- The same form is also in **Settings → Devices & services → Family Chores → Configure**, in case a parent is not using the parent page.
- A user with no link sees neither the child page nor the parent view.
- **Archive child**: hides them and stops their list. Old history stays. Their HA user is not touched. A parent can link them again later.
- A newly linked child with no chores sees "No chores yet".
- Parents are added the same way: a list of HA parent users, set at install (default all admins) and editable in Configure.

### 6.7 Screen time tracking and alerts

Decided in the design review.

**What counts.** On the parent page, each child has a **Screens** list: HA entities that count as screen time. For an Android phone, pick the HA app `binary_sensor.<device>_interactive` (screen on). A TV or console entity can be added later.

**Counting.** While any linked screen is on, the integration counts minutes. All phone screen-on time counts, including pressing Done, checking points and lock-screen glances. Two linked screens on at once still count once. Each on period is stored. HA's own clock is used, so a closed page or an HA restart does not lose time. The child page shows minutes left and minutes used today.

**Buying.** Points buy minutes at the rate set in settings. Minutes go into the child's minute pool. `Points balance` and `minutes pool` are separate numbers.

**At zero.** Parents get one notification ("Alex has used all screen time"). The child page says "Time is up". Time after zero is shown and recorded as **over** minutes. Nothing locks or turns off. A parent can give more minutes or points.

**Parent settings, on the parent page:**

| Setting | What it does |
|---|---|
| Parents | Which HA users are parents: add or remove. |
| Notify devices | Which HA app devices get alerts (every mobile_app notify device HA knows). Tick or untick. |
| Rate | Points per minute (or minutes per point). |
| Approve bonus | The amount on the "Approve +2" button. |

All parents get the alerts on all ticked devices: a Done waiting, and screen time at zero. Each alert goes out once per event.

## 7. Security and trust

- Each child has an HA user account (non-admin). That account is limited to the family_chores panel and the child API. Deny parent services to it in the integration.
- Parents use their normal HA users. Approval requires a parent user.
- The child page runs locally through HA. No external service, no cloud storage.
- The boundary is parental approval, not perfect proof: a child could press Done without doing the chore. That is why parents approve.
- Chores security does not rely on hiding HA menus. A child may see other HA pages (lights, automations), but cannot approve, reject, adjust points, edit chores or see another child's data.

## 8. Open questions

1. What is the screen-time rate? e.g. how many points for 10 minutes, or how many minutes per point?
2. Which entity or entities count as screen time for each child? (phone interactive sensor, TV, console)
3. Resolved: at zero, notify parents only. No auto-stop. Over minutes are recorded.
4. One child now, or plan data for several from day one?
5. Parent view: is the one parent page in 6.4 enough, or do parents also want a separate HA dashboard made for them?
6. Resolved: no need to hide HA menus. Other pages hold lights and automations. Only chores permissions matter.
7. Chores: is the field list in 6.2 right? Anything to add or drop for the first version?
8. Can a child media/money tie-in come later, or points are for screen time only?
9. Where does HA run (HA OS, container, other), and how is its `config` folder reached for install and updates?

## 9. Build plan (rough, not started)

1. Custom integration skeleton + config flow for children/users + storage + sensors.
2. Child panel: list own chores, Done button, points balance.
3. Parent panel: waiting list with Approve / Approve +2 / Reject; add a child (link HA user); add and edit chores; adjust points.
4. Parent notification with Approve / Approve +2 / Reject.
5. Screen time: buy minutes with points, start/stop timer, used minutes recorded.
6. Child HA user + panel visibility, then test in the HA companion app on a child's device and a parent's phone.
7. Later: reports tab, streak bonus, weekly report notification, sensor-triggered chores.

## 10. Decisions log (from review)

- **2026-12-28 — Screen time is tracked from the device in Home Assistant.** Not a Start/Stop timer on the child page. The parent links the screen device (e.g. the child's Android phone `binary_sensor.<device>_interactive`, or a TV/console entity) to the child. HA counts the minutes. The child page shows minutes left and used, with no timer buttons. Details (what counts, what at zero) below in the review.

- **2026-12-28 — At zero, notify parents only.** No auto-stop. Extra minutes are recorded as over. Parents and notification devices are set on the parent page: parent HA users, and the HA app devices to notify. All devices use the HA app. (Q2)
- **2026-12-28 — Any linked entity counts once.** Screen minutes count while any entity in the child's Screens list is on. Two screens on at once still count once. (Q3)
- **2026-12-28 — Points-to-minutes rate is a parent-page setting; minutes never expire.** No daily cap on buying; the points balance is the limit. (Q4)
- **2026-12-28 — A day is the calendar day in HA's local timezone, reset at midnight.** A Done belongs to the day it was pressed; a parent approving later still counts it to that day. Daily chores come back at midnight. Early bonus, "used today", reports and missed all use this day. (Q5)
- **2026-12-28 — A Done stays waiting until a parent answers.** No expiry, no reminder in v1. While it waits, the child cannot press Done for that chore again on that day. Approval later still counts to the Done's day. (Q6)
- **2026-12-28 — After a reject, the child can try again the same day with no limit.** Reject sends the chore back to the child's list; each new Done notifies parents again. A parent can add a short reject reason, shown to the child. (Q7)
- **2026-12-28 — Snapshot the chore on Done.** A waiting Done keeps the name, points and early bonus it had when pressed. Edits apply to future Dones. Turning a chore off stops new Dones but leaves waiting ones. Chores are archived, never hard-deleted; history stays. (Q8)
- **2026-12-28 — No kiosk or hidden HA menus.** Other HA pages hold lights, automations and the like. That is fine. The chores are guarded on the server: child users can only see and press Done for their own chores, and parent actions are refused. Optionally screen-pin the HA app on the phone. (Q9)
- **2026-12-28 — Count all phone screen-on time.** Pressing Done, checking points and lock-screen glances count as screen time too. (Q10)
