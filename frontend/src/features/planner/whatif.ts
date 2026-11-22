import { addDays, format, parseISO } from "date-fns";

import { localDate } from "@/lib/time";

interface GoalRow {
  goal: { id: string; title: string };
  unplaced_minutes: number;
  finish_at?: string | null;
  on_track?: boolean | null;
}

export interface GoalDelta {
  id: string;
  title: string;
  before: GoalRow | null;
  after: GoalRow | null;
  /** Minutes the finish moves (positive = later); null when either side has no finish. */
  shiftMinutes: number | null;
  /** True when the scenario turns an on-track goal into an off-track one. */
  slips: boolean;
}

/** The next `n` local days (today first) as yyyy-MM-dd plus a short label. */
export function nextDays(tz: string, n: number, now?: string): { iso: string; label: string }[] {
  const today = parseISO(localDate(tz, now));
  return Array.from({ length: n }, (_, i) => {
    const d = addDays(today, i);
    return { iso: format(d, "yyyy-MM-dd"), label: i === 0 ? "Today" : format(d, "EEE d") };
  });
}

/** Line up baseline and scenario per goal, worst slips first. */
export function compareGoals(before: GoalRow[], after: GoalRow[] | null): GoalDelta[] {
  const ids = new Map<string, string>();
  for (const g of [...before, ...(after ?? [])]) ids.set(g.goal.id, g.goal.title);
  const out: GoalDelta[] = [];
  for (const [id, title] of ids) {
    const b = before.find((g) => g.goal.id === id) ?? null;
    const a = after?.find((g) => g.goal.id === id) ?? null;
    const shiftMinutes =
      b?.finish_at && a?.finish_at ? Math.round((Date.parse(a.finish_at) - Date.parse(b.finish_at)) / 60_000) : null;
    out.push({ id, title, before: b, after: a, shiftMinutes, slips: b?.on_track === true && a?.on_track === false });
  }
  const weight = (d: GoalDelta) => (d.slips ? 1e9 : 0) + (d.after?.unplaced_minutes ?? d.before?.unplaced_minutes ?? 0);
  return out.sort((x, y) => weight(y) - weight(x) || x.title.localeCompare(y.title));
}

/** "3 h later", "45 min earlier", "same" */
export function shiftLabel(minutes: number | null): string {
  if (minutes === null) return "";
  if (Math.abs(minutes) < 15) return "same";
  const abs = Math.abs(minutes);
  const amount = abs >= 1440 ? `${Math.round(abs / 1440)} d` : abs >= 60 ? `${Math.round(abs / 60)} h` : `${abs} min`;
  return `${amount} ${minutes > 0 ? "later" : "earlier"}`;
}
