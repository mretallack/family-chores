# Changelog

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
