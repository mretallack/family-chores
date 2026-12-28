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
| **A. HA companion app + child-only panel** | Child user is logged in to the HA app. Its default page is a single child panel. | Screen pin the HA app. Hide HA chrome for the child user. | **Preferred.** Nothing new to install. Child user is non-admin. |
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
- The child's HA user sees one panel (their child page). Hiding HA's own sidebar/header will be checked during the build (kiosk-mode custom component or theme trick). The HA app is pinned on the phones/tablets so the child stays in it.
- Parent approval lives with the parents: their own HA users and phones.

Option B keeps the same child page code. The same page can also become a PWA later, or be wrapped in a tiny Android WebView app (Option C) without a rewrite.

Assumption to confirm: the child's HA account has no access to parent dashboards/notifications.

## 4. Architecture

Three parts:

1. **HA custom integration `family_chores`** — the core.
   - Config flow: add children (name, colour/icon), add chores.
   - Storage: HA `Store` in `.storage/family_chores` (JSON, local to HA, backed up with HA).
   - Entities: sensors for each child (points balance, pending count, screen-time minutes bought, screen-time minutes used today).
   - Services (parent only): `approve`, `reject`, `adjust_points`, `reset_screen_time`.
   - Child API: HA WebSocket commands or REST endpoints, authenticated as the HA user. The integration checks that the child user may only act for its own child.
   - Child panel: `panel_custom` panel registered by the integration, showing `child.html` (static assets shipped with the integration). This is the whole child UI.
   - Events fired for automations: `family_chores_submitted`, `family_chores_approved`, `family_chores_rejected`, `family_chores_screen_time_started/stopped`.

2. **Child page** (runs in the HA companion app, child user).
   - One page. Shows: points balance, the chores to do (big Done buttons), what is waiting for a parent, approved history, and a screen-time section.
   - Screen-time section: minutes available (bought), minutes used, Start/Stop timer, and a **Buy 10 / 20 / 30 min** set of buttons (prices shown in points).
   - Updates live (assumes 5–10 s polling or HA subscription; polling is simplest and fine).

3. **Parent side** (inside HA, parent user).
   - Actionable notification to the parent's phone when a child presses Done: "Alex — Table set (+3 pt)". Buttons: Approve / Reject.
   - Fallback: services can be called from Developer Tools, an automation, or dashboard buttons.
   - A small pending sensor per child so a dashboard can show what is waiting.
   - Later (if wanted): a parent page like the child page, behind the parent user/PIN.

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

Child taps "Start screen time"
  -> timer runs; used minutes recorded when stopped

Child taps "Stop"
  -> used minutes saved; time ends
```

## 5. Data model

| Store | Fields |
|---|---|
| `children` | id, name, ha_user_id, colour/icon, active |
| `chores` | id, child_id, title, icon, note, points, repeat (one_off / daily / weekdays), weekdays, due_at, hide_after_due, active, created_at |
| `submissions` | id, chore_id, child_id, status (pending/approved/rejected), created_at, decided_at, decided_by |
| `ledger` | id, child_id, delta_points, reason (chore / screen_time / adjustment), ref_id, at |
| `screen_sessions` | id, child_id, started_at, stopped_at, minutes, points_spent |

Points balance = sum of ledger deltas. Never allowed below zero.

## 6. Rules (proposal)

- **Earning:** an approved chore credits its points once. Pending or rejected gives nothing.
- **Approving:** only a parent HA user (configured list of admin/parent user IDs) can approve, reject or adjust points. The child user cannot.
- **Rejecting:** no points. The child sees it was not approved; can try again if allowed.
- **Spending:** the child buys screen time at a fixed rate configured in HA (e.g. 1 point = 5 min), in simple chunks (10/20/30 min) or a single "Buy" with a chosen amount.
- **Screen time recording:** one running session per child. The child starts the timer when screen time begins and stops it when done (or it stops at zero available minutes). Minutes used = session length. The page shows minutes available and minutes used today.
- **What happens at zero:** timer stops; the page says time is up. Actually stopping a device is out of scope for now.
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

Not in the first version: photo proof, shared chores for two children, bonus points for being early, and supervisor tasks.

## 7. Security and trust

- Each child has an HA user account (non-admin). That account is limited to the family_chores panel and the child API. Deny parent services to it in the integration.
- Parents use their normal HA users. Approval requires a parent user.
- The child page runs locally through HA. No external service, no cloud storage.
- The boundary is parental approval, not perfect proof: a child could press Done without doing the chore. That is why parents approve.
- Keep child user accounts separate so a child logging in cannot reach parent dashboards, settings or other children's data.

## 8. Open questions

1. What is the screen-time rate? e.g. how many points for 10 minutes, or how many minutes per point?
2. Screen time recording: is the Start/Stop timer in the child page enough, or should HA track the device/TV itself?
3. At zero screen time, should anything stop automatically, or only show "time is up"?
4. One child now, or plan data for several from day one?
5. Do parents want approval only from phone notifications, or also a small parent page inside HA?
6. Can the child page fully hide HA's sidebar/header on the child's HA user? Check during build; if not clean, use the PWA fallback.
7. Chores: is the field list in 6.2 right? Anything to add or drop for the first version?
8. Can a child media/money tie-in come later, or points are for screen time only?

## 9. Build plan (rough, not started)

1. Custom integration skeleton + config flow for one child + storage + sensors.
2. Child panel: list chores, Done button, points balance.
3. Parent notification with Approve/Reject + approve/reject services.
4. Screen time: buy minutes with points, start/stop timer, used minutes recorded.
5. Child HA user + panel visibility, then test in the HA companion app on the child's device.
6. Later: multiple children, history view, schedules, sensor-triggered chores.
