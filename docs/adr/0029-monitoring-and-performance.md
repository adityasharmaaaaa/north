# 0029 — Monitoring and performance, kept simple

**Status:** accepted (Phase 6, P6.6)

## Context
Phase 6 decision 4: monitoring stays inside the app, with no hosted service. Phase 6 added
background work (reminders every 5 minutes, Google sync every 2, GitHub hourly) that can fail
quietly, so "is everything running?" needs an answer you can see.

## Decision
- **A `system` module at the bottom of the layering** (beside `activity`) with two tables,
  each kept 30 days:
  - `job_runs`: every Celery job goes through `system.track`, which records start, end, ok
    and the job's stats (or its error) and then re-raises a failure for Celery. Recording
    never breaks the job it watches.
  - `error_events`: an unhandled exception now returns a problem+json 500 with code
    `internal_error` (no internals in the body) and records method, path, exception type,
    message, request id and user. It never records request bodies.
- **Health.**
  - `GET /healthz/ready` is public: 200 when the database answers and has pgvector, 503
    otherwise, for a supervisor or uptime check.
  - `GET /system/status` (signed in) and Settings › System check the database (version,
    latency), pgvector, migrations (database revision vs code head), Redis (a 1 s ping), the
    data directory, each job's freshness (warn after three missed intervals, or if nothing
    has ever run) and the age of the newest `pg_dump` in `BACKUP_DIR` (warn after 36 h).
  - The overall level is the worst check.
- **Performance, measured first.**
  - `tests/test_query_counts.py` loads the dashboard, task list, calendar feed, goal list
    and detail, project detail, briefing and notes with a little data and with four times
    more. The query count must not grow (no N+1) and must stay within a per-endpoint
    budget. None grew.
  - `make bench` times the same endpoints in-process on the seeded demo account (p50 / p95,
    15 runs, local Postgres):

    | Endpoint | p50 | p95 | Queries |
    |---|---|---|---|
    | /dashboard/today | 37 ms | 55 ms | 74 |
    | /insights/daily | 34 ms | 38 ms | 75 |
    | /analytics | 15 ms | 17 ms | 25 |
    | /search | 8 ms | 10 ms | 8 |
    | /tasks | 8 ms | 9 ms | 9 |
    | /calendar/feed | 7 ms | 8 ms | 9 |
    | /goals | 5 ms | 8 ms | 8 |
    | /notes | 4 ms | 5 ms | 4 |

  - The dashboard and briefing make many small queries, one per widget's read model, but
    the count is flat in data size and the time is well under a frame budget for one
    person. Merging them would couple modules (ADR 0001) for no felt gain, so they stay.
    The budget catches a regression.
  - GZip (≥ 1 KB) compresses the larger JSON. Starlette excludes `text/event-stream`, so the
    assistant still streams.

## Consequences
- A supervisor can restart the API on a failing `/healthz/ready`. Alerting on a warn is left
  to you opening Settings › System. The bell could carry it later if it proves useful.
- The job freshness check expects the worker's beat schedule; without a worker, the page
  says so instead of failing.
