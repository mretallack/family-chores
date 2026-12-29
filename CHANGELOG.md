# Changelog

## 0.2.1 (2026-12-29)

- Added the version to the panel script URL (`panel.js?v=0.2.1`) so Home Assistant and the browser load the new page script after each update instead of a cached old copy.
- Version bumped to 0.2.1.

## 0.2.0 (2026-12-29)

Feedback round 1 from live use.

- **Template (ad hoc) chores.** New `template` repeat type for chores like "Take the dog out": always shown, no schedule, no due date, no end date, never late or missed. Children get an **I have done this** button. One Done can wait at a time; after a parent approves or rejects it the child can press again the same day with no limit, and every approval pays points. The child card stays and shows **Done N today**. The parent Today tab shows waiting or **N approved today**, and reports count template approvals and points but never missed. Saving a chore as a template clears due date, due time, early bonus and hide when late; changing back starts them empty.
- **Non-admin parent users.** Any HA user who is not a linked child can be a parent (admin or non-admin); admins are ticked by default at install. A user cannot be both parent and linked child. At least one parent is required and removing the last one is refused. System users are hidden from the parent and child pickers. The parent panel is now open to non-admin users, with every parent data request and action checked on the server; a non-parent sees **Parents only**.
- **Page header.** Both child and parent pages have a top bar with the page title, a **Back** button (`history.back()`, falling back to `/`) and a **Home** button to `/`.
- Scheduled chores keep their rule: one Done per day waiting or approved, retrying only after a reject.
- Fixed the time-dependent midnight screen test so the nightly CI run is stable.
- Version bumped to 0.2.0.

## 0.1.0 (unreleased)

First version.

- Home Assistant custom integration `family_chores`: config flow for parent admin users, HA `Store` persistence at `.storage/family_chores`, per-child sensors (points, pending count, screen minutes left, screen minutes used today).
- Child panel (`/family-chores`) for the logged-in non-admin HA user: own chores, big Done buttons, early bonus and due text, waiting/approved/rejected history, points ledger, screen-time usage and credits, Buy 10/20/30 minute packs. Unlinked users see a short message.
- Separate admin-only parent dashboard (`/family-chores-parents`) with Waiting, Children, Today, Chores, History, Adjust, Reports and Settings tabs.
- WebSocket API with server-side permission checks and live push updates to open child and parent pages.
- Parent and child services for automations, with the no-user automation rule and child-user refusals.
- Parent notifications through every ticked `mobile_app` notify device: Done alerts with Approve / Approve +N / Reject actions, and screen-time-zero alerts with re-arm rules.
- Screen-time tracking from linked on/off entities: once per child across multiple screens, restart-safe open sessions, midnight split, over minutes after zero.
- Reports: this week, last week, this month or two dates; summary, day by day, by chore and history.
- Events: `family_chores_submitted`, `family_chores_approved`, `family_chores_rejected`, `family_chores_screen_time_zero`.
- Tests: pytest-homeassistant-custom-component suite with 90%+ coverage; CI workflow adapted from ukfuelfinder-ha (black, isort, pytest coverage gate, HACS validation, hassfest).
