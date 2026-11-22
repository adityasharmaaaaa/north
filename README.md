# Command Center — Personal OS

A personal operating system: goals, tasks and calendar in one place, built so later phases
(an AI goal planner, learning, focus, fitness, finance…) can plug into the same model.

**Status:** Phase 1 (Core Foundation) — authentication, database, design system, dashboard,
goals, tasks and calendar. See [`docs/PLAN.md`](docs/PLAN.md) and [`docs/SPEC.md`](docs/SPEC.md).

## Quick start

Requirements: Python 3.13 + [uv](https://docs.astral.sh/uv/), Node 24, PostgreSQL 18.

```bash
make install                 # uv sync + npm ci
createdb command_center && createdb command_center_test
make migrate                 # alembic upgrade head
make seed                    # optional demo data: demo@example.com / demo-password-123
make dev                     # API on :8000, web on http://localhost:3000
make redis && make worker    # optional: background re-planning (Celery + Redis in Docker)
```

Or everything in Docker: `make up` (Postgres 18 with pgvector, API, web on :3000).

The first visit to `/login` offers "Create the account". Set `ALLOW_SIGNUP=false` once your
account exists.

## Commands

| | |
|---|---|
| `make test` | backend pytest (real Postgres) + frontend Vitest |
| `make e2e` | Playwright: the Phase 1 journey + accessibility audit (own DB `command_center_e2e`) |
| `make lint` | ruff, mypy (strict), import-linter, `alembic check`; eslint, tsc, prettier |
| `make revision m="…"` | new Alembic migration (every schema change needs one) |
| `make gen-client` | regenerate the typed frontend API client from FastAPI's OpenAPI |
| `make backup` | `pg_dump` with rotation into `./backups` (see [operations](docs/operations.md)) |

## Architecture

```
Browser ──► Next.js (App Router)  ── /api/* rewrite ──►  FastAPI modular monolith ──► PostgreSQL
            UI, TanStack Query                          modules/{auth,users,goals,tasks,
            typed openapi-fetch client                    calendar,sessions,dashboard,activity}
```

- **Same origin.** The browser only talks to Next.js; `/api/*` is proxied to FastAPI. Auth is an
  httpOnly session cookie (no tokens in JS), plus `X-Requested-With` + Origin checks against CSRF.
- **One source of truth.** Tasks own due dates and status; calendar events own *planned* time;
  work sessions own *actual* time. A work block shows its task's title through a join, so
  renaming a task renames every block. Progress and health are computed on read, never stored.
- **Time zones.** Everything is stored in UTC; "today", due dates, availability and recurrence
  are evaluated in the user's IANA timezone (default `Asia/Kolkata`). Recurring events expand on
  read with DST-safe wall-clock times.
- **Audit log.** Every write to goals, milestones, tasks, events and sessions records who did it
  (`user` / `ai` / `system`) and what changed — shown as History on detail views.

Key decisions are recorded in [`docs/adr/`](docs/adr).

## Layout

```
backend/   FastAPI app (app/modules/*), Alembic migrations, pytest suite, scripts (seed, OpenAPI)
frontend/  Next.js app (src/app routes, src/features/*, src/components/ui design system), Vitest, Playwright
scripts/   backup.sh / restore.sh
docs/      SPEC, PLAN, ADRs, operations
```
