# 0014 — Habits: tick-box logs, computed streaks, goal health

**Status:** accepted (Phase 3, P3.4)

## Context
SPEC §3 lists "Habits completed" on the dashboard, and the Phase 3 plan asks for daily,
N-per-week and weekday habits with a count target, streaks and adherence, and a link to goal
health. Phase 3 decision 3 says habits are tick-boxes: anything that needs time is a
recurring calendar event, not a habit.

## Decision
- **A new `habits` module** beside `learning` in the layering (`learning | habits`, so neither
  imports the other). It owns `habits` (name, optional area and goal, `schedule`
  `daily|weekly|weekdays`, `times_per_week` only for weekly, `weekdays` 0 = Monday … 6 = Sunday
  only for weekday habits, `target_count` per day, position, archived) and `habit_logs`
  (habit, local `day`, `count`; unique per habit and day; a count of 0 is no row). CHECK
  constraints keep each schedule's field present exactly when it is used.
- **Logging is `PUT /habits/{id}/logs/{day}` with an absolute count.** It is idempotent, so a
  double click or a retry can't double count. The UI's tick, +1 and −1 all compute the new
  count and send it, updating the habit list and the dashboard optimistically. Days from today
  back to 7 days ago can be edited (`habit_day_out_of_range`); archived habits can't
  (`habit_archived`). Every change writes an `activity_log` row (`count@<day>: [old, new]`).
- **Streaks and adherence are pure functions** (`habits/stats.py`) of local dates and are
  never stored. A day is done when its count reaches the target. Today never counts against a
  habit. Daily and weekday streaks count scheduled days and skip the others. Weekly habits
  count streaks in Mon–Sun weeks and measure adherence over whole weeks, capped at N per week.
  The first week asks for min(N, the days left in that week).
  A habit's start is the day it was created, or its earliest back-filled day if that is earlier.
- **Habits count toward goal health.** `goals.stats_hooks.habit_adherence_by_goal` (registered
  by `habits`, ADR 0001) returns the mean 30-day adherence of a goal's active habits. Goal
  health is the worse of the timeline health and the habit health (≥ 80% on track, ≥ 60% at
  risk, below that off track). A goal with no target date gets its health from its habits
  alone. `GoalOut.habit_adherence` shows the number. Deleting a goal unlinks its habits
  (a `goal_deleted_listeners` entry).
- **Dashboard:** `TodayOut.habits` (`HabitsToday`) lists the habits on today's list: daily
  habits, weekday habits scheduled today, and weekly habits whose quota wasn't met before
  today. It also gives done and total counts. It backs the new `habits` widget.

## Consequences
- The planner, calendar and sessions are untouched: habits never become blocks.
- Loading a user's habits reads all of their logs, at most one row per habit per day. That is
  fine for a single user, and it keeps long streaks exact. If it ever gets slow, cap the read
  at the 90-day window plus the current streak.
- P3.5 analytics can read `habit_logs` directly. Habit reminders wait for Phase 6
  notifications.
