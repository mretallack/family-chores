# Family Chores — Task List

Source: [`design.md`](./design.md) v0.7. Every task comes from the design; section refs show where.
Repo: `/home/mark/git/family-chores`, branch `main`, remote `origin` https://github.com/mretallack/family-chores.git.

Legend: `[ ]` todo, `[x]` done.

## Phase 0 — Repo setup and CI

CI checks are adapted from `/home/mark/git/ukfuelfinder-ha/.github/workflows/validate.yml`. Its relevant checks are black, isort, pytest with coverage gate (90%), HACS validation and hassfest. Its `ukfuelfinder` pip dependency and network-test ignores are project specific and are not copied.

- [x] **T0.1 — Project tooling files**
  - `requirements-dev.txt`: `pytest`, `pytest-homeassistant-custom-component` (version supporting HA 2026.12.x), `pytest-cov`, `black`, `isort`.
  - `pyproject.toml`: pytest (`testpaths = ["tests"]`, `asyncio_mode = "auto"`, `asyncio_default_fixture_loop_scope = "function"`), coverage (`source = ["custom_components/family_chores"]`), black (`line-length = 100`, `target-version = ["py313"]`), isort (`profile = "black"`, `line_length = 100`).
  - `.gitignore`: Python caches, `.pytest_cache/`, `.coverage`, `htmlcov/`, `.mypy_cache/`, `.env*`, test artifacts.
  - Optional `mypy` settings in `pyproject.toml` for local checks (ukfuelfinder has them; its CI does not run mypy).
  - `tests/conftest.py`: `enable_custom_integrations`, HA user fixtures (admin parent, child user, unlinked user), `freezer` for clock tests, mock `mobile_app` notify services.
- [x] **T0.2 — GitHub Actions workflow `.github/workflows/validate.yml`**
  - Triggers: `push` to `main` and `dev`, `pull_request`, nightly `schedule` (`0 0 * * *`), `workflow_dispatch`.
  - `permissions: {}` at the top.
  - Job `validate`: checkout v4, setup-python v5 with Python 3.13, install `requirements-dev.txt`, run `black --check custom_components tests`, `isort --check-only custom_components tests`, then `PYTHONPATH=. pytest tests/ -v --cov=custom_components/family_chores --cov-report=term-missing --cov-fail-under=90`.
  - Job `validate-hacs`: `hacs/action@main` with `category: "integration"`.
  - Job `validate-hassfest`: `home-assistant/actions/hassfest@master`.
  - Run the same commands locally before first push.
  - Jobs go green once the skeleton and first tests exist (T1.1/T1.5); first full green run is tracked in T8.5.
- [x] **T0.3 — `hacs.json` at repo root**
  - `name: "Family Chores"`, `render_readme: true`, `homeassistant` minimum version (e.g. `2026.12.0`), `country: "GB"`.
- [x] **T0.4 — Repo docs and licence (before publishing)** *(README/CHANGELOG written; screenshots pending Phase 9)*
  - `README.md`: what it is, install steps (4.1), adding a child, screens, parent setup, screenshots.
  - `LICENSE`: MIT.
  - `CHANGELOG.md` kept per release.
  - Optional `custom_components/family_chores/brand/icon.png` (512×512 RGBA) for UI polish.

## Phase 1 — Core integration skeleton (section 4)

- [x] **T1.1 — Integration folder and manifest**
  - `custom_components/family_chores/manifest.json`: domain `family_chores`, name, version, `config_flow: true`, `iot_class: local_push`, `integration_type: hub` (or `service`), `requirements: []`, `dependencies: ["http", "websocket_api", "frontend", "panel_custom"]`, plus hassfest-required keys `codeowners`, `documentation`, `issue_tracker`.
  - `const.py`: domain, storage key `family_chores`, event names, defaults (`DEFAULT_MINUTES_PER_POINT = 5`, `DEFAULT_APPROVE_BONUS = 2`), repeat types, ledger reasons.
  - `strings.json` and `translations/en.json` (config flow, options flow, service names, errors).
