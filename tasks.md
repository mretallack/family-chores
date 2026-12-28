# Family Chores — Task List

Source: [`design.md`](./design.md) v0.3. Every task comes from the design; section refs show where.
Repo: `/home/mark/git/family-chores`, branch `main`, remote `origin` https://github.com/mretallack/family-chores.git.

Legend: `[ ]` todo, `[x]` done.

## Phase 0 — Repo setup and CI

CI checks are adapted from `/home/mark/git/ukfuelfinder-ha/.github/workflows/validate.yml`. Its relevant checks are black, isort, pytest with coverage gate (90%), HACS validation and hassfest. Its `ukfuelfinder` pip dependency and network-test ignores are project specific and are not copied.

- [ ] **T0.1 — Project tooling files**
  - `requirements-dev.txt`: `pytest`, `pytest-homeassistant-custom-component`, `pytest-cov`, `black`, `isort`.
  - `pyproject.toml`: pytest (`testpaths = ["tests"]`, `asyncio_mode = "auto"`, `asyncio_default_fixture_loop_scope = "function"`), coverage (`source = ["custom_components/family_chores"]`), black (`line-length = 100`, `target-version = ["py313"]`), isort (`profile = "black"`, `line_length = 100`).
  - `.gitignore`: Python caches, `.pytest_cache/`, `.coverage`, `htmlcov/`, `.mypy_cache/`, `.env*`, test artifacts.
  - Optional `mypy` settings in `pyproject.toml` for local checks (ukfuelfinder has them; its CI does not run mypy).
- [ ] **T0.2 — GitHub Actions workflow `.github/workflows/validate.yml`**
  - Triggers: `push` to `main` and `dev`, `pull_request`, nightly `schedule` (`0 0 * * *`), `workflow_dispatch`.
  - `permissions: {}` at the top.
  - Job `validate`: checkout v4, setup-python v5 with Python 3.13, install `requirements-dev.txt`, run `black --check custom_components tests`, `isort --check-only custom_components tests`, then `PYTHONPATH=. pytest tests/ -v --cov=custom_components/family_chores --cov-report=term-missing --cov-fail-under=90`.
  - Job `validate-hacs`: `hacs/action@main` with `category: "integration"`.
  - Job `validate-hassfest`: `home-assistant/actions/hassfest@master`.
  - Run the same commands locally before first push.
- [ ] **T0.3 — `hacs.json` at repo root**
  - `name: "Family Chores"`, `render_readme: true`, `homeassistant` minimum version (e.g. `2026.12.0`), `country: "GB"`.
- [ ] **T0.4 — Repo docs and licence (before publishing)**
  - `README.md`: what it is, install steps (4.1), adding a child, screens, parent setup, screenshots.
  - `LICENSE`: MIT.
  - `CHANGELOG.md` kept per release.
  - Optional `custom_components/family_chores/brand/icon.png` (512×512 RGBA) for UI polish.

## Phase 1 — Core integration skeleton (section 4)

- [ ] **T1.1 — Integration folder and manifest**
  - `custom_components/family_chores/manifest.json`: domain `family_chores`, name, version, `config_flow: true`, `iot_class: local_push`, `integration_type: hub` (or `service`), `requirements: []`, `dependencies: ["http", "websocket_api", "frontend", "panel_custom"]`.
  - `const.py`: domain, storage key `family_chores`, event names, defaults (`DEFAULT_MINUTES_PER_POINT = 5`, `DEFAULT_APPROVE_BONUS = 2`), repeat types, ledger reasons.
  - `strings.json` and `translations/en.json` (config flow, options flow, service names, errors).
- [ ] **T1.2 — Config flow: parent HA users**
  - On add integration: pick parent HA users (default all administrators), stored in `settings.parents`.
  - Options flow (Settings → Devices & services → Family Chores → Configure): edit parents; same form reachable from parent dashboard Settings.
  - Config entry setup creates/loads storage and registers panel, dashboard and listeners; unload reverses them.
- [ ] **T1.3 — Storage layer (section 5)**
  - HA `Store` at `.storage/family_chores`, JSON schema matching section 5: `children`, `chores`, `submissions`, `ledger`, `screen_credits`, `screen_usage`, `settings`.
  - Defaults/normalisation on load; atomic save; survives restart.
  - IDs: stable unique ids for children, chores, submissions, ledger, credits, usage.
