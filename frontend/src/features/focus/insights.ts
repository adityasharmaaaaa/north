import { format, parseISO } from "date-fns";

import type { S } from "@/lib/api/client";

export type FocusAnalytics = S["FocusAnalytics"];
export type HeatCell = S["HeatCell"];
export type HeatMetric = "minutes" | "rating";

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** Hours shown on the heatmap: at least 06:00–22:00, widened to any hour with focus. */
export function hourSpan(cells: HeatCell[]): number[] {
  const hours = cells.map((c) => c.hour);
  const from = Math.min(6, ...hours);
  const to = Math.max(22, ...hours);
  return Array.from({ length: to - from + 1 }, (_, i) => from + i);
}

export function hourLabel(h: number): string {
  if (h === 0) return "12am";
  if (h === 12) return "12pm";
  return h < 12 ? `${h}am` : `${h - 12}pm`;
}

/** 7 × 24 lookup of cells by weekday and hour. */
export function cellIndex(cells: HeatCell[]): Map<string, HeatCell> {
  return new Map(cells.map((c) => [`${c.weekday}:${c.hour}`, c]));
}

/** Intensity 0..1 of a cell for the chosen metric. Minutes scale to the busiest cell;
 * ratings scale from 1 to 10 so a single rated hour still reads honestly. */
export function heatLevel(cell: HeatCell | undefined, metric: HeatMetric, maxMinutes: number): number {
  if (!cell) return 0;
  if (metric === "minutes") return maxMinutes ? cell.minutes / maxMinutes : 0;
  return cell.avg_rating == null ? 0 : (cell.avg_rating - 1) / 9 || 0.02;
}

export function weekLabel(iso: string): string {
  return format(parseISO(iso), "d MMM");
}

/** Kept blocks out of resolved blocks across the window, or null with none resolved. */
export function keptRate(weekly: S["FocusWeek"][]): { kept: number; resolved: number; rate: number | null } {
  const kept = weekly.reduce((s, w) => s + w.blocks_kept, 0);
  const resolved = weekly.reduce((s, w) => s + w.blocks_resolved, 0);
  return { kept, resolved, rate: resolved ? kept / resolved : null };
}

/** Bars show every label for short windows and thin them out for long ones. */
export function labelEvery(weeks: number): number {
  return weeks <= 8 ? 1 : weeks <= 16 ? 2 : 4;
}
