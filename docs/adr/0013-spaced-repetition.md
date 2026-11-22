# 0013 — Spaced repetition: FSRS cards and a topic revision ladder

**Status:** accepted (Phase 3, P3.3)

## Context
SPEC §7 asks for automatic revision sessions with customisable intervals that adapt to recall,
plus active recall. Study work must keep flowing through tasks, the planner and the calendar
(ADR 0012), and the AI may only draft things the user approves.

## Decision
- **Two mechanisms, both in `learning`.** `review_cards` (prompt/answer per topic) are
  scheduled by **FSRS** (`fsrs` package, pinned `<7`) through a pure wrapper,
  `learning/srs.py`, with fuzzing off so the same history always gives the same due date.
  Every rating is logged in `card_reviews` (rating, elapsed days, state before, next due) for
  P3.5 analytics. FSRS doesn't track review and lapse counts, so `reps` and `lapses` live on
  the card. A lapse means forgetting a card that had reached the review state.
- **Topic revisions use a ladder**, `user_settings.revision_intervals` (default 1, 3, 7, 14,
  30, 60 days). Completing a topic opens revision 1. Rating recall 1–5 closes it and opens the
  next rung, counted from the day you rated it: 1–2 back one rung, 3 same rung, 4 next rung,
  5 skips one. The top rung repeats. At most one revision per topic is open (partial unique
  index). Reopening or deleting a topic drops the open revision and its open task.
- **Due revisions become tasks** (Phase 3 decision 1). A revision due within 3 days gets a
  "Revise: <topic>" task (all-day due date, 30 min estimate, topic linked, actor `system`).
  `ensure_revision_tasks` is idempotent and also recreates a task that was deleted. It runs
  when a revision opens, when the review summary is read (`GET /learning/review`, also used by
  the dashboard), and hourly from Celery beat. Reading the summary therefore writes. That is
  deliberate: background jobs are optional in dev, and the write only creates missing tasks.
- **Completing a Revise task.** The UI asks for recall (`POST /revisions/{id}/complete`), which
  closes the revision first and then completes the task. Any other completion path (kanban,
  API) reaches `learning` through `tasks.completed_listeners` and counts as recall 3.
  `TaskOut.revision_id` comes from `tasks.ref_hooks.open_revisions`, so `tasks` never imports
  `learning` (ADR 0001).
- **Weak concepts** are computed on read: at least 30% of a topic's card reviews in the last
  60 days rated Again (minimum 4 reviews), or a last revision recall of 2 or lower on a
  still-completed topic.
- **AI card drafts** live in `goalpilot` (it owns the provider; it sits above `learning`).
  Claude reads only that topic's notes and its existing card prompts. Output is normalised
  (trimmed, de-duplicated against existing cards, capped) and the call is recorded in
  `ai_runs`. Nothing is stored until the user saves the edited cards through
  `POST /topics/{id}/cards/batch` (`source: ai`, actor `ai`). Unlike goal drafts there is no
  draft table: a set of cards doesn't need to be resumable.

## Consequences
- The planner, calendar and focus timer needed no changes: a revision is a task.
- A card review session keeps its own queue on the client (cards rated Again go to the back
  while still due today) and refreshes the learning queries when it ends.
- Card reviews write an `activity_log` row each, like every other write; the review log in
  `card_reviews` remains the source for analytics.
