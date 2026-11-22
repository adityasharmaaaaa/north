import { localDate } from "@/lib/time";

interface Timed {
  action: string;
  start_at?: string | null;
  end_at?: string | null;
  accepted: boolean;
}

export interface DayGroup<T> {
  day: string; // yyyy-MM-dd in the user's timezone
  items: T[];
  minutes: number; // accepted minutes that day
}

export function itemMinutes(item: Timed): number {
  if (!item.start_at || !item.end_at) return 0;
  return Math.round((Date.parse(item.end_at) - Date.parse(item.start_at)) / 60_000);
}

/** New blocks grouped by local day, in time order, with each day's accepted total. */
export function groupByDay<T extends Timed>(items: T[], tz: string): DayGroup<T>[] {
  const days = new Map<string, DayGroup<T>>();
  const creates = items
    .filter((i) => i.action === "create" && i.start_at)
    .sort((a, b) => Date.parse(a.start_at!) - Date.parse(b.start_at!));
  for (const item of creates) {
    const day = localDate(tz, item.start_at!);
    const group = days.get(day) ?? { day, items: [], minutes: 0 };
    group.items.push(item);
    if (item.accepted) group.minutes += itemMinutes(item);
    days.set(day, group);
  }
  return [...days.values()];
}
