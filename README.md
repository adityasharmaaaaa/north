# North

A personal operating system: goals, tasks, calendar, learning, focus, habits, notes, journal,
fitness, finance and an AI assistant, all in one app built on one data model.

> **Vibe coded with [Claude](https://claude.com/claude-code).** I built this for my own needs:
> the way I plan, learn and review my life. It isn't a product, and it's opinionated in the ways
> that suit me. Clone it, fork it and change anything you like. Swap modules out, change the
> look, add the things your days need. That's what it's for.

## What's inside

| Area | What it does |
|---|---|
| **Dashboard** | Today at a glance and an AI briefing for the day |
| **Goals → Milestones → Tasks** | Plan from big goals down to the next step. Progress and health are computed automatically |
| **Calendar & Planner** | Drag-and-drop calendar. A planner (OR-Tools) places tasks into your free time and shows you the proposal before anything changes |
| **GoalPilot** | Describe a goal; AI drafts the milestones and tasks for you to review and accept |
| **Focus** | Pomodoro-style focus timer with insights |
| **Learning** | Courses and topics, spaced-repetition review, learning analytics |
| **Habits** | Daily and weekly habits with streaks |
| **Projects, Notes, Journal** | Project tracking, notes and a daily journal with mood and energy |
| **Fitness & Finance** | Workouts and body metrics; income, expenses, budgets and savings, with a hide-amounts toggle |
| **Reviews** | Weekly and monthly reviews built from your real data |
| **Knowledge search** | Semantic search across notes, journal and uploaded documents (pgvector) |
| **Assistant** | Chat with your data (Ctrl/⌘ J). It can propose changes, but nothing happens until you approve |
| **Integrations** | Two-way Google Calendar sync and read-only GitHub activity |
| **Extras** | Command palette (Ctrl/⌘ K), notifications (bell, web push, email digest), cross-domain analytics, system health page |

Design rules I held to: **one source of truth** (a task, goal or calendar session is never
duplicated), **AI never changes anything without a preview and your approval**, and **scheduling
is deterministic code**. The LLM only proposes.

## Getting started

### Requirements

- Python 3.13 + [uv](https://docs.astral.sh/uv/)
- Node 24
- PostgreSQL 18 with the [pgvector](https://github.com/pgvector/pgvector) extension
  (`brew install postgresql@18 pgvector` on macOS)
- Optional: Docker (for Redis and background jobs, or to run the whole stack)

### Run it locally

```bash
git clone https://github.com/adityasharmaaaaa/north.git
cd north

cp backend/.env.example backend/.env       # then edit it (see "Configuration" below)
cp frontend/.env.example frontend/.env.local

make install                               # Python + npm dependencies
createdb command_center && createdb command_center_test
make migrate                               # create the schema
make dev                                   # API on :8000, app on http://localhost:3000
```

Open **http://localhost:3000**. The login page offers **Create the account** on the first
visit. Once your account exists, set `ALLOW_SIGNUP=false` in `backend/.env`.

To look around with sample data first, run `make seed` and log in as
`demo@example.com` / `demo-password-123`.

**Or with Docker:** `make up` starts Postgres (with pgvector), Redis, the API, a worker and the
app on :3000.

### Background jobs (optional)

```bash
make redis     # Redis in Docker
make worker    # Celery worker + beat: background re-planning, briefings, reminders, syncs
```

The app works without them. You just won't get automatic re-planning, scheduled digests or
background syncing.

## Configuration

Everything lives in `backend/.env` (see `backend/.env.example`). All of it is optional except the
database:

| Feature | What to set |
|---|---|
| AI (GoalPilot, assistant, briefings, natural-language scheduling) | `ANTHROPIC_API_KEY`. Models are set with `GOALPILOT_MODEL` / `ASSISTANT_MODEL` |
| Your timezone | Settings in the app (default `Asia/Kolkata`). All scheduling uses it |
| Web push notifications | `make vapid`, then paste the keys into `VAPID_*` |
| Email digest | `SMTP_*` |
| Google Calendar / GitHub | `make encryption-key` → `ENCRYPTION_KEY`; Google OAuth client → `GOOGLE_*`. Then connect in **Settings › Integrations** |
| Knowledge search | Works out of the box (a small local embedding model downloads on first use) |

Without an API key, the AI features are switched off and everything else still works.

## Using it day to day

1. **Set your direction.** Add a goal under **Goals**. Let GoalPilot draft milestones and tasks,
   or write your own.
2. **Plan the week.** Open **Planner** to have tasks scheduled into your free time. Review the
   proposal and accept it, or tweak it with plain language ("move gym to evenings").
3. **Do the work.** Start a focus session from a task. Tick off habits. Log workouts and spending
   as they happen.
4. **Capture.** Write notes, journal at night, upload documents. It's all searchable later.
5. **Ask.** Press **Ctrl/⌘ J** and ask things like "what's slipping this week?" or "plan
   tomorrow around my 3pm call". Anything it wants to change comes to you as a proposal first.
6. **Reflect.** Read the daily briefing on the dashboard and do the weekly review under
   **Reviews**. **Analytics** shows how it all connects.

Press **Ctrl/⌘ K** anywhere to jump to any page or action.

## Making it yours

- **Architecture:** a modular monolith. Each domain is one module in `backend/app/modules/` with
  a matching feature in `frontend/src/features/`. Remove or add modules without untangling the
  rest.
- **Look and feel:** every colour is a token in `frontend/src/app/globals.css`. Change them there
  to re-theme the whole app.
- **Why it's built this way:** each major decision has a short write-up in [`docs/adr/`](docs/adr).
  The full spec is in [`docs/SPEC.md`](docs/SPEC.md) and the build plan in [`docs/PLAN.md`](docs/PLAN.md).
- **Working with Claude Code:** `CLAUDE.md` holds the project rules Claude follows here. Edit it
  to steer your own changes.

## Commands

| | |
|---|---|
| `make dev` | API + web with hot reload |
| `make test` | backend pytest (real Postgres) + frontend Vitest |
| `make e2e` | Playwright journey + accessibility audit |
| `make lint` | ruff, mypy (strict), import-linter, `alembic check`; eslint, tsc, prettier |
| `make revision m="…"` | new Alembic migration (every schema change needs one) |
| `make gen-client` | regenerate the typed frontend API client after API changes |
| `make reindex` | rebuild the knowledge search index |
| `make backup` | `pg_dump` + uploaded files, with rotation, into `./backups` |
| `make bench` | time the heaviest endpoints on the demo account |

Backups, restore and deployment notes are in [`docs/operations.md`](docs/operations.md).

## Stack

Next.js · TypeScript · Tailwind · FastAPI · Pydantic · SQLAlchemy · PostgreSQL + pgvector ·
Redis · Celery · OR-Tools · Claude API

## License

[MIT](LICENSE). Take it and make it yours.