- [x] **T1.2 — Config flow: parent HA users**
  - On add integration: pick parent HA users (default all administrators), stored in `settings.parents`.
  - Options flow (Settings → Devices & services → Family Chores → Configure): edit parents; same form reachable from parent dashboard Settings.
  - Options/Configure flow also offers the **add child** form (link an HA user to a child), per 6.6, for parents not using the parent dashboard.
  - Config entry setup creates/loads storage and registers panel, dashboard and listeners; unload reverses them.
- [x] **T1.3 — Storage layer (section 5)**
  - HA `Store` at `.storage/family_chores`, JSON schema matching section 5: `children`, `chores`, `submissions`, `ledger`, `screen_credits`, `screen_usage`, `settings`.
  - Defaults/normalisation on load; atomic save; survives restart.
  - IDs: stable unique ids for children, chores, submissions, ledger, credits, usage.
  - Store a schema version key for future migrations.
- [x] **T1.4 — Core helper modules**
  - `day.py`: HA local timezone date helper, midnight reset timer that fires on local midnight, split usage across days (5, Q5).
  - `points.py`: balance = sum(ledger deltas), never below zero; minus adjustment takes only what exists; screen minutes pool = credits − used, never below zero; over minutes tracked separately (5, 6.3).
  - `schedule.py`: is chore scheduled today (`one_off`, `daily`, `weekdays`); one-off done/approved logic; late detection; hide-when-late; missed calculation rules (6.2, 6.5). A missed one-off stays visible marked late unless hide-when-late is set.
  - `submissions.py`: snapshot fields (title, points, early_bonus, due_at, day); early bonus earned if pressed before due (**press time, not approval time**); approval payout = points + early bonus + parent bonus with separate ledger lines; reject/retry rules (6.1–6.3, Q6–Q8).
  - One Done waiting per chore per day (across one-off, daily and weekdays). After approval the chore is done for that day. A pending Done from an earlier day stays waiting and counts to its press day, while the new day's scheduled chore can be pressed again if daily/weekday.
  - Midnight rollover also triggers sensor updates and page refresh; `used today` resets; daily chores return.
- [x] **T1.5 — Unit tests for Phase 1**
  - Day boundary, midnight reset, timezone (Europe/London), DST edge; weekday match in local timezone.
  - Balance never below zero; adjustment clamp; pool maths; over minutes; split at midnight.
  - Schedule: one-off, daily, weekdays, no-due one-off never missed, rejected-then-approved counts approved.
  - Snapshot and bonus rules (press time vs approval time); editing chore does not change past submissions; pending from earlier day.
- [x] **T1.6 — Buy minutes and pricing**
  - Convert minutes to points from the `minutes_per_point` setting (default 5). Packs 10 / 20 / 30 min.
  - Server checks the child has enough points; deduct via ledger line `screen_time`; add a `screen_credits` row; increase the minute pool; re-arm the zero alert.
  - Price rounds up to the next whole point when the rate does not divide evenly (Q14, e.g. 10 min at 3 min/point = 4 points).
  - Unit tests: exact price at default rate, rounding up, short balance refused, pool and ledger rows, re-arm after buy.

## Phase 2 — Integration services, API, entities, events (sections 4, 6.4, 6.7)

- [x] **T2.1 — Services (parent only)**
  - `family_chores.approve` (with optional `bonus_points`), `family_chores.reject` (optional `reason`), `family_chores.add_chore`, `family_chores.edit_chore`, `family_chores.adjust_points`, `family_chores.adjust_minutes`, plus child-facing services (`submit_done`, `buy_minutes`) or websocket equivalents.
  - Service schemas, validation and `services.yaml` (names, descriptions, fields) so they show in Developer Tools and work in automations.
  - Server permission checks: parent-only services refuse child users; child actions only for own child.
  - Service auth for automation calls (Q15): allow calls with no HA user context (automations, scripts, Developer Tools); refuse calls from a child HA user.
