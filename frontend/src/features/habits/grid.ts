import { addDays, differenceInCalendarDays, format, parseISO } from "date-fns";

import type { Habit } from "./api";

/** Past days that can still be ticked or corrected (matches the API's window). */
export const EDIT_WINDOW_DAYS = 7;

const DAY_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** yyyy-MM-dd → 0 (Monday) … 6 (Sunday), the API's weekday numbering. */
export function weekday(day: string): number {
  return (parseISO(day).getDay() + 6) % 7;
}

export function shiftDay(day: string, n: number): string {
  return format(addDays(parseISO(day), n), "yyyy-MM-dd");
}

/** Columns of Mon–Sun weeks, oldest first, ending with the week that holds `today`.
 * Days after today are null (the grid keeps its shape). */
export function gridWeeks(today: string, weeks: number): (string | null)[][] {
  const lastMonday = shiftDay(today, -weekday(today));
  return Array.from({ length: weeks }, (_, w) => {
    const monday = shiftDay(lastMonday, (w - weeks + 1) * 7);
    return Array.from({ length: 7 }, (_, d) => {
      const day = shiftDay(monday, d);
      return day > today ? null : day;
    });
  });
}

export function canEdit(day: string, today: string): boolean {
  const back = differenceInCalendarDays(parseISO(today), parseISO(day));
  return back >= 0 && back <= EDIT_WINDOW_DAYS;
}

export function scheduledOn(h: Pick<Habit, "schedule" | "weekdays">, day: string): boolean {
  return h.schedule !== "weekdays" || (h.weekdays ?? []).includes(weekday(day));
}

export type CellState = "done" | "partial" | "missed" | "rest" | "before";

/** How a past day looks in the grid. A weekly habit has no missed days: any day can count. */
export function cellState(h: Habit, counts: Map<string, number>, day: string, today: string): CellState {
  const count = counts.get(day) ?? 0;
  if (count >= h.target_count) return "done";
  if (count > 0) return "partial";
  if (day < h.start_date) return "before";
  if (!scheduledOn(h, day) || h.schedule === "weekly" || day === today) return "rest";
  return "missed";
}

export function countsOf(h: Habit): Map<string, number> {
  return new Map(h.days.map((d) => [d.day, d.count]));
}

/** Next count when the tick control is pressed: toggles a single tick, otherwise steps
 * up to the target and then back to zero. */
export function nextCount(count: number, target: number): number {
  return count >= target ? 0 : count + 1;
}

export function scheduleLabel(h: Pick<Habit, "schedule" | "times_per_week" | "weekdays" | "target_count">): string {
  const base =
    h.schedule === "weekly"
      ? `${h.times_per_week}× a week`
      : h.schedule === "weekdays"
        ? (h.weekdays ?? []).map((d) => DAY_SHORT[d]).join(", ")
        : "Every day";
  return h.target_count > 1 ? `${base} · ${h.target_count}× a day` : base;
}

export function streakLabel(h: Pick<Habit, "schedule" | "streak">): string {
  const unit = h.schedule === "weekly" ? "week" : "day";
  return `${h.streak} ${unit}${h.streak === 1 ? "" : "s"}`;
}

export function adherenceLabel(value: number | null): string {
  return value == null ? "—" : `${Math.round(value * 100)}%`;
}

export const WEEKDAY_SHORT = DAY_SHORT;
