# 0028 — Cross-domain analytics

**Status:** accepted (Phase 6, P6.5)

## Decision
- **`/analytics`, computed on every read from the owning modules' daily series.** Each
  module gained a small range helper:
  - `sessions.daily_focus`, `minutes_by_task_between` and `planned_outcomes`;
  - `tasks.daily_completed`, `journal.daily_mood`, `fitness.daily_activity` and
    `finance.daily_spend`.
  Days are local days in your timezone, and weeks start on your week start day. Nothing is
  stored.
- **What it shows:**
  - weekly series as small multiples, one measure per chart on its own scale (never two
    scales on one chart);
  - time by life area (a task's area, else its goal's), with active goals' average progress;
  - goal pace: progress against expected, tasks per week, and how late the forecast is;
  - plan reliability: the share of started work blocks kept, by weekday and start hour, as
    a single-hue heat grid;
  - "what moves together".
- **Associations, carefully.**
  - Spearman rank correlation (robust to outliers and to 1–5 scales), only on days where
    both series exist. Counted series (deep work, tasks, workouts, spending) are zero on a
    tracked day without an entry; logged ones (sleep, mood, energy) are absent.
  - A fixed list of questions worth asking (sleep vs deep work, mood and energy; exercise vs
    mood, energy and next-day deep work; and a few more), so it doesn't trawl every pair and
    report chance findings.
  - Shown only with at least 14 paired days and |ρ| ≥ 0.3, at most five, and worded as "on
    days you…, you tend to…", with strength, ρ and n beside it. Never "causes".
- Every chart carries a visually hidden table of its numbers (the existing `ChartFigure`),
  and colours come from tokens only.