- [x] **T2.2 — Child/parent API**
  - HA WebSocket commands (or REST views) for all UI actions: get child page data; submit Done; buy minutes (via T1.6); parent list/add child/archive/reactivate child; add/edit/archive chore; approve/reject with reason; adjust points/minutes; settings get/set; reports get.
  - Every command checks logged-in HA user server-side: child → own data only; parent → all children; anything else refused (6.1, 7). A request naming another child's chore or submission is refused.
  - Snapshot on Done; pending lock; retry after reject; mark already decided on second approval attempt.
  - Reject reason length limit and input validation on names/points/minutes/dates; refuse invalid values.
- [x] **T2.3 — Sensors per child**
  - Points balance, pending count, screen-time minutes left, screen-time minutes used today (per design 4).
  - Unique ids, names, device info; update on every data change and at midnight; attributes where helpful (over minutes).
- [x] **T2.4 — Events**
  - `family_chores_submitted`, `family_chores_approved`, `family_chores_rejected`, `family_chores_screen_time_zero` fired with child/submission ids and points/minutes.
- [x] **T2.5 — Live updates to open pages**
  - Integration signals every data change (new Done, approve/reject, buy, adjust, screen tick) through HA dispatcher or events.
  - Pushed over HA WebSocket subscription (Q18); child panel and parent dashboard re-render on change. Refresh on focus is the fallback; no polling timer.
  - Test: parent approves on one connection; child page updates without reload.
- [x] **T2.6 — Integration tests for Phase 2**
  - Config flow (add, defaults, options, validation, add-child form in Configure).
  - Services success and refusal paths (child user refused, wrong-child refused, automation/no-user rule).
  - WebSocket commands end to end with real HA user fixtures.
  - Sensors update and show correct values; events fire once.
  - Storage persists across reload/restart: pending Dones, points, credits, usage and settings survive; midnight timer re-armed; listeners reattached.
- [x] **T2.7 — Full-flow integration test**
  - One test from Done → notify → approve → ledger → sensor → buy → screen on → screen minutes used → zero event → over minutes → report.
  - Also reject → retry → approve path, and check no points before approval.

## Phase 3 — Parent dashboard (sections 4, 6.4; separate, admin-only)

- [x] **T3.1 — Register separate admin-only dashboard**
  - Register dashboard "Family Chores (Parents)" with its own sidebar item; set admin-only via HA dashboard access control so child users do not see or open it (Q13, 6.4).
  - Panel loads static frontend assets served by HA; only admin users can fetch.
- [x] **T3.2 — Waiting section**
  - All pending Dones across children: who, chore, points, early bonus, pressed time.
  - Buttons Approve, Approve +N (N from the approve-bonus setting, default 2), Reject with optional reason.
  - Custom bonus field on approval: a parent can give any extra points amount, not only the preset (6.3).
  - Decided-elsewhere shows "already approved" / "already rejected".
- [x] **T3.3 — Children section**
  - Per child: points, minutes left, used today, over minutes, waiting count.
  - Add child (pick non-admin HA user not yet linked, default name, colour, icon), edit screens (list HA entities), rename, change colour, archive/reactivate (6.6).
  - One-to-one HA user link enforced; admins refused as children; archived child keeps history and stops list.
- [x] **T3.4 — Today section**
  - Per child each chore status: to do, waiting, approved, late, missed.
  - Pending Done from an earlier day still shows, labelled with its press day.
- [x] **T3.5 — Chores section**
  - Add/edit/off/archive chore; full fields (6.2): name, points, repeat + weekdays, icon/picture, note, due date/time, early bonus (requires due time), hide when late (requires due date/time), active.
  - Validation: at least one weekday for weekdays repeat; points are a non-negative whole number; early bonus needs due time.
  - Edits apply to future Dones only; archive never hard-deletes; turning off stops new Dones only; waiting Dones stay answerable.
