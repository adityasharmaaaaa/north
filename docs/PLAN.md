# Personal OS — Phase 1 Plan

Status: Phase 1 implemented (checklist in §8) · Scope: Phase 1 (Core Foundation) from SPEC §25 · Spec: docs/SPEC.md

Phase 1 delivers: authentication, database, design system + app shell, main dashboard, tasks, calendar, goals.
It also lays down the Goal → Milestone → Task → Session → CalendarEvent model that every later phase builds on.

---

## 1. Architecture overview

```
 Browser
   │  (same origin: https://app.local)
   ▼
 Next.js (App Router, TS, Tailwind)  ── /api/* rewrite ──►  FastAPI (modular monolith)
   • UI, routing, design system                              • modules/{auth,users,goals,tasks,calendar,sessions,dashboard,activity}
   • TanStack Query cache                                    • Pydantic v2 schemas, SQLAlchemy 2.0 (async, asyncpg)
   • typed client generated from OpenAPI                     • Alembic migrations
                                                                  │
                                                                  ▼
                                                     PostgreSQL 18 (pgvector image; extension enabled in Phase 5)
 Phase 2+: Redis + Celery workers (AI decomposition, rescheduling, missed-session sweeps), OR-Tools scheduler module
```

**Principles**
- **Modular monolith.** One Python package per domain under `backend/app/modules/`. Each module exposes a public `service.py`; other modules may import only that (never another module's `models`/`repository`). Enforced in CI with `import-linter`.
- **Module dependency graph (acyclic):** `goals` ← `tasks` ← `sessions` → `calendar`; `dashboard` reads from all of them; `activity` is called by everyone; `auth`/`users` sit beneath everything.
- **Thin routers, fat services.** Routers handle HTTP and auth only. Services own invariants and transactions. Repositories own queries. Every write goes through a service so invariants have one home.
- **Same-origin API.** Next.js rewrites `/api/*` to FastAPI, which makes auth cookies first-party and removes CORS. No secrets reach the frontend. The browser only ever holds an httpOnly session cookie.
- **Time.** Every instant is stored as `timestamptz` (UTC). Each user has an IANA `timezone` (default `Asia/Kolkata`). Anything with a "day" in it (today, due today, recurrence, availability) is computed in the user's timezone on the server.
- **Errors.** RFC 9457 `application/problem+json` everywhere, with a stable `code` field the UI can switch on.
- **Auditability.** Every create, update or delete on goals, milestones, tasks, events and sessions writes an `activity_log` row tagged with its actor (`user` | `ai` | `system`). Phase 2's "AI never silently changes" guarantee builds on this.

**Stack (pin versions to latest stable when scaffolding)**

| Layer | Choice |
|---|---|
| Frontend | Next.js (App Router), React, TypeScript strict, Tailwind, shadcn/ui (Radix), next-themes, TanStack Query, react-hook-form + zod, FullCalendar (MIT plugins: daygrid, timegrid, list, interaction, luxon tz), dnd-kit (kanban), date-fns + @date-fns/tz |
| API client | `openapi-typescript` + `openapi-fetch`, generated from FastAPI's OpenAPI and committed |
| Backend | Python 3.13+, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2.0 async, asyncpg, Alembic, argon2-cffi, python-dateutil (RRULE), structlog; uv for packaging |
| DB | PostgreSQL 18 (`pgvector/pgvector:pg18` image), UUIDv7 primary keys (`uuidv7()`), `citext` |
| Quality | ruff, mypy (strict on `app/`), import-linter; eslint, `tsc --noEmit` |
| Tests | pytest + pytest-asyncio + httpx against a real Postgres (each test runs in a transaction that is rolled back); Vitest + Testing Library; Playwright e2e |
| Infra | docker-compose (db, api, web), GitHub Actions CI, nightly `pg_dump` backup script |

---

## 2. Folder structure

```
command-center/
├── CLAUDE.md                     # move docs/CLAUDE.md here (root is auto-loaded) + add commands
├── docker-compose.yml            # db, api, web (redis/worker added in Phase 2)
├── Makefile                      # make dev | test | lint | migrate | gen-client | backup
├── .github/workflows/ci.yml
├── docs/  SPEC.md  PLAN.md  adr/ (one file per notable decision)
├── backend/
│   ├── pyproject.toml  alembic.ini
│   ├── migrations/versions/
│   ├── app/
│   │   ├── main.py               # app factory, router mounting, middleware
│   │   ├── core/                 # config, db (engine/session), security, errors, logging, time (tz helpers), ids
│   │   ├── shared/               # enums, base model mixins (timestamps, soft delete), pagination, problem types
│   │   └── modules/
│   │       ├── auth/             # router.py schemas.py models.py service.py repository.py deps.py
│   │       ├── users/            # profile, settings, availability windows, areas, tags
│   │       ├── goals/            # goals, milestones, goal deps, progress + health
│   │       ├── tasks/            # tasks, subtasks, deps, tags link, recurrence
│   │       ├── calendar/         # events, recurrence expansion, free-time computation
│   │       ├── sessions/         # work sessions: binds task ↔ calendar event; planned vs actual
│   │       ├── dashboard/        # read-only aggregation ("today")
│   │       └── activity/         # activity_log writer + reader
│   └── tests/  (mirrors modules/; conftest with db + client + user fixtures; factories/)
└── frontend/
    ├── package.json  next.config.ts (rewrites /api → api:8000)  tailwind config
    ├── src/
    │   ├── app/
    │   │   ├── (auth)/login/
    │   │   └── (app)/layout.tsx  dashboard/  goals/[id]/  tasks/  calendar/  settings/
    │   ├── components/ui/        # design-system primitives (shadcn-based, tokenised)
    │   ├── components/shell/     # sidebar, topbar, theme toggle, quick-add
    │   ├── features/{goals,tasks,calendar,dashboard}/   # feature components + query hooks
    │   ├── lib/api/              # generated schema.d.ts + client + query keys
    │   └── styles/tokens.css     # CSS variables for light/dark
    └── tests/ (vitest) · e2e/ (playwright)
```

---

## 3. Shared domain model: Goal → Milestone → Task → Session → CalendarEvent

```
Goal ──< Milestone ──< Task ──< WorkSession ──1:1── CalendarEvent(kind=work_block)
  │  └── (Task may link to Goal directly, without a Milestone)
  ├── parent_goal (supporting-goal tree)       Task ──< Task (subtasks)
  └── goal_dependencies (m:n)                  Task ──< task_dependencies (m:n)
CalendarEvent(kind=event) stands alone: fixed commitments, personal events, etc.
```

| Entity | Meaning | Owns (single source of truth) |
|---|---|---|
| **Goal** | An outcome with a horizon (life, annual, quarterly, monthly, weekly, daily), a deadline and completion criteria. Goals nest (supporting goals) and can depend on each other. | target date, priority, progress mode, metric values |
| **Milestone** | An ordered checkpoint inside one goal. | ordering, target date |
| **Task** | A unit of work to do. It is the **only** record of to-do work anywhere in the app. | title, status, priority, **due date**, estimate, difficulty/energy, dependencies |
| **WorkSession** | One attempt to work on a task: planned (with a calendar slot) or logged after the fact. | **actual** start/end/minutes, outcome status, notes |
| **CalendarEvent** | A block of time on the calendar. A `work_block` belongs to exactly one session; an `event` is anything else (class, meeting, gym, dinner). | **planned** start/end, recurrence, fixed vs flexible, busy/free |

### Invariants (enforced in services and covered by tests; DB-backed where noted)
1. **No copied fields.** A `work_block` event has `title = NULL` (DB check), and the UI shows the task's title through the session join. Renaming a task updates every calendar block automatically.
2. **Planned vs actual.** Planned time for a task is the sum of its sessions' event durations. Actual time is the sum of `work_sessions.actual_minutes`. Neither is stored on `tasks`.
3. **Deadlines are not events.** `tasks.due_at` appears on the calendar as a virtual item in the feed and is never written into `calendar_events`.
4. **Linkage consistency.** If a task has a `milestone_id`, its `goal_id` must equal that milestone's goal. This is enforced by a composite FK `(milestone_id, goal_id) → milestones(id, goal_id)`.
5. **Progress is computed, never stored** (see §3.1). A completed milestone therefore shows up in goal progress immediately.
6. **Fixed means fixed.** Nothing in the system moves a `flexibility = fixed` event. Phase 2's scheduler may only *propose* moves to `flexible` blocks, and the user approves them.
7. **Work blocks don't recur.** In Phase 1 a `work_block` is always a single concrete instance (DB check). Recurring study routines arrive in Phase 2 as scheduler-materialized blocks. This keeps session ↔ occurrence mapping 1:1.
8. **Completing a task** sets `completed_at` and offers to cancel its future `planned` sessions; the UI confirms, then those sessions and events are deleted. Completed and missed sessions stay as history.
9. **Deleting** a goal, milestone, task or event is a soft delete (`deleted_at`). Deleting a task also deletes its future planned sessions and their blocks, but keeps past sessions. Every repository filters out `deleted_at IS NOT NULL` by default.
10. **Cycles are rejected:** `parent_goal_id` chains, `goal_dependencies` and `task_dependencies` are checked with a recursive CTE before insert.
11. **Sessions needing review.** A `planned` session whose block has already ended is shown as "needs review" (computed in Phase 1). Phase 2 adds a Celery sweep that marks it `missed` and notifies GoalPilot.

### 3.1 Progress and health (Phase 1 rules, deterministic)
- **Task weight** = `estimated_minutes`, falling back to `user_settings.default_task_minutes` (30). Only top-level tasks count, and `archived` tasks are excluded.
- **Milestone progress** = Σ weight(completed) / Σ weight(all counted).
- **Goal progress** depends on `progress_mode`:
  - `tasks`: computed over all tasks linked directly or through milestones; a goal with child goals blends in the mean of its children.
  - `manual`: `manual_progress`.
  - `metric`: `(current − start) / (target − start)`, clamped to 0–1. This covers savings and running goals.
- **Health** (only when `target_date` is set): `expected = elapsed / total` over `[start_date, target_date]`.
  - `on_track` when progress ≥ expected − 10 pp.
  - `at_risk` when it is up to 25 pp behind.
  - `off_track` when it is further behind or the target date has passed.
  - This is a naive linear heuristic, labeled as such in the UI. Phase 2 replaces it with a feasibility check against free time.

---

## 4. Database schema (Phase 1)

Conventions:
- PK `id uuid DEFAULT uuidv7()`.
- Every user-owned table has `user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE` plus an index starting with `user_id`.
- `created_at` / `updated_at` are `timestamptz NOT NULL DEFAULT now()`.
- Postgres enums are created through Alembic.
- Soft-deletable tables carry `deleted_at timestamptz NULL`.

### 4.1 ER diagram

```mermaid
erDiagram
  users ||--o{ auth_sessions : has
  users ||--|| user_settings : has
  users ||--o{ availability_windows : defines
  users ||--o{ areas : defines
  users ||--o{ tags : defines
  users ||--o{ goals : owns
  goals ||--o{ goals : "parent_goal_id"
  goals ||--o{ goal_dependencies : "goal_id"
  goals ||--o{ goal_dependencies : "depends_on_goal_id"
  goals ||--o{ milestones : contains
  goals ||--o{ tasks : "goal_id"
  milestones ||--o{ tasks : "milestone_id"
  tasks ||--o{ tasks : "parent_task_id (subtasks)"
  tasks ||--o{ task_dependencies : "task_id"
  tasks ||--o{ task_dependencies : "depends_on_task_id"
  tasks ||--o{ task_tags : tagged
  tags ||--o{ task_tags : tags
  tasks ||--o{ work_sessions : "worked in"
  work_sessions |o--o| calendar_events : "planned slot (1:1)"
  calendar_events ||--o{ calendar_events : "recurrence_parent_id (exceptions)"
  areas ||--o{ goals : categorises
  areas ||--o{ tasks : categorises
  areas ||--o{ calendar_events : categorises
  users ||--o{ activity_log : "audit"
```

### 4.2 Tables

**users**: `email citext UNIQUE`, `password_hash text`, `display_name text`, `timezone text NOT NULL DEFAULT 'Asia/Kolkata'`, `last_login_at`.

**auth_sessions**: `user_id`, `token_hash bytea UNIQUE` (SHA-256 of an opaque random token), `expires_at`, `last_seen_at`, `revoked_at NULL`, `user_agent text`, `ip inet`.

**user_settings** (PK = `user_id`):
- `theme enum(system,light,dark)`, `week_starts_on smallint`, `default_task_minutes int DEFAULT 30`
- Scheduler preferences stored now, used in Phase 2: `daily_work_limit_minutes`, `weekly_work_limit_minutes`, `min_break_minutes`, `buffer_minutes`
- `dashboard_layout jsonb`

**availability_windows**: `weekday smallint CHECK 0–6`, `start_time time`, `end_time time CHECK (end_time > start_time)`, `purpose enum(deep_work,study,general)`. These are local wall-clock times in the user's timezone. A weekday with no windows is a rest day.

**areas**: life areas such as Mathematics, Programming or Fitness, used for categorisation and time-allocation analytics.
- Columns: `name`, `color`, `icon`, `sort_order`, `archived_at`
- `UNIQUE (user_id, lower(name))`

**tags**: `name`, `UNIQUE (user_id, lower(name))`.

**goals**:
- Links: `parent_goal_id → goals NULL`, `area_id → areas NULL`
- Text: `title`, `description`, `completion_criteria text`
- `horizon enum(life,annual,quarterly,monthly,weekly,daily)`
- `status enum(draft,active,paused,completed,abandoned)`, `priority enum(critical,high,medium,low)`
- Dates: `start_date date`, `target_date date NULL`
- Progress: `progress_mode enum(tasks,manual,metric)`, `manual_progress numeric(5,4) NULL`, `metric_unit`, `metric_start`, `metric_target`, `metric_current numeric NULL`
- `source enum(user,ai,import)`, `completed_at`, `deleted_at`
- Checks: `parent_goal_id <> id`; metric fields are required when `progress_mode = 'metric'`
- Index: `(user_id, status)`

**goal_dependencies**: `goal_id`, `depends_on_goal_id`, `PK(goal_id, depends_on_goal_id)`, `CHECK (goal_id <> depends_on_goal_id)`.

**milestones**:
- `goal_id → goals ON DELETE CASCADE`, `title`, `description`, `completion_criteria`
- `sort_order int`, `target_date date NULL`, `status enum(pending,in_progress,completed,skipped)`
- `source`, `completed_at`, `deleted_at`
- `UNIQUE (id, goal_id)`, which the composite FK from tasks needs

**tasks**:
- Links: `goal_id → goals NULL`, `milestone_id NULL` with `FOREIGN KEY (milestone_id, goal_id) → milestones(id, goal_id)`, `parent_task_id → tasks NULL`, `area_id NULL`
- Text: `title`, `description text` (markdown)
- `status enum(backlog,todo,in_progress,blocked,completed,archived)`, `priority enum(critical,high,medium,low)`, `blocked_reason NULL`
- Due date: `due_at timestamptz NULL`, `due_all_day bool`
- Effort: `estimated_minutes int NULL`, `difficulty smallint NULL CHECK 1–5`, `energy enum(low,medium,high) NULL`
- `sort_key text` (fractional index for kanban and list order within a status)
- Recurrence: `recurrence_rule text NULL` (RRULE; the next instance is created on completion), `recurrence_parent_id → tasks NULL`
- `source`, `completed_at`, `deleted_at`
- Checks: `(status = 'completed') = (completed_at IS NOT NULL)`; `parent_task_id <> id`
- Indexes: `(user_id, status, sort_key)`, `(user_id, due_at)`, `goal_id`, `milestone_id`, `parent_task_id`

**task_dependencies**: `task_id`, `depends_on_task_id`, `PK`, `CHECK (task_id <> depends_on_task_id)`.

**task_tags**: `task_id`, `tag_id`, `PK`.

**calendar_events**:
- `kind enum(event,work_block)`, `title text NULL`, `description`, `location`, `area_id NULL`, `color NULL`
- Scheduling: `flexibility enum(fixed,flexible)`, `busy bool DEFAULT true`
- Time:
  - `all_day bool`
  - `start_at` / `end_at timestamptz` for timed events
  - `start_date` / `end_date date` for all-day events
  - `timezone text` (IANA; anchors recurrence expansion)
- Recurrence:
  - `recurrence_rule text NULL` (RRULE)
  - `recurrence_until timestamptz NULL` (denormalized so range queries can use it)
  - `recurrence_parent_id → calendar_events NULL` and `original_start_at timestamptz NULL`, which together mark an *exception instance*
  - `is_cancelled bool DEFAULT false`
- `source enum(user,goalpilot,import)`, `deleted_at`
- Checks:
  - Exactly one time representation is set, matching `all_day`.
  - End is after start.
  - `kind = 'work_block'` ⇒ `title IS NULL AND recurrence_rule IS NULL AND all_day = false`.
  - `kind = 'event'` ⇒ `title IS NOT NULL`.
  - Exception rows set both `recurrence_parent_id` and `original_start_at`.
- `UNIQUE (recurrence_parent_id, original_start_at)`
- Indexes: `(user_id, start_at)` and `(user_id, recurrence_rule IS NOT NULL)` for expansion
- Phase 6 adds `external_provider`, `external_id`, `etag` for Google sync.

**work_sessions**:
- Links: `task_id → tasks NULL` (NULL means an ad-hoc focus session, used from Phase 3), `calendar_event_id → calendar_events UNIQUE NULL` (NULL means logged after the fact with no planned slot)
- `status enum(planned,in_progress,completed,partial,missed,skipped)`
- Actual time: `actual_start_at`, `actual_end_at`, `actual_minutes int NULL`
- `notes text`, `source`
- Checks: `status IN ('completed','partial') ⇒ actual_minutes IS NOT NULL`; `status = 'planned' ⇒ actual_* IS NULL`
- Indexes: `task_id`, `(user_id, actual_start_at)`
- Phase 3 adds `focus_rating`, `distractions`, `difficulty`, `productivity`.

**activity_log**:
- `id bigint identity`, `user_id`
- `entity_type text`, `entity_id uuid`
- `action enum(created,updated,status_changed,deleted,restored)`, `actor enum(user,ai,system)`
- `changes jsonb` (field → [old, new]), `created_at`
- Index: `(user_id, entity_type, entity_id, created_at DESC)`

### 4.3 Recurrence model (calendar)
- A recurring series is one row with a `recurrence_rule`. Occurrences are expanded **on read** for the requested window, in the event's `timezone` (python-dateutil), and returned with a stable `occurrence_id = {event_id}:{original_start_iso}`.
- Editing with "this occurrence" inserts or updates an exception row (`recurrence_parent_id` + `original_start_at`). Deleting with "this occurrence" sets `is_cancelled = true` on that exception row.
- "This and following" truncates the parent's RRULE with `UNTIL` and clones a new series. "All" edits the parent.

### 4.4 Later-phase tables (not created in Phase 1; listed so the Phase 1 schema leaves room for them)
- Phase 2: `schedule_proposals` and `schedule_proposal_items` (diffs: create, move or cancel a block, each with a reason), `ai_runs`
- Phase 3: `subjects`, `topics`, `topic_prerequisites`, `review_items`; plus `tasks.topic_id`
- Phase 4: `projects` with `tasks.project_id` and `goals.project_id`; fitness, finance, notes and journal tables
- Phase 5: `documents` and `embeddings` (pgvector), `assistant_conversations`
- Phase 6: `integrations`, `notification_prefs`, `notifications`, `reminders`

---

## 5. API surface — Phase 1

All routes sit under `/api/v1`, use JSON, and are authenticated by cookie unless marked public.
- List endpoints use cursor pagination (`?cursor=&limit=`).
- PATCH is a partial update.
- Errors are `problem+json`.
- Mutating requests must carry the `X-Requested-With` header and pass an Origin check (CSRF defence on top of `SameSite=Lax`).

**System**
- `GET /healthz` (public)

**Auth**
- `POST /auth/register`: public, and only enabled while `ALLOW_SIGNUP=true` (meant for first-user bootstrap)
- `POST /auth/login`: sets the httpOnly `Secure` `SameSite=Lax` cookie; rate-limited per IP+email
- `POST /auth/logout`
- `GET /auth/me`

**Me / settings**
- `GET` / `PATCH /me` (display name, timezone)
- `GET` / `PATCH /me/settings`
- `GET` / `PUT /me/availability` (replaces the whole weekly set atomically)
- `GET` / `POST /areas`, `PATCH` / `DELETE /areas/{id}`
- `GET` / `POST /tags`, `DELETE /tags/{id}`

**Goals and milestones**
- `GET /goals?status=&horizon=&parent_id=&area_id=`: each item includes computed `progress` and `health`
- `POST /goals`
- `GET /goals/{id}`: includes milestones, child goals, dependencies, task counts and planned vs actual minutes
- `PATCH /goals/{id}`, `DELETE /goals/{id}`
- `POST /goals/{id}/dependencies` `{depends_on_goal_id}`, `DELETE /goals/{id}/dependencies/{dep_id}`
- `POST /goals/{id}/milestones`, `PATCH /milestones/{id}`, `DELETE /milestones/{id}`
- `PUT /goals/{id}/milestones/order` `{ids: [...]}`

**Tasks**
- `GET /tasks?status=&priority=&goal_id=&milestone_id=&area_id=&tag=&parent_id=&due_from=&due_to=&overdue=&q=&include_completed=`
- `POST /tasks`, `GET /tasks/{id}` (includes subtasks, dependencies, sessions, planned/actual minutes)
- `PATCH /tasks/{id}`: a status change goes through the service. Completing accepts `cancel_future_sessions: bool` and creates the next recurring instance when there is one.
- `DELETE /tasks/{id}`
- `POST /tasks/{id}/move` `{status, before_id?, after_id?}` for kanban and list reordering
- `POST /tasks/{id}/dependencies`, `DELETE /tasks/{id}/dependencies/{dep_id}`
- `GET /tasks/history?from=&to=` (completed task history)

**Calendar**
- `GET /calendar/feed?start=&end=`: **one feed** for every calendar view. It returns expanded events, work blocks (with task title, status and goal), and task due items marked `virtual: true`.
- `POST /calendar/events`, `GET /calendar/events/{id}`
- `PATCH /calendar/events/{id}?scope=this|following|all&occurrence_start=`: drag and drop also uses this; moving a fixed event requires `confirm_fixed: true`
- `DELETE /calendar/events/{id}?scope=…&occurrence_start=`
- `GET /calendar/free-time?start=&end=`: availability windows minus busy events, as slots. This is a pure function that the Phase 2 scheduler reuses.

**Work sessions**
- `POST /tasks/{id}/sessions` `{start_at, end_at}`: schedules a task by creating the session and its work block in one transaction
- `POST /tasks/{id}/sessions/log` `{actual_start_at, actual_end_at | actual_minutes, notes}`: records time after the fact, with no calendar block
- `GET /sessions?start=&end=&task_id=&status=&needs_review=`
- `PATCH /sessions/{id}` (status, actual times, notes)
- `DELETE /sessions/{id}`: also deletes its block; only allowed while status is `planned`

**Dashboard**
- `GET /dashboard/today`: computed in the user's timezone. Returns:
  - Greeting data and daily progress (completed / total tasks due or scheduled today)
  - Today's agenda, overdue tasks, and upcoming deadlines (next 7 days)
  - Free minutes left today and focused minutes today (completed sessions)
  - Active goals with progress and health
  - Sessions needing review
- `GET` / `PUT /dashboard/layout` (widget visibility and order)

**Activity**
- `GET /activity?entity_type=&entity_id=&cursor=`

Not in Phase 1 (by SPEC phase): global search and the command palette (P6), AI endpoints (P2/P5), reminders and notifications (P6). Phase 1 quick actions open local forms for task, goal and event.

---

## 6. Frontend (Phase 1 scope)
- **Shell**: persistent sidebar listing all 13 sections. Sections not yet built are shown disabled with a "Phase N" badge rather than as fake pages. The shell also has a top bar (date, quick-add menu, theme toggle, user menu), a mobile drawer, and light/dark/system themes driven by CSS-variable tokens.
- **Design system**: tokens (color, spacing, radius, type scale) plus primitives (Button, Input, Select, Dialog, Sheet, Popover, DatePicker, Badge, Card, Tabs, Toast, EmptyState, Skeleton), with focus-visible styles and keyboard support from Radix.
- **Goals**: a list grouped by horizon, a detail page (milestones with reorder, linked tasks, child goals, progress/health, planned vs actual), and create/edit sheets.
- **Tasks**: a list view with filters, a kanban board (dnd-kit, using `/move`), a detail sheet (subtasks, dependencies, tags, sessions), and completed history.
- **Calendar**: FullCalendar day, week, month and list (agenda) views in the user's timezone.
  - Drag or resize events and blocks.
  - Drag a task from a side panel onto the grid to create a session.
  - Fixed events look distinct, and dragging one asks for confirmation.
  - Free-time shading comes from `/calendar/free-time`.
  - A dialog asks for the edit scope on recurring events.
- **Dashboard**: widgets built only from real Phase 1 data. Habits, workouts, learning hours and the AI briefing appear in later phases.
- **Settings**: profile and timezone, theme, availability editor, limits, areas and tags.

---

## 7. Risks and mitigations

| # | Risk | Mitigation |
|---|---|---|
| 1 | **Scope creep.** The spec covers 13 modules, and Phase 1 could balloon. | Phase 1 is limited to the checklist below. Nav items for later phases are disabled. Anything new goes into a later phase's list. |
| 2 | **Recurrence and timezone bugs** (RRULE expansion, exceptions, "this and following", all-day vs timed, DST in non-IST zones). | Expand recurrences server-side only, with dateutil. All-day events use date columns. A test matrix covers IST plus a DST zone (America/New_York), property-based tests (hypothesis) check expansion, and exceptions use a unique key. |
| 3 | **Task, session and event drift** breaks the single source of truth. | One service owns each invariant. DB checks cover the work-block title and recurrence rule, and a composite FK covers goal/milestone. Invariant tests and an `activity_log` back this up. |
| 4 | **Phase 2 forces a schema rework.** | Scheduler inputs (flexibility, estimates, dependencies, availability, limits, `source`) are already in the Phase 1 schema, and the proposal tables are designed out in §4.4. |
| 5 | **Cookie auth across Next.js and FastAPI** (CSRF, SSR access to the session). | Same-origin rewrite, `SameSite=Lax` plus header and Origin checks, and server components forward the cookie. Clients never see a JWT. |
| 6 | **Computed progress gets slow** as data grows. | Use single-query SQL aggregates with indexes. Add a materialized rollup only if p95 exceeds 100 ms. |
| 7 | **Module boundaries erode** inside the monolith. | `import-linter` contracts run in CI, and modules talk only through `service.py`. |
| 8 | **Data loss** of years of personal data. | Soft deletes, a nightly `pg_dump` with rotation from M0, migrations reviewed and tested downgrade-free on a copy, and a data export endpoint in a later phase. |
| 9 | **Calendar library limits** (theming, mobile drag and drop). | Spike FullCalendar in M6 before building on it. The fallback is a custom time grid for the week view. |
| 10 | **The naive health heuristic misleads.** | Label it as an estimate in the UI. Phase 2 replaces it with a feasibility check against free time. |

---

## 8. Phase 1 milestone checklist

**M0 — Repo foundation**
- [x] Monorepo layout and `docker-compose` (pg18 with pgvector, api, web) with `make dev`, `make test` and `make lint`
- [x] Move `docs/CLAUDE.md` to the root and add the real commands
- [x] CI: ruff, mypy, import-linter, and pytest against a Postgres service; eslint, tsc, vitest; Playwright smoke test
- [x] `/healthz` end to end through the Next rewrite

**M1 — Backend core**
- [x] Settings, async DB session, Alembic baseline, UUIDv7 and timestamp/soft-delete mixins
- [x] problem+json error handling, structlog request logging, time helpers (user-tz "today", day bounds)
- [x] Test harness: transactional fixtures, factories, authenticated client fixture

**M2 — Auth and user settings**
- [x] `users`, `auth_sessions`, `user_settings`, `availability_windows`, `areas`, `tags` and their migrations
- [x] register (flagged) / login / logout / me, argon2, login rate limit, CSRF checks
- [x] Frontend: login page, protected `(app)` layout, settings page (profile, timezone, availability, areas, tags)

**M3 — Design system and app shell**
- [x] Tokens and dark/light/system themes, primitives with Vitest component tests
- [x] Sidebar (13 sections, later phases disabled), top bar, quick-add menu, responsive drawer
- [x] Generated OpenAPI client and TanStack Query setup

**M4 — Goals and milestones**
- [x] Schema, services, cycle checks, progress and health computation (unit-tested formulas)
- [x] API plus the list/detail UI, milestone reordering, goal dependencies, child goals

**M5 — Tasks**
- [x] Schema with the composite FK, subtasks, dependencies (cycle check), tags, `sort_key` ordering, recurrence-on-complete
- [x] API with filters, search (`ILIKE` for now) and history
- [x] List, kanban and detail UI; linking tasks to goals and milestones

**M6 — Calendar**
- [x] FullCalendar spike (theming, timezone, drag and drop on mobile), then decide on it — kept (docs/adr/0005)
- [x] Event schema, recurrence expansion, exceptions and scoped edits (heavily tested)
- [x] `/calendar/feed`, `/calendar/free-time`, fixed-vs-flexible guard
- [x] Day, week, month and agenda views; drag/resize; free-time shading

**M7 — Work sessions (the linking piece)**
- [x] `work_sessions` schema with the 1:1 event link; schedule-a-task and log-time endpoints
- [x] Drag a task onto the calendar; mark sessions completed, partial, missed or skipped; "needs review" list
- [x] Planned vs actual minutes on tasks, milestones and goals; complete-task cancels future sessions (with confirmation)
- [x] Invariant test suite (§3 items 1–11)

**M8 — Dashboard**
- [x] `/dashboard/today` read model in the user's timezone
- [x] Widgets: greeting and progress, today's agenda, overdue, upcoming deadlines, free time, focused time, active goals, needs review
- [x] Widget show/hide and ordering (`dashboard_layout`); quick actions for task, goal and event

**M9 — Hardening and Phase 1 exit**
- [x] Activity history panel on goal, task and event detail
- [x] Playwright e2e: sign in → create goal → milestone → task → schedule on calendar → complete session → see dashboard and goal progress update
- [x] Backup script with documented restore; seed script with realistic demo data
- [x] Lighthouse/a11y pass on the main pages; ADRs written for the key decisions — automated axe-core WCAG 2.1 AA audit of every page (light + dark) in Playwright; ADRs in docs/adr

**Phase 1 exit criteria:** the e2e journey above passes in CI. The invariant tests are green. The app has been used daily for a week without data inconsistencies. *(The first two are automated; the week of daily use is yours to do.)*

---

## 9. Decisions to confirm before M0
1. **Single user per deployment, multi-user-safe schema.** Every row carries `user_id`, and signup is closed after bootstrap.
2. **Cookie sessions issued by FastAPI** (not JWTs, not NextAuth), behind the same-origin proxy.
3. **Planned time on events, actual time on sessions, due dates on tasks** (§3 invariants 1–3).
4. **Work blocks don't recur in Phase 1.** Recurring study routines arrive with the Phase 2 scheduler.
5. **No Redis/Celery in Phase 1.** "Missed" sessions are computed on read until Phase 2.
6. **FullCalendar (MIT plugins)** for the calendar UI, pending the M6 spike.

---

# Phase 2 — Intelligent Planning

Scope trimmed for daily personal use: ship the deterministic planner first, so it is useful
without any API key; the LLM pieces then only *feed* it.

**P2.1 — Deterministic scheduler + proposals (done)**
- [x] `planner` module (layer between `dashboard` and `sessions`); `engine.py` is pure CP-SAT
  (OR-Tools, 1 worker, deterministic budget — same input → same plan). See docs/adr/0007.
- [x] Respects availability windows, busy events (+ `buffer_minutes`), `min_break_minutes`,
  daily/weekly limits (counting work already planned), task dependencies, priorities,
  deadlines (soft, reported as warnings), and spreads big tasks (≤ 2 blocks/task/day).
- [x] `schedule_proposals` + `schedule_proposal_items` (actions: `create`, `mark_missed`).
  Only one proposal is pending; a new plan supersedes it.
- [x] Approve re-validates every block against the calendar *now* and refuses with
  `proposal_stale` rather than double-book; items can be unticked first. Reject/discard.
- [x] Rescheduling v1: unreviewed past sessions become `mark_missed` items and their time is
  re-planned.
- [x] Planner page (`/planner`, also "Plan this goal" on a goal), pytest + Vitest + a11y audit.

**P2.2 — GoalPilot decomposition (done)**
- [x] `ai_runs` table; Claude API client behind a provider interface, key server-side only.
  See docs/adr/0008.
- [x] "I want to master PostgreSQL in 30 days" → structured goal + milestones + estimated
  tasks, shown as an editable draft (`goal_drafts`); nothing is created until approved.
  Model output is normalised by pure code (clamped estimates, valid dates, acyclic deps).
- [x] Approving a draft can immediately ask the planner for a schedule proposal (which still
  needs its own approval); if planning fails the goal is kept and the reason shown.
- [x] `/goals/pilot` page ("Plan with AI" on Goals), pytest + Vitest + a11y audit.

**P2.3 — Natural-language scheduling + what-if (done)**
- [x] Structured schedule changes (`POST /planner/changes`: keep_free, move_sessions,
  add_time, limit_load, finish_earlier) → validators + one engine run → a normal proposal with
  new `move` items. Fixed blocks never move; approval refuses stale moves. See docs/adr/0009.
- [x] Commands ("keep Sundays free", "move today's C++ session to tomorrow") → Claude reads
  them against a keyed context (no ids) → pure normalisation → the structured changes above.
- [x] What-if: `POST /planner/what-if` runs the engine on hypothetical inputs (days off, extra
  weekly work, earlier deadlines) and compares per goal, plus where time goes; never persisted.
- [x] Planner page: "Ask the planner" box, what-if panel (works without AI), moved-session
  items; pytest + Vitest + a11y audit.

**P2.4 — Background re-planning (done)**
- [x] Celery/Redis job that notices missed sessions / changed availability and prepares (not
  applies) a proposal; badge on the dashboard. Celery beat runs `planner.replan_all` every 30
  min; clashes with new events or availability become `move` items; it never overrides a plan
  the user is reviewing and never repeats the same problems. `POST /planner/replan` ("Check
  for missed sessions") runs it on demand. See docs/adr/0010.

---

# Phase 3 — Learning and Productivity

SPEC §7 (Learning OS), §8 (Deep Work), habit tracking and the learning part of §15. Trimmed
for daily personal use: everything works without an API key; AI only drafts things you
approve. Document-grounded features (questions from PDFs, the RAG learning assistant) move
to Phase 5, where `documents` and `embeddings` arrive.

**Order and why:** focus first, because it extends sessions that already exist and you'll use
it every day. Next comes the Learning OS core that everything else hangs off, then spaced
repetition, which needs topics. Habits are independent of the rest. Analytics come last,
once there is data to show.

### Data model additions (all with Alembic migrations)
- `work_sessions` + `focus_rating 1–10`, `distractions int`, `distraction_notes`,
  `difficulty 1–5`, `productivity 1–5`, `work_done text`, `mode` (pomodoro/custom/stopwatch)
  and `topic_id NULL`, used only for ad-hoc study without a task. With a task, the topic comes
  from `tasks.topic_id`, so it is never stored twice. Partial unique index: at most one
  `in_progress` session per user.
- `subjects` (name, colour, area, position, archived) → `topics` (tree via
  `parent_topic_id`, status `not_started/learning/completed`, `confidence 1–5`, `notes`
  markdown, position) → `topic_prerequisites` (DAG, cycle check via `shared/graph.py`) and
  `learning_resources` (book/course/video/article/problem set, url, status, progress).
- `tasks.topic_id NULL`: study work is ordinary tasks, so the planner, calendar and
  dashboard need no changes.
- `review_cards` (topic, prompt, answer, source `user|ai`, FSRS state: due, stability,
  difficulty, reps, lapses) + `card_reviews` (rating 1–4, reviewed_at, elapsed days).
- `topic_revisions` (topic, due_on, done_at, recall 1–5, interval_days): the topic-level
  revision ladder.
- `habits` (name, area, optional goal, schedule: daily, N per week or specific weekdays,
  target count per day, archived) + `habit_logs` (habit, local `day`, count; unique per
  habit and day). Streaks and adherence are computed and never stored.
- `user_settings` + `daily_focus_target_minutes`, `weekly_focus_target_minutes`,
  `pomodoro_work/short_break/long_break_minutes`, `revision_intervals int[]` (default
  1, 3, 7, 14, 30, 60), `desired_retention` (FSRS, default 0.9).

### Module layering (import-linter)
`dashboard → goalpilot → planner → learning | habits → sessions → tasks | calendar → …`
- `learning` owns subjects, topics, resources, cards and revisions. It reads sessions and
  tasks for study time. `tasks` validates `topic_id` through a `tasks.ref_hooks` hook
  registered in `main.create_app` (ADR 0001), so it never imports `learning`.
- Focus lives in `sessions`, which owns the table. The timer is a session state, not a
  new entity.

**P3.1 — Deep Work: focus timer and reflection (done)**
- [x] Start a focus session for a task, a topic or nothing (`POST /sessions/focus`). It is
  stored as `in_progress` with `actual_start_at`, so the timer survives a reload or a
  second tab; stop, pause (sum of segments) and discard.
- [x] Pomodoro (work/short/long cycles), custom countdown and stopwatch modes. Break
  reminders in the page (sound plus the browser Notification API when allowed). System
  notifications come in Phase 6.
- [x] Reflection on stop: focus 1–10, distractions (count and notes), difficulty,
  productivity, work completed. It completes the session (`completed`/`partial`), and a
  planned block that is running becomes that session (no duplicate).
- [x] Daily/weekly focus targets; `/focus` page with the timer, today vs target, and
  history (filters: task, goal, topic, rating). Dashboard "Deep work" stat shows the target.
- [x] Tests: timer state machine, one-active invariant, reflection validation; Vitest for the
  timer reducer (pure, time injected); a11y audit of `/focus`.
  See docs/adr/0011. Ad-hoc study `topic_id` moves to P3.2 with the topics table.

**P3.2 — Learning OS core (done)**
- [x] Subjects (quick-add from the SPEC §7 list), topic tree with drag reorder, prerequisites,
  resources, markdown notes, status and confidence.
- [x] "Study this" on a topic creates a linked task or starts a focus session. Study time
  per topic and subject is computed from sessions.
- [x] **Next up:** topics whose prerequisites are all completed, ordered by subject position,
  then confidence, then staleness. A goal can be linked to a subject so GoalPilot drafts
  can create topic-linked tasks.
- [x] Dependency graph view per subject (layered DAG in SVG, no new library), with locked,
  ready and done states.
- [x] `/learning`, `/learning/[subject]` and a topic detail sheet; pytest + Vitest + a11y.
  See docs/adr/0012. Tasks and the focus timer pick a topic; GoalPilot can plan around a subject.

**P3.3 — Spaced repetition and active recall (done)**
- [x] Cards per topic, written by hand. Review mode hides the answer until you reveal it and
  then asks for a rating (Again/Hard/Good/Easy). Scheduling uses **FSRS** (`fsrs` package,
  pure and deterministic, `desired_retention` setting). The function is wrapped and tested
  with fixed clocks.
- [x] Topic revisions: completing a topic schedules revision 1. After each revision you
  rate recall, which moves you along the configurable ladder (low recall steps back, high
  recall skips ahead).
- [x] Due revisions become "Revise: <topic>" tasks (decision 1), so the planner schedules them.
- [x] "Due today" (cards and revisions) on `/learning/review` and a dashboard widget. Weak
  concepts are topics with high lapse rate or low recall.
- [x] "Draft cards from my notes": Claude reads the topic's notes and returns
  editable draft cards (P2.2 pattern: `ai_runs`, nothing saved until approved).
  See docs/adr/0013. Completing a Revise task without rating counts as recall 3.

**P3.4 — Habits (done)**
- [x] Habits with daily, N-per-week or weekday schedules and a count target; tick or
  increment for today (and edit past days within 7 days).
- [x] Streaks and 30/90-day adherence computed in the user's timezone; a habit can count
  toward a goal's health.
- [x] `/habits` page (grid of the last weeks) and a "Habits today" dashboard widget, which
  covers the "Habits completed" item from SPEC §3. The Habits page goes in the sidebar
  next to Deep Work.
  See docs/adr/0014. Goal health is the worse of the timeline and the linked habits'
  30-day adherence.

**P3.5 — Learning and focus analytics (done)**
- [x] Learning: hours per subject per week, topics completed over time, confidence
  distribution, card retention and review adherence, study-day consistency. The aim is
  real progress rather than time spent (SPEC §7).
- [x] Focus: when you focus best (hour × weekday heatmap of focus rating and minutes),
  planned vs actual, where attention goes (goal and subject).
- [x] Dashboard "Learning hours" stat. Charts follow the token palette and get axe checks
  in both themes.
- [x] Analytics endpoints are read models in their owning modules; the broader
  Analytics & Reviews page stays in Phase 5.
  See docs/adr/0015. `/focus/insights` and `/learning/insights`; no chart library.

### Decisions (confirmed 2026-11-22)
1. **Due revisions become tasks.** When a revision falls due (3-day lookahead), the system
   creates "Revise: <topic>" (`topic_id`, due date, actor `system`). The planner and background
   re-planning handle it like any task; completing it asks for the recall rating.
2. **FSRS** (`fsrs` package) schedules cards.
3. **Habits are tick-boxes**, never calendar blocks. Anything that needs time is a recurring
   event.
4. **AI-drafted cards stay in Phase 3** (end of P3.3). They reuse the P2.2 draft → approve
   pattern and only read the topic's own notes; PDFs wait for Phase 5.
5. **No quiz system:** card reviews plus a "problems solved" counter on resources.

---

# Phase 4 — Personal Management

SPEC §10 (Projects), §11 (Fitness and health), §12 (Finance), the notes part of §13 and the
daily journal from §16, trimmed for daily personal use. Everything is manual entry and works
without an API key. Moved to Phase 5: semantic search, attachments and PDFs (they need
`documents` and `embeddings`), weekly and monthly reviews, and time-allocation analytics.
Moved to Phase 6: GitHub commits and PRs, and Apple Health or Garmin import.

**Order and why:** projects come first because they extend tasks and goals, which you already
use every day. Notes and the journal come next because they are a daily habit and cost little.
Fitness and finance are independent domains and come last. Each milestone ships its own
charts (reusing `components/ui/chart.tsx`) and dashboard widget, so there is no separate
analytics milestone.

### Data model additions (all with Alembic migrations)
- `projects` (name, description, `status` idea/active/paused/shipped/archived, repo URL,
  deployment URL, `tech_stack text[]`, objectives markdown, area, colour, position).
  `tasks.project_id NULL` and `goals.project_id NULL`. `tasks.kind` is `task|bug`
  (decision 1). Project milestones are the milestones of its goals, so nothing is stored twice.
  Development hours and progress are computed from tasks and sessions.
- `note_folders` (tree via `parent_id`) → `notes` (title, markdown `body`, `kind`
  quick/technical/math/paper/book/idea/snippet/link/engineering, `url`, folder, `project_id
  NULL`, pinned, archived, generated `tsvector` + GIN index) + `note_tags` (the existing
  `tags`) + `note_links` (from → to, parsed from `[[Title]]` on save, which gives backlinks).
  The engineering journal is the notes of kind `engineering` on a project.
- `journal_entries` (local `day`, unique per user; accomplished, learned, challenges,
  grateful, thoughts as text; `mood 1–5`, `energy 1–5`) + `journal_priorities` (entry, task,
  position; at most 3): tomorrow's priorities are real tasks (decision 4).
- `exercises` (name, muscle group, `kind` strength/bodyweight/cardio; seeded quick-add
  library) → `workout_routines` + `routine_exercises` (target sets, reps, weight) →
  `workouts` (started/ended, routine, notes) + `workout_sets` (exercise, order, reps,
  `weight_kg numeric(6,2)`, RPE). `runs` (day, `distance_m`, `duration_s`, notes).
  `meals` (eaten_at, name, kcal, protein/carbs/fat g) + `saved_meals`; `water_logs` (day,
  ml; unique per day, absolute PUT like habit logs). `body_metrics` (day, unique: weight,
  sleep minutes, measurements `jsonb`, recovery notes). Personal records, pace, volume and
  weekly mileage are computed and never stored.
- `accounts` (bank/cash/card/wallet/investment, opening balance, archived) →
  `transactions` (account, local `day`, `kind` income/expense/transfer, `amount_paise bigint
  > 0`, category, note, `to_account_id` only for transfers, `recurring_id NULL`).
  `finance_categories` (income/expense, seeded from SPEC §12) + `budgets` (category, monthly
  amount). `recurring_payments` (name, amount, cadence weekly/monthly/yearly, next due,
  `is_subscription`, account, category). `savings_goals` (name, target, target date, account,
  optional `goal_id`). `account_valuations` (investment account, `as_of`, value). Balances
  are computed (decision 3: INR only, stored as paise).
- `user_settings` + `weekly_workout_target`, `weekly_run_km_target`, `daily_kcal_target`,
  `daily_protein_g_target`, `daily_water_ml_target`.

### Module layering (import-linter)
`dashboard → goalpilot → planner → journal | notes → learning | habits | projects | fitness
| finance → sessions → tasks | calendar → …`
- `projects` sits beside `learning`. `tasks` and `goals` check `project_id` through
  `ref_hooks` (the `topic_id` pattern, ADR 0001), so they never import `projects`.
- `notes` sits above `projects` so engineering notes can show project context. `journal` reads
  tasks, sessions, habits and fitness for the day's summary, so it sits there too.
- `fitness` and `finance` import nothing above `users`. A savings goal linked to a goal
  feeds goal health through `goals.stats_hooks`, the habits pattern.

**P4.1 — Projects (done)**
- [x] Projects CRUD with status, links, tech stack and objectives. A task or goal picks a
  project, and `tasks.kind` adds bugs (badge and filter).
- [x] `/projects` grid of cards: progress, open bugs, hours this week, next milestone.
- [x] `/projects/[id]` with three tabs. **Board** is a Kanban by task status (dnd-kit; a drop
  calls the existing task move). **List** is the task list filtered to the project. **Timeline**
  shows milestones and dated tasks over weeks (no new library). The page also shows linked
  goals and milestones, hours per week and objectives. The engineering journal comes with P4.2.
- [x] Development hours come from sessions on the project's tasks. Progress is the
  estimate-weighted share of done tasks. "Plan this project" calls the planner with the
  project's tasks.
- [x] Sidebar link, dashboard "Active projects" widget, pytest + Vitest + a11y.
  See docs/adr/0016. The Kanban card's drag handle moved inside its `<li>` (an axe fix).

**P4.2 — Notes and daily journal (done)**
- [x] Notes with folders, tags, kinds, pinning and markdown. The topic-notes renderer moved to
  `components/ui/markdown` and gained code-block languages and `$…$` maths, rendered by KaTeX
  (one new dependency).
- [x] `[[Title]]` links with autocomplete, backlinks, and "related" notes (shared tags and
  links). Links resolve by title on read, so they start working once the note exists.
  Semantic search waits for Phase 5.
- [x] Full-text search (`websearch_to_tsquery`, `ts_headline` snippets) across notes, with
  filters for kind, folder, tag and project. Quick capture from the dashboard.
- [x] `/journal/[day]` with the SPEC §16 fields, mood and energy, and dictation through the
  browser's Web Speech API where available. A read-only panel shows tasks done, focus minutes
  and habits from their own tables (workouts join with P4.3). You pick up to 3 of tomorrow's
  priorities from your tasks, and they appear on tomorrow's dashboard.
- [x] Journal streak and mood/energy trend chart. Dashboard "Journal" and "Quick capture"
  widgets. The project page gains a Journal tab (its engineering notes). pytest + Vitest + a11y.
  See docs/adr/0017.

**P4.3 — Fitness and health (done)**
- [x] Exercise library (seeded), routines, and logging a workout from a routine or from
  scratch. Each set is typed once, and "same as last time" prefills from history.
- [x] Personal records: heaviest weight, best estimated 1RM (Epley) and most reps per
  exercise, plus fastest pace over 1, 5 and 10 km from runs. The badge appears when you log the set.
- [x] Runs, meals (macros typed in, saved meals for one-tap logging), water and a daily body
  log (weight, sleep, measurements, recovery notes).
- [x] `/fitness` with today's view and weekly targets. Charts: weekly volume, workouts per
  week, weekly km, pace trend, body weight with a 7-day average, kcal/protein vs target.
  Dashboard "Fitness today" widget. A goal can count workouts per week toward its health.
- [x] pytest (PRs, pace, targets in IST) + Vitest + a11y. The journal's day summary shows
  workouts and km. See docs/adr/0018.

**P4.4 — Finance (done)**
- [x] Accounts with computed balances, and transactions (income, expense, transfer) with
  categories. A quick-add form remembers the last account and category. CSV export.
- [x] Monthly budgets per category with spent vs budget. Recurring payments and
  subscriptions show as "due" with a one-click **Record** (never auto-created, SPEC §12),
  plus their yearly cost.
- [x] Savings goals (progress from the linked account's balance, which feeds goal health) and
  investment valuations entered by hand.
- [x] Purchase check (`POST /finance/purchase-check`, pure and not persisted). It shows the
  price against free cash after commitments, this month's budget room, how much the purchase
  delays each savings goal, and months of saving needed. Usefulness and priority are inputs
  and colour the verdict.
- [x] `/finance` charts (income vs expenses vs savings per month, spending by category,
  monthly pattern) and a "hide amounts" toggle. Dashboard "Spending this month" widget.
  pytest (balances, transfers, budgets in IST months, purchase check) + Vitest + a11y.
  See docs/adr/0019. `DB` now commits before the response is sent (it ran after, which made
  refetch-on-success read stale state and the e2e flaky).

### Decisions (confirmed 2026-11-22)
1. **Bugs are tasks** (`tasks.kind = bug`), so the planner, Board and dev hours treat them
   like any task.
2. **Nutrition is meals with macros typed in by hand**, plus saved meals and water. There is no
   food database.
3. **Finance is INR only**, stored as integer paise, with accounts. Balances are computed and
   transactions are only ever created by an explicit user action.
4. **The journal owns mood and energy.** Fitness owns sleep, body weight and measurements.
   Nothing is stored twice.

---

# Phase 5 — AI and Intelligence

SPEC §3 (daily briefing), §13 (semantic search, attachments), §14 (assistant), §16 (weekly
and monthly reviews), trimmed for daily personal use. The rules from Phases 2–4 still hold:
the facts come from deterministic code and are useful without an API key, the LLM only
writes prose and proposes, and every write it suggests goes through a preview and your
approval. Every model call is audited in `ai_runs`.

**Order and why:** briefings and reviews come first, because you'd read them every day and
they need no new infrastructure. They also build the read-only "facts" layer that the
assistant reuses. Next comes the knowledge index (attachments, embeddings, hybrid search),
which the assistant needs to answer from your notes. Then the read-only assistant. Actions
come last, once reading is trustworthy.

### Data model additions (all with Alembic migrations)
- `briefings` (user, `kind` daily/weekly/monthly, local `period_start`, `facts jsonb`,
  `narrative` markdown NULL, `ai_run_id` NULL, generated_at; unique per user+kind+period).
  Facts are recomputed on request. The narrative is cached until you regenerate it.
- `documents` (user, title, `kind` pdf/text/markdown, mime type, byte size, sha256, storage
  path, extracted text, page count, `note_id NULL`, `topic_id NULL`, `project_id NULL`,
  `status` pending/indexed/failed). Files live on disk under `DATA_DIR/documents/`, not in
  Postgres (decision 2).
- `embeddings` (user, `source_kind` note/document/journal, `source_id`, `chunk_index`, text
  span, `content_hash`, `embedding vector(N)`, model; HNSW index on the cosine distance).
  Rows are rebuilt from the source, so they never hold anything that isn't stored elsewhere.
  `CREATE EXTENSION vector` arrives in this migration.
- `assistant_conversations` (title, pinned, archived) → `assistant_messages` (role, content
  blocks `jsonb`, tool calls and results, `ai_run_id`). `assistant_actions` (message, `kind`,
  validated payload `jsonb`, `status` proposed/approved/rejected/failed/stale, result ids,
  decided_at). An action is the preview the user approves (decision 3).

### Module layering (import-linter)
`assistant → insights → dashboard → goalpilot → planner → …` and `knowledge` beside `notes`.
- `insights` (new): pure fact builders for the day, week and month (priorities, overdue,
  deadlines, goals at risk, reviews due, free time, focus, habits, fitness, spending), plus
  the narrative call. It reads every module through their `service.py`.
- `knowledge` (new): documents, chunking, the embedder interface and hybrid search (FTS rank
  merged with vector similarity by reciprocal rank fusion). Notes and the journal re-index
  through a `notes.save_hooks` hook (the ADR 0001 pattern), so `notes` never imports it.
- `assistant` (new, top): conversations, the tool registry and the tool loop. Read tools call
  `insights`, `knowledge` and the modules' services. Write tools only create
  `assistant_actions`.

**P5.1 — Daily briefing, weekly and monthly reviews (done)**
- [x] `insights` facts for a day: top priorities (picked last night, overdue, due today,
  scheduled today, then the next tasks of goals that are behind), the agenda, deadlines in 7
  days, overdue work, goals off track, cards and revisions due, habits left, payments due,
  free minutes left.
- [x] Weekly and monthly facts (SPEC §16): tasks done, goals and milestones reached, deep work
  against the previous period over the same span, planned vs kept blocks and what was missed,
  study time by subject, topics completed, card reviews, habit adherence, workouts and km
  against targets, income and spending by category, mood, energy and journal challenges, and
  goals and overdue work as they stand now.
- [x] Claude writes a short narrative over the keyed facts, at effort `low`, with no ids. It
  has a headline, a few bullets and up to 3 adjustments. Each adjustment links to the
  planner, a what-if, the review queue, a goal or the journal, and never applies anything.
  Without a key you get the facts only.
- [x] Dashboard "Today's briefing" (a new full-width widget; the narrative is written on first
  open each day) and `/reviews` (weekly and monthly tabs, previous and next, written reviews).
  Celery beat writes the morning briefing from 06:00 and the weekly review on the evening of
  the week's last day, in your timezone. Reviews are otherwise written when you ask.
- [x] pytest (periods, ranking, blocks, past-week adherence, keyed context, normalisation,
  upsert, audit, ownership, the morning job) + Vitest + a11y. See docs/adr/0020. The axe audit
  now skips Sonner's faded background toasts, which it could catch mid-fade.

**P5.2 — Knowledge index: attachments and semantic search (done)**
- [x] Upload PDFs and text files to a note, topic or project (25 MB cap, type sniffed, sha256
  de-duplicated). Text is extracted with `pypdf` in a worker thread during the upload; at
  personal scale that takes seconds, so no Celery task was needed (ADR 0021).
- [x] Chunking (~300 words, since bge-small truncates at 512 tokens; overlap, heading paths
  kept), an embedder behind a Protocol (decision 1), and a re-index on save that skips chunks
  whose hash didn't change. Notes and the journal call `app.shared.indexing`.
- [x] Hybrid search `GET /knowledge/search` over notes, documents and journal entries, with
  the source, a snippet and a page number for PDFs. The notes search box gains a "By meaning"
  toggle (notes, documents and journal), and "related notes" also uses vector neighbours.
- [x] `make reindex` backfill command; `scripts/backup.sh` also archives `DATA_DIR`. pytest
  (chunking, windows, RRF merge, sniffing, PDF pages, skip-unchanged, failure isolation,
  limits, ownership, backfill) with a deterministic hash embedder + Vitest. See docs/adr/0021.

**P5.3 — Assistant (read-only) (done)**
- [x] `/assistant` chat plus a slide-over panel on every page (Cmd/Ctrl+J, or the header
  button). Conversations are kept, can be renamed, pinned and archived, and replies stream
  (SSE over a POST, on a request-scoped session).
- [x] A manual tool loop over Claude (`claude-opus-5-5`, adaptive thinking, effort `medium`,
  strict tool schemas generated from Pydantic argument models, a prompt cache on the system
  prompt and tools, `fallbacks="default"`). Read tools:
  `get_briefing`, `search_tasks`, `list_goals` (with health), `get_calendar`,
  `search_knowledge`, `learning_progress`, `project_summary`, `focus_trends`,
  `habit_stats`, `fitness_summary`, `finance_summary`, `what_if`. Tool results are keyed
  (T3, G1, N4… per conversation; no ids reach the model) and minimal. Every turn is recorded
  in `ai_runs`.
- [x] Answers that use notes, documents or journal entries cite them as `[N4]`, shown as
  links to the source. The system prompt forbids inventing personal data and says to answer
  "I don't have that" instead.
- [x] Limits per turn: 8 tool calls, a 200k-token budget, and a 120 s timeout. pytest with a
  scripted fake model (tool routing, keys, citations, limits, refusal, timeout, replay,
  ownership) and the Claude adapter against a stubbed SDK stream + Vitest + a11y. See
  docs/adr/0022.

**P5.4 — Natural-language actions (done)**
- [x] Write tools that only *propose*: `create_task`, `update_task`, `create_goal_draft`
  (GoalPilot), `schedule_change` (the planner's structured changes), `create_note`,
  `log_expense`, `log_workout`, `add_event`, `add_habit`. Each is validated by the owning
  module's schema and shown as an action card (a diff for updates). Nothing changes until you
  press Approve.
- [x] Approval runs the module's normal service with actor `ai`, so it gets an activity log
  row and a link to what it created. A changed target makes the action `stale` (code
  `action_stale`); a refusing service leaves it `failed` with nothing written. Planner and
  GoalPilot actions hand off to their own proposal and draft screens.
- [x] "Ask the assistant…" in the header's New menu (the dashboard's quick add) opens the
  panel. The assistant can answer "add swimming twice a week" with free slots from
  `get_calendar` and an `add_habit` + repeating `add_event` pair (ADR 0023 explains why not a
  schedule change). pytest (validation, approval, stale, failure, handoffs, no write without
  approval, privacy) + Vitest + a11y + an e2e journey on a scripted assistant. See
  docs/adr/0023.

### Decisions (confirmed 2026-11-23)
1. **Embeddings run locally** with fastembed (`bge-small-en-v1.5`, 384 dimensions, ~70 MB,
   CPU, no key, nothing leaves the machine). The model sits behind a Protocol, so Voyage AI
   can be swapped in later.
2. **Attachments on local disk** (`DATA_DIR`, backed up beside `pg_dump`) rather than as
   `bytea` in Postgres.
3. **The assistant never writes directly.** Every write is an action card you approve, even
   small ones like "log ₹200 coffee".
4. **The assistant loop runs on the Messages API, which we host**, rather than Managed Agents,
   because its tools are in-process calls to our services and the data stays on our server.

---

# Phase 6 — Integrations and Advanced Features

SPEC §25 Phase 6: Google Calendar, GitHub, notifications, a command palette, advanced
analytics, monitoring and performance. The earlier rules still hold:
- One source of truth. An external copy is synced, never a second owner.
- Deterministic code decides.
- Every write records its actor, which is now `system` for syncs.
- Secrets never reach the frontend.

External calls sit behind a Protocol, as the LLM does, so tests run against fakes and no
test needs a network or a real account.

**Order and why:**
1. Notifications. They make what we already compute (deadlines, sessions, briefings) reach
   you, and they need no outside accounts beyond SMTP.
2. Google Calendar, the hardest piece and the one you'd use daily.
3. GitHub.
4. The command palette and the analytics, which build on everything above.
5. Monitoring and performance last, once there is more background work to watch.

### Data model additions (all with Alembic migrations)
- `notifications` (user, `kind`, title, body, link, `dedupe_key` unique per user, urgency
  normal/urgent, created_at, read_at, `pushed_at`, `emailed_at`): the in-app bell. Every
  channel delivers from these rows.
- `push_subscriptions` (user, endpoint, p256dh, auth, user agent, last_ok_at, failures).
- `notification_prefs` (user, per-kind push/email toggles, digest time, quiet hours, email
  address). Defaults are sensible, so it works without visiting settings.
- `integrations` (user, provider google/github, account label, encrypted credentials, status
  ok/error/revoked, last_sync_at, last_error).
- `calendar_links` (integration, Google calendar id, role `import` or `work_blocks`,
  `sync_token`).
- `calendar_events` gains `external_provider`, `external_calendar_id`, `external_id`,
  `external_etag`, `external_updated_at` and `sync_state` (synced/pending/conflict). A
  partial unique index on (user, provider, external id).
- `github_repos` (integration, full name, `project_id`) → `github_items` (repo, kind
  commit/pr/issue, number or sha, title, state, url, author, occurred_at, `task_id` NULL).
- `job_runs` (job name, started_at, finished_at, status ok/error, detail) and
  `error_events` (route, status, exception type, message, request id, at) for monitoring.

### Module layering (import-linter)
- `notifications` sits just below `assistant`. It reads every module's services to find what
  is due, and its delivery channels (push, email) are Protocols.
- `integrations` sits just below `notifications`:
  - `integrations.google` reaches the calendar module through its service. It sees calendar
    writes through `calendar.change_hooks` (the ADR 0001 pattern), so `calendar` never
    imports it.
  - `integrations.github` links to projects and tasks through their services.
- `analytics` (cross-domain) sits beside `insights`. `system` (health, job runs, errors)
  sits beside `activity` at the bottom.

**P6.1 — Notifications: in-app, browser push and email (done)**
- [x] A reminder engine. Every 5 minutes, deterministic rules write `notifications` rows,
  idempotent by `dedupe_key`:
  - a work session starting in 10 minutes;
  - a task due within the hour;
  - an overdue critical task;
  - a deadline today with no time planned (only estimated work that's still ahead);
  - a bill due tomorrow;
  - habits left at 20:00;
  - review cards waiting;
  - a re-plan proposal ready.
- [x] Delivery follows each kind's preference:
  - Web Push (VAPID, `pywebpush`, a service worker; dead subscriptions are pruned).
  - Email over SMTP: one morning digest at your digest time (the briefing facts plus what's
    due), and an immediate email only for urgent kinds.
  - Quiet hours hold push and urgent email until they end. In-app rows always appear.
- [x] A bell in the header (unread count, mark read) and Settings › Notifications: channels,
  per-kind toggles, digest time, quiet hours, "send a test", and devices.
- [x] pytest (rules at boundaries in your timezone, dedupe, quiet hours, digest once a day,
  prefs, fake push and SMTP, privacy) + Vitest + a11y. See docs/adr/0024. (A missed focus target was dropped: the evening
  habits reminder covers that time of day without more noise.)

**P6.2 — Google Calendar, two-way (done)**
- [x] OAuth 2.0 (web flow, offline access, the `calendar` scope). Refresh tokens are encrypted
  at rest with `ENCRYPTION_KEY` (Fernet). Connect, pick calendars, disconnect (which removes
  the imported copies and keeps your own events).
- [x] Inbound: an incremental sync with `syncToken` every 2 minutes (push first, then pull) and on "Sync now". A
  Google series maps to a series row, a changed instance to an exception
  (`original_start_at`), and a cancelled instance to `is_cancelled`. A 410 does a full resync.
- [x] Outbound: edits to synced events, and events you create in the app on a calendar you
  linked for writing, go out through rows marked pending by an ORM hook
  (`calendar/sync.py`), with no separate outbox. Work blocks go one way to a dedicated
  "Command Center" calendar, so your phone shows your plan. Writes use `If-Match` with the
  etag. On a conflict the latest edit wins, and the losing version is kept in the activity
  log. Event and series moves use the same scope rules as the app (this / following / all).
- [x] The planner treats imported busy events like any other busy event. The calendar shows
  a badge on synced events and their sync state.
- [x] pytest against a fake Google (create, update, cancel instance, move series, recurring
  exceptions, 410 resync, etag conflict, token refresh, disconnect, privacy) + Vitest + a11y. See docs/adr/0025.

**P6.3 — GitHub (done)**
- [x] Connect with a fine-grained personal access token (read-only: contents and metadata,
  issues, pull requests), stored encrypted. Link repos to projects.
- [x] Hourly polling (`since` and ETags): commits by you on the default branch, your PRs, and
  open issues assigned to you. A project's "Code" tab and the commits per week on its page.
- [x] "Make a task" from an issue keeps the link. Closing the issue completes the task
  (actor `system`); reopening it reopens the task. Nothing is ever written to GitHub.
- [x] pytest with a fake GitHub (pagination, ETag 304, rate limit, revoked token, issue
  closed → task done, privacy) + Vitest + a11y. See docs/adr/0026.

**P6.4 — Command palette (done)**
- [x] Ctrl/⌘ K anywhere:
  - go to any page;
  - search tasks, goals, projects, notes, topics and habits (`GET /search`, prefix and
    full-text, ranked; recent items first when the box is empty);
  - actions: new task, goal, event or note, start focus, "ask the assistant" with the typed
    text, and toggle the theme.
  Keyboard only, fully accessible (combobox + listbox).
- [x] pytest (ranking, ownership) + Vitest + a11y. See docs/adr/0027.

**P6.5 — Advanced analytics (done)**
- [x] `/analytics`, from deterministic facts over weeks you choose:
  - weekly series across domains (deep work, tasks done, sleep, mood, energy, workouts,
    spending);
  - time and progress by life area;
  - goal velocity and forecast drift;
  - plan reliability (kept/planned by weekday and hour);
  - the strongest relationships between daily series (for example sleep → next-day deep
    work), as Spearman correlation with n, shown only with enough data and labelled
    "associated", never "causes".
- [x] pytest (series, correlation with thresholds, empty data) + Vitest + a11y. See docs/adr/0028.

**P6.6 — Monitoring and performance (kept simple) (done)**
- [x] `GET /healthz/ready` checks the DB, Redis, the pgvector extension, the data directory and
  the freshness of each job's last success.
  - Every Celery job records a `job_runs` row.
  - Unhandled 500s record an `error_events` row (no request bodies).
  - Settings › System shows the jobs, recent errors, sync status, the last backup and
    versions.
- [x] Performance: a query-count test for the heaviest endpoints (dashboard, task list,
  calendar feed, goal detail, briefing), fixes for the N+1s and missing indexes it finds,
  GZip, and before/after timings on seeded data recorded in the ADR. See docs/adr/0029. The
  counts were already flat (no N+1), so the work became budgets and measurements rather than
  rewrites.

### Decisions (confirmed 2026-11-23)
1. **Google Calendar is two-way.** Your events sync both ways; work blocks go one way to a
   dedicated "Command Center" calendar.
2. **GitHub uses a fine-grained personal access token, read-only.** One person needs no
   GitHub App. Nothing is written to GitHub.
3. **Notifications:**
   - browser push for things due now;
   - one morning email digest;
   - an immediate email only for urgent kinds;
   - quiet hours apply to push and urgent email;
   - the in-app bell always.
4. **Monitoring stays inside the app:** health checks, job runs and an errors page. No
   hosted service.