- [ ] **T1.4 — Core helper modules**
  - `day.py`: HA local timezone date helper, midnight reset timer that fires on local midnight, split usage across days (5, Q5).
  - `points.py`: balance = sum(ledger deltas), never below zero; minus adjustment takes only what exists; screen minutes pool = credits − used, never below zero; over minutes tracked separately (5, 6.3).
  - `schedule.py`: is chore scheduled today (`one_off`, `daily`, `weekdays`); one-off done/approved logic; late detection; hide-when-late; missed calculation rules (6.2, 6.5).
  - `submissions.py`: snapshot fields (title, points, early_bonus, due_at, day); early bonus earned if pressed before due; approval payout = points + early bonus + parent bonus with separate ledger lines; reject/retry rules (6.1–6.3, Q6–Q8).
- [ ] **T1.5 — Unit tests for Phase 1**
  - Day boundary, midnight reset, timezone (Europe/London), DST edge.
  - Balance never below zero; adjustment clamp; pool maths; over minutes; split at midnight.
  - Schedule: one-off, daily, weekdays, no-due one-off never missed, rejected-then-approved counts approved.
  - Snapshot and bonus rules; editing chore does not change past submissions.

## Phase 2 — Integration services, API, entities, events (sections 4, 6.4, 6.7)

- [ ] **T2.1 — Services (parent only)**
  - `family_chores.approve` (with optional `bonus_points`), `family_chores.reject` (optional `reason`), `family_chores.add_chore`, `family_chores.edit_chore`, `family_chores.adjust_points`, `family_chores.adjust_minutes`, plus child-facing services (`submit_done`, `buy_minutes`) or websocket equivalents.
  - Server permission checks: parent-only services refuse child users; child actions only for own child.
- [ ] **T2.2 — Child/parent API**
  - HA WebSocket commands (or REST views) for all UI actions: get child page data; submit Done; buy minutes; parent list/add child/archive; add/edit/archive chore; approve/reject with reason; adjust points/minutes; settings get/set; reports get.
  - Every command checks logged-in HA user server-side: child → own data only; parent → all children; anything else refused (6.1, 7).
  - Snapshot on Done; pending lock; retry after reject; mark already decided on second approval attempt.
- [ ] **T2.3 — Sensors per child**
  - Points balance, pending count, screen-time minutes left, screen-time minutes used today (per design 4).
  - Unique ids, names, device info; update on every data change; attributes where helpful (over minutes).
- [ ] **T2.4 — Events**
  - `family_chores_submitted`, `family_chores_approved`, `family_chores_rejected`, `family_chores_screen_time_zero` fired with child/submission ids and points/minutes.
- [ ] **T2.5 — Integration tests for Phase 2**
  - Config flow (add, defaults, options, validation).
  - Services success and refusal paths (child user refused, wrong-child refused).
  - WebSocket commands end to end with real HA user fixtures.
  - Sensors update and show correct values; events fire once.
  - Storage persists across reload/restart.

## Phase 3 — Parent dashboard (sections 4, 6.4; separate, admin-only)

- [ ] **T3.1 — Register separate admin-only dashboard**
  - Register dashboard "Family Chores (Parents)" with its own sidebar item; set admin-only via HA dashboard access control so child users do not see or open it (Q13, 6.4).
  - Panel loads static frontend assets served by HA; only admin users can fetch.
- [ ] **T3.2 — Waiting section**
  - All pending Dones across children: who, chore, points, early bonus, pressed time.
  - Buttons Approve, Approve +2 (amount from setting), Reject with optional reason.
  - Decided-elsewhere shows "already approved" / "already rejected".
- [ ] **T3.3 — Children section**
  - Per child: points, minutes left, used today, over minutes, waiting count.
  - Add child (pick non-admin HA user not yet linked, default name, colour, icon), edit screens (list HA entities), rename, change colour, archive/reactivate (6.6).
  - One-to-one HA user link enforced; admins refused as children; archived child keeps history and stops list.