- [x] **T3.6 — History section**
  - Recent points, screen-time and screen-usage changes per child with reasons and refs.
- [x] **T3.7 — Adjust section**
  - Give/take points by hand with a reason; give/remove screen minutes; balance/pool never below zero.
- [x] **T3.8 — Settings section**
  - Parents list (add/remove HA users), notify devices (every `mobile_app` notify device, tick/untick), rate (minutes per point, default 5), approve bonus amount (default 2).
  - Saving updates storage and re-renders.
- [x] **T3.9 — Dashboard tests** *(API-level and static panel asset tests; browser smoke test not automated)*
  - API-level tests for each dashboard action and permission; frontend smoke test if practical.
  - Empty states (no children, no chores, no history) and live refresh via T2.5.

## Phase 4 — Child panel (sections 3, 4; one page for all children)

- [x] **T4.1 — Register child custom panel**
  - One panel "Family Chores" in sidebar for the HA app; static page served by HA.
  - Uses logged-in HA user → linked child; no child picker.
  - Unlinked user sees "No chores linked"; linked child with no chores sees "No chores yet".
- [x] **T4.2 — Child page main view**
  - Points balance.
  - Own chores for today with big Done buttons; early bonus text ("3 +2 if done by 18:00") and due time; hide-when-late respected; late shown.
  - Nothing about other children; editable page cannot reach other data (server guards).
- [x] **T4.3 — Waiting, history and reject reasons**
  - What is waiting for a parent; approved history; rejected items with optional reason; Done locked while pending that day; retry allowed after reject.
  - Child history also shows own point changes (adjustments, bonuses) and screen-time changes (buys, usage), per section 6.
- [x] **T4.4 — Screen-time section**
  - Minutes left, minutes used today, over minutes; Buy 10 / 20 / 30 min buttons with point prices from rate (T1.6); disabled when points short; "Time is up" state at zero; no Start/Stop timer buttons.
  - Updates live when a parent approves or adjusts (T2.5).
- [ ] **T4.5 — Child panel tests** *(API/page-data state and permission tests done; browser smoke test pending T9.7)*
  - Permission tests: child only sees own chores/points, cannot submit another child's chore, cannot approve/reject, cannot buy for another child.
  - States: unlinked user sees "No chores linked"; linked child with no chores sees "No chores yet"; time-is-up state; rejected reason shown.
  - UI logic tests or browser smoke test on Android-sized viewport.

## Phase 5 — Parent notifications (sections 4, 6.3, 6.7)

- [x] **T5.1 — Notify device discovery and fan-out**
  - Find all `mobile_app` notify services; send each alert once to every ticked device of every parent.
  - Skip devices unticked; handle missing/unavailable notify service gracefully.
- [x] **T5.2 — Done notification with actions**
  - On new Done (including a retry after reject): title/body naming child and chore with points/early bonus; actions Approve, Approve +N (N from setting), Reject. Embed submission id in the action id.
  - Action handler via `mobile_app_notification_action` event: approve/reject; reject from notification is without reason (reason can be given on the parent page); verify handler is a parent and submission is still pending.
  - Approval from two parents: second gets "already approved/rejected"; stale or unknown ids handled cleanly.
- [x] **T5.3 — Screen-time-zero alert**
  - Alert "child has used all screen time" when pool reaches zero, and when a screen starts while pool is already zero.
  - No repeat while it stays zero; re-arm once minutes are added (buy minutes or adjust minutes) (Q2, 6.7).
- [x] **T5.4 — Notification tests**
  - Mock notify services; assert payloads, actions, ticked devices only, one-per-event, zero-alert arming rules.

## Phase 6 — Screen time tracking (section 6.7)

