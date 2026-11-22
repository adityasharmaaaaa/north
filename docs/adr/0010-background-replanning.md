# 0010 — Background re-planning

**Status:** accepted (Phase 2, P2.4)

## Context
Plans go stale on their own: sessions are missed and never reviewed, and new events or
changed availability windows land on top of planned work. Re-planning had to be asked for.
ADR 0007 still holds: the planner proposes, the user approves, nothing changes silently.

## Decision
- A **Celery** worker with **beat** (Redis as broker; `make redis` + `make worker`, or the
  `worker` service in docker-compose) runs `planner.replan_all` every
  `REPLAN_INTERVAL_MINUTES` (default 30). The task is a thin wrapper around an ordinary async
  service, `planner.replan.run_all`, which checks each user in its own transaction, so one
  failure doesn't stop the rest. Each run gets its own `NullPool` engine because every Celery
  task runs in a fresh event loop.
- **Triggers:** *missed*, meaning planned sessions on open tasks whose block ended more than
  30 minutes ago (a grace period to review them by hand); and *conflicts*, meaning upcoming,
  non-fixed planned sessions in the next 14 days that now overlap a busy event or fall outside
  the availability windows. Planned blocks don't count against each other, and no buffer is
  applied when detecting. Only real clashes count.
- **Output** is a normal pending proposal (`request.kind = "auto"`, recorded with actor
  `system`): `mark_missed` items plus re-planned time for the affected tasks only, and `move`
  items that keep clashing sessions near their old start. One engine run, same validators and
  approval path as every other proposal. It never schedules unrelated open work.
- **It stays out of the way.** It never supersedes a pending proposal the user made (result
  `user_reviewing`). It never proposes the same set of problems twice: a fingerprint of the
  trigger set is stored on the proposal, so a rejected automatic plan stays rejected until
  something changes (`already_proposed`). New trouble replaces an older automatic plan.
- `POST /planner/replan` runs the same check for the current user ("Check for missed
  sessions" on the planner page), so the feature is usable without a worker running.
- The dashboard read model gains `pending_plan` (any pending proposal, flagged `automatic`),
  shown as a banner linking to the planner.

## Consequences
- No schema change: the origin and fingerprint live in the proposal's `request` JSON.
- Redis becomes a runtime dependency only for the worker; the API and tests don't need it.
  The in-memory login rate limiter can move to Redis later if the API ever runs multi-process.
- Without availability windows, conflicts aren't checked (there would be nowhere to move to).
