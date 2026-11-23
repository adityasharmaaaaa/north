# Personal OS
Full spec: docs/SPEC.md (read only the section relevant to the current task)

## Stack
Next.js + TypeScript + Tailwind | FastAPI + Pydantic + SQLAlchemy | PostgreSQL | Redis + Celery

## Rules
- Modular monolith. One module per domain under backend/app/modules/
- Single source of truth: tasks, goals and calendar sessions are never duplicated
- AI never makes consequential changes without a preview + user approval
- Scheduling is deterministic code (OR-Tools); the LLM only proposes, validators decide
- All schedule logic uses the user's timezone (Asia/Kolkata default)
- Every feature ships with tests. Run `pytest` and `npm test` before saying done
- Alembic migration for every schema change. No secrets in frontend code

## Commands (see Makefile)
- `make dev` — API :8000 + web :3000 (local Postgres `command_center`, needs the pgvector extension); `make seed` for demo data, `make reindex` to rebuild the search index
- `make redis` + `make worker` — Celery worker + beat for background re-planning (optional for dev)
- `make test` — `pytest` (real Postgres `command_center_test`) + `npm test` (Vitest)
- `make e2e` — Playwright journey + axe a11y audit (own DB `command_center_e2e`, ports 8010/3010; stop `next dev` first, Next allows one dev server per project)
- `make lint` — ruff, mypy strict, import-linter, `alembic check`; eslint, tsc, prettier
- `make revision m="..."` — new migration; `make gen-client` after any API change (CI fails if the client is stale)

## Conventions
- Cross-module data flows upward through hooks (`goals.stats_hooks`, `tasks.session_hooks`) registered in `main.create_app` — never import a higher module (docs/adr/0001)
- Errors: raise `app.core.errors` subclasses with a stable `code`; the UI switches on it
- Every write records an `activity_log` row with its actor
- Frontend: features in `src/features/*`, primitives in `src/components/ui`, colours only via tokens in `globals.css`; render dates with `src/lib/time.ts` in the user's timezone

## Current phase
Phase 2 done (docs/PLAN.md, "Phase 2"): planner + proposals, GoalPilot AI drafts, natural-language scheduling + what-if, background re-planning (`make redis` + `make worker`). Phase 3 done (docs/PLAN.md, "Phase 3"): P3.1 focus timer, P3.2 Learning OS core, P3.3 spaced repetition (`/learning/review`), P3.4 habits (`/habits`) and P3.5 analytics (`/focus/insights`, `/learning/insights`) done. Phase 4 done (docs/PLAN.md, "Phase 4"): P4.1 projects (`/projects`), P4.2 notes (`/notes`) and journal (`/journal`), P4.3 fitness (`/fitness`) and P4.4 finance (`/finance`). Phase 5 done (docs/PLAN.md, "Phase 5"): P5.1 briefings and reviews (`/reviews`, dashboard "Today's briefing") and P5.2 knowledge index (`/knowledge/search`, attachments on disk under `DATA_DIR`, `make reindex`) done, P5.3 assistant (`/assistant`, Ctrl/⌘ J panel, keyed tools in `assistant/tools.py`) and P5.4 actions (write tools only propose; approval in `assistant/actions.py`) done. Phase 6 done (docs/PLAN.md, "Phase 6"): P6.1 notifications (bell, push, email digest; `make vapid`), P6.2 two-way Google Calendar and P6.3 read-only GitHub (Settings › Integrations; `make encryption-key`), P6.4 command palette (Ctrl/⌘ K), P6.5 `/analytics`, P6.6 monitoring (Settings › System, `/healthz/ready`) and query budgets (`make bench`). All SPEC §25 phases are complete. Built for personal daily use: stay pragmatic