- [x] **T6.1 — Screen entity linking**
  - Per child Screens list stores HA entity ids; parent edits via Children section.
  - Validate entity exists and is on/off style (`binary_sensor.*_interactive` suggested).
  - `unknown`/`unavailable` counts as off; removing an entity while it is on closes the open usage period first.
- [x] **T6.2 — On-period counting**
  - Listen to linked entities state changes (and restore on HA start); record screen_usage rows start/end.
  - Count minutes while any linked entity is on; two on at once counts once (Q3).
  - Use HA clock: closed page or HA restart does not lose time; repair/continue open usage on restart.
  - Split a session crossing midnight across days (5).
- [x] **T6.3 — Pool, over minutes and zero alert**
  - Against minute pool: used today, over minutes after zero; never below-zero pool; fire `family_chores_screen_time_zero` and the zero alert per T5.3.
- [x] **T6.4 — Screen-time tests**
  - State-change tests for single/multiple entities, overlap counts once, restart resume, midnight split, deletion of entity while on, unavailable treated as off, zero-alert once then re-arm; over minutes after zero.

## Phase 7 — Reports (section 6.5)

- [x] **T7.1 — Report API and queries**
  - Pick child and range: this week, last week, this month, two dates.
  - Summary: points earned/spent/balance, chores approved/missed, minutes bought/used, over minutes.
  - Day by day rows: chores approved, points, screen minutes.
  - By chore: times approved, times missed, points paid.
  - History: every ledger line and screen session in range.
  - Built only from stored records; no extra storage.
- [x] **T7.2 — Reports tab on parent dashboard**
  - Child picker, range picker, the four views, simple tables/bars.
- [x] **T7.3 — Missed calculation and report tests**
  - Scheduled day with no approved submission = missed; one-off missed when due date passes unapproved; one-off no due date never missed; rejected with no later approval = missed.
  - Missed one-off still shows on child page marked late unless hide-when-late (Q17).
  - Range boundary, midnight/timezone, empty data cases.

## Phase 8 — Packaging, install and docs (section 4.1, Q11)

- [x] **T8.1 — HACS/Manifest compliance pass (done 2026-12-28: brand icons, repo description and topics added; HACS + hassfest green)**
  - `manifest.json`, `hacs.json`, translations, `brand/` pass local `black`, `isort`, `pytest`, and (on GitHub) HACS + hassfest jobs.
  - Set GitHub repo description and topics (e.g. `home-assistant`, `hacs`, `chores`), as ukfuelfinder-ha does for HACS.
- [ ] **T8.2 — README and install guide** *(README written; screenshots pending Phase 9)*
  - Install via Marketplace / HACS custom repository → Integration → restart HA → Add integration → pick parents.
  - Setup children, chores, screens, notify devices; child device steps; screen pinning optional.
  - Document default rate (1 point = 5 minutes), parent bonus default 2, the four sensors parents can add to their own dashboards, and the events for automations.
  - Screenshots of child page and parent dashboard. Keep personal hostnames and home details out of the public README.
- [x] **T8.3 — Versioning and release process (done 2026-12-28: v0.1.0 tagged and released)**
  - First release `v0.1.0` (tag + GitHub release) is needed before HACS can install the custom repository.
  - Bump `manifest.json` version + `CHANGELOG.md`; publish GitHub release; update in HACS; restart HA.
- [x] **T8.4 — GitHub remote and first push (done 2026-12-28)**
  - Repo `mretallack/family-chores`; remote `origin` set; `main` pushed; default branch `main`.
- [x] **T8.5 — First CI run on GitHub (done 2026-12-28: run 52361932646 all jobs green)**
  - Once the Phase 0 workflow is in place, confirm the push/PR run starts and all jobs pass: black, isort, pytest with coverage ≥90%, HACS validation, hassfest.

## Phase 9 — Live testing on HA and phones (section 9 step 6)