- [ ] **T3.4 — Today section**
  - Per child each chore status: to do, waiting, approved, late, missed.
- [ ] **T3.5 — Chores section**
  - Add/edit/off/archive chore; full fields (6.2): name, points, repeat + weekdays, icon/picture, note, due date/time, early bonus (requires due time), hide when late, active.
  - Edits apply to future Dones only; archive never hard-deletes; turning off stops new Dones only.
- [ ] **T3.6 — History section**
  - Recent points, screen-time and screen-usage changes per child with reasons and refs.
- [ ] **T3.7 — Adjust section**
  - Give/take points by hand with a reason; give/remove screen minutes; balance/pool never below zero.
- [ ] **T3.8 — Settings section**
  - Parents list (add/remove HA users), notify devices (every `mobile_app` notify device, tick/untick), rate (minutes per point, default 5), approve bonus amount (default 2).
  - Saving updates storage and re-renders.
- [ ] **T3.9 — Dashboard tests**
  - API-level tests for each dashboard action and permission; frontend smoke test if practical.

## Phase 4 — Child panel (sections 3, 4; one page for all children)

- [ ] **T4.1 — Register child custom panel**
  - One panel "Family Chores" in sidebar for the HA app; static page served by HA.
  - Uses logged-in HA user → linked child; no child picker.
  - Unlinked user sees "No chores linked"; linked child with no chores sees "No chores yet".
- [ ] **T4.2 — Child page main view**
  - Points balance.
  - Own chores for today with big Done buttons; early bonus text ("3 +2 if done by 18:00") and due time; hide-when-late respected; late shown.
  - Nothing about other children; editable page cannot reach other data (server guards).
- [ ] **T4.3 — Waiting, history and reject reasons**
  - What is waiting for a parent; approved history; rejected items with optional reason; Done locked while pending that day; retry allowed after reject.
- [ ] **T4.4 — Screen-time section**
  - Minutes left, minutes used today, over minutes; Buy 10 / 20 / 30 min buttons with point prices from rate; disabled when points short; "Time is up" state at zero; no Start/Stop timer buttons.
- [ ] **T4.5 — Child panel tests**
  - Permission tests: child only sees own chores/points, cannot submit another child's chore, cannot approve/reject, cannot buy for another child.
  - UI logic tests or browser smoke test on Android-sized viewport.

## Phase 5 — Parent notifications (sections 4, 6.3, 6.7)

- [ ] **T5.1 — Notify device discovery and fan-out**
  - Find all `mobile_app` notify services; send each alert once to every ticked device of every parent.
  - Skip devices unticked; handle missing/unavailable notify service gracefully.
- [ ] **T5.2 — Done notification with actions**
  - On new Done: title/body naming child and chore with points/early bonus; actions Approve, Approve +2, Reject.
  - Action handler via `mobile_app_notification_action` event: approve/reject; reject opens/closes with optional reason flow if practical.
  - Approval from two parents: second gets "already approved/rejected".
- [ ] **T5.3 — Screen-time-zero alert**
  - Alert "child has used all screen time" when pool reaches zero, and when a screen starts while pool is already zero.
  - No repeat while it stays zero; re-arm once minutes are added (Q2, 6.7).
- [ ] **T5.4 — Notification tests**
  - Mock notify services; assert payloads, actions, ticked devices only, one-per-event, zero-alert arming rules.

## Phase 6 — Screen time tracking (section 6.7)

- [ ] **T6.1 — Screen entity linking**
  - Per child Screens list stores HA entity ids; parent edits via Children section.
  - Validate entity exists and is on/off style (`binary_sensor.*_interactive` suggested).
- [ ] **T6.2 — On-period counting**
  - Listen to linked entities state changes (and restore on HA start); record screen_usage rows start/end.
  - Count minutes while any linked entity is on; two on at once counts once (Q3).
  - Use HA clock: closed page or HA restart does not lose time; repair/continue open usage on restart.
  - Split a session crossing midnight across days (5).
- [ ] **T6.3 — Pool, over minutes and zero alert**
  - Against minute pool: used today, over minutes after zero; never below-zero pool; fire `family_chores_screen_time_zero` and the zero alert per T5.3.
