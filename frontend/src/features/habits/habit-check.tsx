"use client";

import { Check, Flame, Minus } from "lucide-react";

import { cn } from "@/lib/utils";

import { useSetLog, type Habit } from "./api";
import { nextCount, scheduleLabel, streakLabel } from "./grid";

const CIRCLE =
  "flex size-7 shrink-0 items-center justify-center rounded-full border-2 transition-colors focus-visible:ring-2 focus-visible:ring-ring/40 focus-visible:outline-none";

/** Today's tick for a habit, always the same size so lists line up: a check box for a
 * single tick, a counter circle ("3/8") that adds one per press otherwise. */
export function HabitCheck({ habit: h, today }: { habit: Habit; today: string }) {
  const setLog = useSetLog();
  const count = h.today_count;
  const set = (n: number) => setLog.mutate({ id: h.id, day: today, count: n, today });
  const tone = h.done_today ? "border-success bg-success text-white" : "border-border hover:border-success";

  if (h.target_count === 1) {
    return (
      <button
        type="button"
        role="checkbox"
        aria-checked={h.done_today}
        aria-label={`${h.name} done today`}
        onClick={() => set(nextCount(count, 1))}
        className={cn(CIRCLE, tone)}
      >
        {h.done_today ? <Check className="size-4" strokeWidth={3} aria-hidden /> : null}
      </button>
    );
  }
  return (
    <button
      type="button"
      aria-label={`One more ${h.name} (${count} of ${h.target_count} today)`}
      title="Add one"
      onClick={() => set(count + 1)}
      className={cn(CIRCLE, tone, "text-[10px] leading-none font-semibold tabular-nums")}
    >
      {count}/{h.target_count}
    </button>
  );
}

/** Takes one off today's count of a counted habit (shown once there is something to undo). */
export function HabitUndo({ habit: h, today }: { habit: Habit; today: string }) {
  const setLog = useSetLog();
  if (h.target_count === 1 || h.today_count === 0) return null;
  return (
    <button
      type="button"
      aria-label={`One less ${h.name}`}
      title="Take one off"
      onClick={() => setLog.mutate({ id: h.id, day: today, count: h.today_count - 1, today })}
      className="flex size-7 shrink-0 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
    >
      <Minus className="size-3.5" aria-hidden />
    </button>
  );
}

/** One line for a habit on a list: tick, name, schedule and streak. */
export function HabitLine({ habit: h, today }: { habit: Habit; today: string }) {
  return (
    <li className="flex items-center gap-3 py-2">
      <HabitCheck habit={h} today={today} />
      <span className="min-w-0 flex-1">
        <span className={cn("block truncate text-sm", h.done_today && "text-muted line-through")}>{h.name}</span>
        <span className="block truncate text-xs text-muted">
          {scheduleLabel(h)}
          {h.schedule === "weekly" ? ` · ${h.week_done} of ${h.times_per_week} this week` : ""}
        </span>
      </span>
      {h.streak ? (
        <span className="flex shrink-0 items-center gap-1 text-xs text-muted" title="Current streak">
          <Flame className="size-3.5 text-warning" aria-hidden />
          {streakLabel(h)}
        </span>
      ) : null}
      <HabitUndo habit={h} today={today} />
    </li>
  );
}