- [x] **T9.1 — Install on live HA (done 2026-12-28)**
  - Install via HACS custom repository (needs the T8.3 release) on HA 2026.12.3; add integration; pick parent admin users; create a test child user (non-admin) and link.
- [ ] **T9.2 — Parent dashboard on parent phone** *(in live use; non-admin parent and template chores covered by Phase 11)*
  - Parent user sees dashboard; a non-parent sees "Parents only" and gets no data.
  - Add child, add chores (each repeat type), approve, reject with reason, adjust, edit settings.
- [ ] **T9.3 — Child page on child Android phone (HA app)**
  - Done flow, pending state, retry after reject, buy minutes, balance/pool updates, "No chores linked" check.
  - Live update: parent approves on parent phone and child page updates without a manual reload.
- [ ] **T9.4 — Notifications on phones**
  - Done notification Approve / Approve +2 / Reject actions work; double-parent decision message; screen-zero alert once and re-arm.
- [ ] **T9.5 — Screen-time real-device check**
  - Count from `binary_sensor.<device>_interactive`: screen off/on, pressing Done counts, lock glance counts, multiple screens once, over minutes, midnight reset.
- [ ] **T9.6 — Clean up test data**
  - Remove test child/chores if they were only for testing; keep a short note in README/CHANGELOG.
- [ ] **T9.7 — (Optional) Throwaway real HA instance for full-stack test**
  - Run a separate HA instance (Docker or venv) on a spare port with its own config dir; link `custom_components/family_chores`; restart.
  - Create test admin and child users there; run the T9.2–T9.5 checks on that instance before touching live HA.
  - Why: the pytest harness fakes HA core (Python) only. A real instance also tests the panel UI, parent-only dashboard, real mobile_app notifications and the phone screen sensor.

## Phase 10 — Later (not v1, per section 8.4 / 9.7)

- [ ] **T10.1 — Weekly summary notification to parents** (e.g. Sunday evening) and a simple chart.
- [ ] **T10.2 — Streak bonus**: extra points after N scheduled days in a row; missed day resets.
- [ ] **T10.3 — Chores from HA sensors** (e.g. dishwasher done).
- [ ] **T10.4 — Parent PIN for parent view** (optional, if wanted).
- [ ] **T10.5 — Pocket money** (explicitly not now unless asked later).
- [ ] **T10.6 — Auto-stop / locking the screen at zero** (explicitly not now; parents are only notified).
- [ ] **T10.7 — Out of scope for v1:** photo proof, truly shared chores where two children share one chore and one history (independent copies for several children are in T12.4), supervisor tasks, and the rest of the original add-on's features (recipes, calendar, lessons, shopping list).

## Phase 11 — Feedback round 1 (v0.2.0, 2026-12-29)

Feedback from live use by Mark on 2026-12-28/29. Design refs: sections 3, 4, 5, 6.1, 6.2, 6.4, 6.5, 6.6, 7, 10 (Q19–Q22).

- [x] **T11.1 — Fix the time-based screen test** *(fixed; CI validate, HACS and hassfest green on run 52472479178)*
  - CI nightly run 52455890374 failed `tests/test_screen.py::test_midnight_split_and_delete_entity_while_on` (got 354, expected 60). Cause: removing the entity closes the session at the real clock; after 00:30 the extra time is recorded.
  - Freeze the clock with `freezer.move_to("2026-12-29 00:30:00+00:00")` in that test. Check no other test depends on the real clock around midnight.
  - Run the full suite and confirm the scheduled CI run goes green.

- [x] **T11.2 — Design v0.6 (done 2026-12-29)**
  - Template (ad hoc) chores, one waiting Done at a time, non-admin parents, page Home/Back header.
  - Updated sections 3, 4, 5, 6.1, 6.2, 6.4, 6.5, 6.6, 7, 10 and decisions Q19–Q22.

