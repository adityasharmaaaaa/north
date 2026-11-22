# 0011 — Focus timer on work sessions

**Status:** accepted (Phase 3, P3.1)

## Context
Deep work needs a timer (Pomodoro, countdown, stopwatch), a reflection afterwards, and history
and targets. Time worked already has one home: `work_sessions` (invariant 2). A browser-only
timer would lose itself on reload and disagree between tabs.

## Decision
- A running timer **is** a work session with `status = in_progress`. Its clock is derived from
  `actual_start_at`, `paused_at` and `paused_seconds`; Pomodoro adds `interval_started_at`
  (the current round) and `cycles` (rounds done, which picks short or long breaks). The
  client renders from these, so a reload or a second tab shows the same time.
- A partial unique index allows **one `in_progress` session per user**. `PATCH /sessions` and
  `/focus/start` both refuse a second with `focus_already_running`.
- In Pomodoro mode a pause *is* the break. Pausing within a minute of a round's end counts it
  as done, which absorbs background-tab timer throttling. Focused time never includes pauses
  or breaks.
- Starting on a task whose **planned block is running** (or starts within 15 minutes) adopts
  that planned session. Discarding puts it back to planned; an ad-hoc session is deleted.
  There is never a duplicate session for the same block.
- Reflection (`focus_rating 1–10`, distractions and notes, difficulty, productivity,
  work done) is stored on the session when it stops.
- The top-bar pill runs the timer's side effects on every page: starting the break when a
  round ends, plus chimes and notifications. In-page alerts and the browser Notification API
  only; real notifications arrive in Phase 6.

## Consequences
- Ad-hoc focus sessions (`task_id NULL`, no block) count in focused minutes but in no task's
  or goal's actuals. P3.2 adds `topic_id` for ad-hoc study.
- Settings gain focus targets and the Pomodoro rhythm; the dashboard shows the daily target.
