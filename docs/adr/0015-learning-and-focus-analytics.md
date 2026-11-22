# 0015 — Learning and focus analytics: read models in their owning modules

**Status:** accepted (Phase 3, P3.5)

## Context
P3.5 asks for learning analytics (hours per subject, topics completed, confidence, card
retention, review adherence, study-day consistency) and focus analytics (when you focus best,
planned vs actual, where attention goes), plus a "Learning hours" dashboard stat. SPEC §7 says
the aim is real progress, not time spent. The broader Analytics & Reviews page waits for
Phase 5.

## Decision
- **Read models, nothing stored.** `sessions/analytics.py` serves `GET /focus/analytics` and
  `learning/analytics.py` serves `GET /learning/analytics`, each `?weeks=1..52` (default 12).
  Both use the same window: whole weeks (`week_starts_on`) ending with the current week,
  computed in the user's timezone.
- **When a session happened** is `actual_start_at`, or its block's start when it was marked
  done with minutes only (`sessions.analytics.started_at`). Without that fallback those sessions
  would vanish from every chart.
- **Heatmap:** a session's focused minutes are spread over the local wall-clock hours it
  spanned (pauses spread evenly). The rating per cell is weighted by rated minutes. The "best
  hour" is the hour of day with the highest weighted rating among hours with ≥ 60 rated
  minutes. Ties go to the hour with more focus.
- **Planned vs actual:** work-block minutes by block start vs focused minutes by session start,
  per week. "Blocks kept" counts blocks that have ended and been resolved as completed or partial,
  out of all resolved blocks (missed or skipped count against it; unreviewed blocks don't count).
- **Attention:** focus analytics groups by goal through the session's task (time on a deleted
  goal counts as "no goal"). Minutes per subject live in learning analytics, because `sessions`
  sits below `learning` and can't see subjects (ADR 0001).
- **Retention** counts only recall attempts on cards already in the FSRS review state: the
  share rated Hard or better. Learning-step reviews measure first exposure, not memory.
  **Adherence**: a card review is on time if it lands on or before the local day its previous
  review set as due (a lag over `card_reviews`; first reviews are skipped). A revision is on
  time if it's done by `due_on`. Items overdue right now are reported separately.
- **Confidence** covers topics in active subjects. Study time on an archived subject still
  counts, and that subject appears in the list while it has minutes in the window.
- **Streaks**: an unstudied today doesn't break the current streak (same rule as habits). Both
  streaks are bounded by the window.
- **UI:** `/focus/insights` and `/learning/insights`, linked from Deep Work and Learning.
  Charts are plain elements in `components/ui/chart.tsx`, with no chart library. Colours come
  from tokens only (heat cells use `color-mix` of `--accent` over `--surface-2`; subjects use
  their swatches). Each chart is `aria-hidden` and carries its numbers in a visually hidden
  table. axe runs on both pages in both themes.
- **Dashboard:** a `learning` stat widget ("Learning this week", `TodayOut.learning_week_minutes`)
  links to Learning insights. Saved layouts pick it up at the end automatically.

## Consequences
- Each request reads the window's sessions, blocks and reviews. That's cheap for one user;
  if it ever isn't, cache per user and day in Redis.
- Phase 5's Analytics & Reviews page can compose these endpoints rather than re-deriving them.