- [ ] **T6.4 — Screen-time tests**
  - State-change tests for single/multiple entities, overlap counts once, restart resume, midnight split, deletion of entity, zero-alert once then re-arm.

## Phase 7 — Reports (section 6.5)

- [ ] **T7.1 — Report API and queries**
  - Pick child and range: this week, last week, this month, two dates.
  - Summary: points earned/spent/balance, chores approved/missed, minutes bought/used, over minutes.
  - Day by day rows: chores approved, points, screen minutes.
  - By chore: times approved, times missed, points paid.
  - History: every ledger line and screen session in range.
  - Built only from stored records; no extra storage.
- [ ] **T7.2 — Reports tab on parent dashboard**
  - Child picker, range picker, the four views, simple tables/bars.
- [ ] **T7.3 — Missed calculation and report tests**
  - Scheduled day with no approved submission = missed; one-off missed when due date passes unapproved; one-off no due date never missed; rejected with no later approval = missed.
  - Range boundary, midnight/timezone, empty data cases.

## Phase 8 — Packaging, install and docs (section 4.1, Q11)

- [ ] **T8.1 — HACS/Manifest compliance pass**
  - `manifest.json`, `hacs.json`, translations, `brand/` pass local `black`, `isort`, `pytest`, and (on GitHub) HACS + hassfest jobs.
- [ ] **T8.2 — README and install guide**
  - Install via Marketplace / HACS custom repository → Integration → restart HA → Add integration → pick parents.
  - Setup children, chores, screens, notify devices; child device steps; screen pinning optional.
  - Screenshots of child page and parent dashboard.
- [ ] **T8.3 — Versioning and release process**
  - Bump `manifest.json` version + `CHANGELOG.md`; publish GitHub release; update in HACS; restart HA.
- [x] **T8.4 — GitHub remote and first push (done 2026-12-28)**
  - Repo `mretallack/family-chores`; remote `origin` set; `main` pushed; default branch `main`.
- [ ] **T8.5 — First CI run on GitHub**
  - Once the Phase 0 workflow is in place, confirm the push/PR run starts and all jobs pass: black, isort, pytest with coverage ≥90%, HACS validation, hassfest.

## Phase 9 — Live testing on HA and phones (section 9 step 6)

- [ ] **T9.1 — Install on live HA**
  - Install via HACS custom repository (or dev copy) on HA 2026.12.3; add integration; pick parents; create a test child user and link.
- [ ] **T9.2 — Parent dashboard on parent phone**
  - Admin sees dashboard; child user does not see it and its URL refuses.
  - Add child, add chores (each repeat type), approve, reject with reason, adjust, edit settings.
- [ ] **T9.3 — Child page on child Android phone (HA app)**
  - Done flow, pending state, retry after reject, buy minutes, balance/pool updates, "No chores linked" check.
- [ ] **T9.4 — Notifications on phones**
  - Done notification Approve / Approve +2 / Reject actions work; double-parent decision message; screen-zero alert once and re-arm.
- [ ] **T9.5 — Screen-time real-device check**
  - Count from `binary_sensor.<device>_interactive`: screen off/on, pressing Done counts, lock glance counts, multiple screens once, over minutes, midnight reset.
- [ ] **T9.6 — Clean up test data**
  - Remove test child/chores if they were only for testing; keep a short note in README/CHANGELOG.

## Phase 10 — Later (not v1, per section 8.4 / 9.7)

- [ ] **T10.1 — Weekly summary notification to parents** (e.g. Sunday evening) and a simple chart.
- [ ] **T10.2 — Streak bonus**: extra points after N scheduled days in a row; missed day resets.
- [ ] **T10.3 — Chores from HA sensors** (e.g. dishwasher done).
- [ ] **T10.4 — Parent PIN for parent view** (optional, if wanted).
- [ ] **T10.5 — Pocket money** (explicitly not now unless asked later).
- [ ] **T10.6 — Auto-stop / locking the screen at zero** (explicitly not now; parents are only notified).

## Done definition

- All Phase 0–9 tasks ticked; CI green on `main` (black, isort, pytest ≥90% coverage, HACS, hassfest).
- Live checks in Phase 9 passed on the child and parent phones.
- Design and task list updated with any decisions made during the build.
