# Operations

## Configuration

Backend (`backend/.env`, see `.env.example`): `DATABASE_URL`, `ALLOW_SIGNUP` (turn off after
creating your account), `COOKIE_SECURE=true` behind HTTPS, `ALLOWED_ORIGINS` (JSON list of the
web origins allowed to send writes), `LOG_JSON`.

Frontend (server-side only): `API_INTERNAL_URL` — where Next.js proxies `/api/*`. For the
standalone production build it must be set at **build** time (rewrites are compiled in).

## Backups

`scripts/backup.sh` writes a compressed `pg_dump` (custom format) to `backups/` (or
`BACKUP_DIR`), verifies the archive is readable, and deletes dumps older than `KEEP_DAYS`
(default 14). Uploaded documents live on disk under `DATA_DIR` (default `backend/data`), not
in Postgres, so the script also writes `command_center-files-<stamp>.tar.gz` beside the dump.

```bash
DATABASE_URL=postgresql://localhost:5432/command_center scripts/backup.sh
# nightly at 02:30
30 2 * * * cd /path/to/command-center && DATABASE_URL=... scripts/backup.sh >> backups/backup.log 2>&1
```

Copy `backups/` off the machine (another disk or cloud storage); a backup on the same disk
protects against mistakes, not hardware loss.

## Restore

Restore into an **empty** database, check it, then switch the app over. The script refuses a
non-empty target.

```bash
createdb command_center_restore
scripts/restore.sh backups/command_center-<stamp>.dump postgresql://localhost:5432/command_center_restore
psql command_center_restore -c "select count(*) from tasks"      # sanity check
# point DATABASE_URL at command_center_restore (or rename databases), then:
cd backend && DATABASE_URL=... uv run alembic upgrade head       # if the code is newer than the dump
```

Restore uploaded files by extracting the matching `command_center-files-<stamp>.tar.gz` into
`DATA_DIR` (`tar -xzf … -C backend/data`). The search index is derived data: after a restore
run `make reindex` to rebuild anything missing.

Practise this restore on a copy now and then; an untested backup is a hope, not a backup.

## Migrations

Every schema change ships with an Alembic migration (`make revision m="…"`), reviewed by hand.
CI runs `upgrade head`, `alembic check` (models and migrations agree) and `downgrade base`.
Before migrating production, take a backup and run the migration against a restored copy.

## Deleting data

Goals, milestones, tasks and events are soft-deleted (`deleted_at`) and hidden everywhere.
Deleting a user cascades to all of their rows.

## Knowledge index

Notes, journal entries and uploaded documents (PDF, markdown, text; up to `MAX_UPLOAD_MB`)
are chunked and embedded locally with fastembed (`bge-small-en-v1.5`, downloaded once into
fastembed's cache, ~70 MB). Postgres needs the `vector` extension: the Docker image has it;
on Homebrew run `brew install pgvector`. `make reindex` rebuilds the index (unchanged chunks
are kept); run it after changing `EMBEDDER` or `EMBEDDING_MODEL`. `EMBEDDER=hash` swaps in a
lexical stand-in that needs no download (tests use it).

## Background jobs

`make redis` + `make worker` run Celery with beat. The jobs are idempotent and optional; the
app works without them.
- `planner.replan_all` (every `REPLAN_INTERVAL_MINUTES`): prepares re-plan proposals.
- `learning.ensure_revision_tasks` (hourly): creates "Revise: …" tasks coming due.
- `notifications.run_all` (every 5 minutes): creates reminders and delivers push, urgent
  email and the morning digest. Set up push with `make vapid` (paste the keys into
  `backend/.env`; browsers need HTTPS outside localhost) and email with `SMTP_HOST`,
  `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` and `SMTP_FROM` (Gmail: an app password on
  smtp.gmail.com:587). Settings › Notifications can send a test of each.
- `integrations.google_sync` (every 2 minutes): two-way Google Calendar (push, then pull).
- `integrations.github_sync` (hourly): commits, PRs and assigned issues in linked repos.
- `insights.prepare_all` (hourly): writes the morning briefing from 06:00 and the weekly review
  on the evening of the week's last day, in each user's timezone. Needs `ANTHROPIC_API_KEY`.

## Google Calendar (two-way sync)

1. `make encryption-key` and put `ENCRYPTION_KEY` in `backend/.env`. Keep it: changing it
   makes stored tokens unreadable, and you then reconnect.
2. In the Google Cloud Console: create a project, enable the **Google Calendar API**, and set
   up the OAuth consent screen (External; add yourself as a test user). Under Credentials,
   create an **OAuth client ID** of type *Web application* with the authorised redirect URI
   `http://localhost:3000/api/v1/integrations/google/callback` (or your own host +
   `/api/v1/integrations/google/callback`, set as `GOOGLE_REDIRECT_URI`).
3. Put `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `backend/.env`, restart the API, and
   use Settings › Integrations › Connect.
4. Set the consent screen's publishing status to **In production**. In *Testing*, Google
   expires the refresh token after 7 days and you would have to reconnect weekly. An
   unverified app used only by you is fine; Google shows a warning screen once.

Sync runs with the worker (`make worker`) every 2 minutes, or on "Sync now". Work blocks
appear in a "Command Center" calendar in Google; edits to them there are overwritten.

## GitHub (read-only)

Needs `ENCRYPTION_KEY` (above). In GitHub: Settings › Developer settings › Fine-grained
tokens › Generate. Give it access to the repositories you want, with **read-only**
permissions for Contents, Issues, Pull requests and Metadata. Paste it in Settings ›
Integrations › GitHub, then link each repo to a project. When the token expires, the
integration shows "New token needed"; paste a fresh one.

## Monitoring

- `GET /api/v1/healthz/ready` (public): 200 when the database and pgvector are up, else 503.
  Point an uptime check or a supervisor at it.
- Settings › System (or `GET /api/v1/system/status`): health checks, every background job's
  last run and failures in the last 24 h, recent server errors (with request ids that match
  the `x-request-id` header and the logs), the last backup's age and versions. Job runs and
  errors are kept 30 days.
- `make bench` times the heaviest endpoints on the seeded demo account (`make seed` first).
