# 0020 — Briefings and reviews: computed facts, an AI narrative on top

**Status:** accepted (Phase 5, P5.1)

## Context
SPEC §3 asks for a daily briefing (priorities, commitments, deadlines, goals needing
attention, revisions, overdue work, free time, how to spend it). SPEC §16 asks for weekly and
monthly reviews built from real task, learning and focus data, which spot patterns and
suggest realistic adjustments. The rules from Phase 2 hold: deterministic code owns the
facts, and the LLM never changes anything.

## Decision
- **A new `insights` module at the top of the layering** (above `dashboard`). It owns no
  domain data. The daily facts reuse `dashboard.today()`. The period facts call small new
  range read models in the lower modules: `goals.completed_between`, `learning.analytics.period`,
  `habits.period_adherence`, `finance.period_totals` and `journal.period`, plus the existing
  `tasks.completed_between`, `sessions.list_sessions` / `focused_minutes` and the fitness
  lists.
- **Facts are recomputed on every read, never stored as the source of truth.** The pure rules
  live in `insights/facts.py`:
  - Periods follow `week_starts_on` and calendar months. The default review is the latest
    finished period, except on its last day.
  - Priorities are ranked picked → overdue → due today → scheduled today → goal behind →
    due soon, then by task priority, at most five.
  - Planned vs kept counts scheduled sessions only.
  - Deep work is compared with the previous period over the same elapsed span, so a week
    "so far" compares fairly.
- **The narrative is the only AI part.** Claude (effort `low`, structured output `LlmBrief`)
  gets the facts with every id removed and goals keyed `g1…`. Pure code (`insights/narrative.py`)
  trims it, keeps at most three suggestions and maps goal keys back to ids, dropping unknown
  ones. A suggestion only *links* somewhere: the planner, a what-if, the review queue, a goal or
  the journal.
- **One narrative per period** in `briefings`, upserted on `(user, kind, period_start)` and
  stored with the context it was written from. Each write is audited in `ai_runs` (kind
  `daily_briefing` / `weekly_briefing` / `monthly_briefing`) and `activity_log` (actor `ai`).
- **When it is written.** The dashboard card writes today's narrative on first open. Reviews
  are written when you press the button, so browsing old weeks costs nothing. Celery beat runs
  `insights.prepare_all` hourly. In each user's timezone it writes the morning briefing from
  06:00 and the weekly review from 18:00 on the week's last day, and only when missing. The
  job does nothing without an API key.
- `habits.stats.adherence` gains `now`, so a past week's last week and last day count as
  closed (before, a past weekly habit always read 100%).

## Consequences
- Without `ANTHROPIC_API_KEY`, the briefing card and `/reviews` show every number and list,
  with no narrative.
- The dashboard gains a full-width "hero" widget kind; `briefing` is the first such widget.
- The Celery worker now registers every module's hooks, since goal health reads habits,
  fitness and finance.
- Projects shipped in a month aren't reported yet: projects don't record when they shipped.