- [x] **T11.3 — Template chores (Q19, Q20)** *(code, UI and tests done 2026-12-29)*
  - Add repeat type `template` (one_off / daily / weekdays / template).
  - Always shown; no schedule, no due date, no end date. Saving as template clears due_date, due_time, early_bonus and hide_after_due; changing back starts them empty.
  - One Done waiting at a time. After approve or reject the child can press again the same day, no limit. Each approved Done pays points.
  - Scheduled chores: one Done per day, waiting or approved; retry only after a reject.
  - Never late, never missed. Reports skip templates in missed; count their approvals and points.
  - Child page: template card with **"I have done this"** button. Card stays; waiting says Waiting; after approval shows "Done N today".
  - Parent page: repeat option in add/edit chore; Today shows template waiting or "N approved today".
  - Tests: manager rules, schedule/status, reports, services, API, panel JS.

- [x] **T11.4 — Non-admin parents (Q21)** *(code, flow, UI and tests done 2026-12-29)*
  - Parent list can hold any HA user who is not a linked child. A user cannot be both parent and linked child. Children stay non-admin; admins cannot be linked as children.
  - At least one parent is required; removing the last parent is refused. System users never show in pickers.
  - Config flow and options flow parent picker lists all non-system users, admins ticked by default for a new config.
  - Parent checks on the server use the stored parent list, not the HA admin flag. Child server checks stay as they are.
  - Parent panel registered with `require_admin=False`. Parent data WS/API calls refuse non-parents. Panel shows "Parents only" for a non-parent.
  - README note: the sidebar item is visible to all logged-in users; the server guards the data.
  - Tests: config/options flow, manager parent checks, API/WS refusal for non-parent and linked child, panel render.

- [x] **T11.5 — Page header with Home and Back (Q22)** *(both panels done 2026-12-29)*
  - Both child and parent pages get a top bar: title, **Home** button to `/`, **Back** button. Back calls `history.back()` when history exists, else `/`. Swipe-back still works.
  - CSS for mobile. Tests for header markup and actions.

- [x] **T11.6 — Docs and version 0.2.0** *(README, CHANGELOG, manifest 0.2.0 done 2026-12-29)*
  - README: template chores, non-admin parents, sidebar visibility, Home/Back header.
  - CHANGELOG: 0.2.0 entry. Bump `manifest.json` version to 0.2.0.
  - Update design status/tasks if anything changes during the build.

- [ ] **T11.7 — Live test and release v0.2.0** *(v0.2.0 tagged and released 2026-12-29; live test pending. v0.2.1 released 2026-12-29 with a version query on the panel script URL to bust the browser cache)*
  - Install on live HA; test template chore from child and parent pages ("I have done this", retry after decision), a non-admin parent account, Home/Back on both pages, and the midnight screen check.
  - Push, CI green (black, isort, pytest with coverage, HACS, hassfest), tag and publish release v0.2.0.

## Phase 12 — Feedback round 2 (v0.3.0, 2026-12-30)

Feedback from live use by Mark on 2026-12-30. Design refs: sections 4, 6.2, 6.4, 6.7, 10 (Q23–Q26).

- [x] **T12.1 — Design v0.7 (done 2026-12-30)**
  - Separate add/edit chore view, Chores list first with Add at bottom, Screens entity picker, create a chore for several children as independent copies, setting help text including Notify devices.
  - Updated sections 4, 6.2, 6.4, 6.7, 10 and decisions Q23–Q26.

- [x] **T12.2 — Chores tab layout and separate add/edit view (Q23)** *(done 2026-12-30)*
  - Chores tab: the existing "All chores" list card at the top, **Add chore** button at the bottom of the card.
  - Tapping Add chore or Edit opens a full-page editor view in the same panel: only the form is shown, scrolled to the top, tab bar hidden. Heading says Add chore or Edit chore plus the chore's name for edit.
  - In the editor, top bar **Back**, **Cancel** and the phone back gesture return to the list without saving; Save returns to the list after saving. Opening the editor adds one browser history entry (`history.pushState`), and a `popstate` listener closes the editor back to the list.
  - Edit shows the child's name read-only. No inline chore form in the list. Existing fields and template hiding stay as they are.
  - If no child is active, disable Add chore with a short note.

- [x] **T12.3 — Screens entity picker on Children tab (Q24)** *(done 2026-12-30)*
  - Replace the comma-separated Screens text box with a searchable tick-list of HA entities from `hass.states` in domains `binary_sensor`, `switch`, `input_boolean`, showing friendly name and entity id.
  - Search box filters by name or id. Searching only hides rows and keeps ticks; each child's search text is separate (kept per child while the page is open).
  - Ticked entities save to `screen_entities`.
  - Already saved entity ids stay shown (marked missing) if the entity is not in HA right now, so they can be unticked.
  - Keep server validation as is; removing a ticked entity while it is on still closes the usage period first.

- [x] **T12.4 — Create a chore for several children as independent copies (Q25)** *(done 2026-12-30)*
  - Add chore form: tick one or more active children (default the only child or the first one; at least one required, error if none).
  - Parent panel sends one `family_chores/add_chore` WS call with `child_ids` (one or more). Server validates once and creates one independent chore per child in one save: own id, submissions and history; copies are not linked. Keep `child_id` accepted for existing callers; the `family_chores.add_chore` service keeps one child.
  - Editing a copy changes only that child's copy. A child may already have a chore with the same name; duplicates are allowed. Storage shape is unchanged (one chore row per child).
  - Refuse the call when `child_ids` is empty or names an unknown or archived child; no copies are made.
  - Show the error and keep the form open; reload the list after saving.
  - Tests: adding the same chore to two children makes two independent chores; editing or archiving one leaves the other untouched; each child's page shows only their own copy; validation failures make no copies.

- [x] **T12.5 — Settings help text (Q26)** *(done 2026-12-30)*
  - Short muted help line under each Settings option: Parents, Notify devices, Rate, Approve bonus.
  - Notify devices help text explains: alerts for a new Done and for screen time running out go through the Home Assistant app to each ticked phone or tablet; tick every device a parent uses; each alert goes once to each ticked device.
  - Tests: panel static strings include the Notify devices help text.

- [x] **T12.6 — Static panel tests (T12.2–T12.5)** *(done 2026-12-30: 112 tests pass, 98% coverage)*
  - Assert panel.js contains the list-first layout and Add chore button, editor Back/Cancel/Save actions and history push/pop handling, entity picker strings and domain filter, multi-child checkboxes and the single add_chore call sending `child_ids`, and the setting help lines.
  - Run black, isort, full pytest with coverage, and CI green on the PR.

- [x] **T12.7 — Docs and version 0.3.0** *(README, CHANGELOG, manifest and const VERSION 0.3.0 done 2026-12-30)*
  - README: Chores page layout, separate add/edit view, multi-child chore creation, Screens picker, Settings help text.
  - CHANGELOG: 0.3.0 entry. Bump `manifest.json` and `const.py` VERSION to 0.3.0 (panel script URL picks up `?v=0.3.0`).
  - Update design status/tasks if anything changes during the build.

- [ ] **T12.8 — Live test and release v0.3.0** *(wait for Mark's go-ahead before releasing)*
  - Install on live HA; test the Chores list and separate add/edit view, Screens picker, creating one chore for two children and editing one copy, and the Settings help text.
  - Push branch, CI green (black, isort, pytest with coverage, HACS, hassfest), PR, merge, tag and publish release v0.3.0.

## Done definition

- All Phase 0–9 tasks ticked; CI green on `main` (black, isort, pytest ≥90% coverage, HACS, hassfest).
- Live checks in Phase 9 passed on the child and parent phones.
- Phase 12 tasks ticked and v0.3.0 released after Mark's go-ahead.
- Design and task list updated with any decisions made during the build.
