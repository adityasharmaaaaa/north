import { addDays, differenceInCalendarDays, format, parseISO, startOfISOWeek } from "date-fns";

/** One dated thing on a project's timeline: a milestone of one of its goals, or a task. */
export interface TimelineItem {
  id: string;
  kind: "milestone" | "task" | "bug";
  title: string;
  /** Local calendar date, YYYY-MM-DD. */
  date: string;
  done: boolean;
}

export interface PlacedItem extends TimelineItem {
  /** Position across the range, 0 (start) to 1 (end). */
  x: number;
}

export interface Timeline {
  start: string;
  end: string;
  /** Monday of each week in the range, YYYY-MM-DD. */
  weeks: string[];
  todayX: number;
  milestones: PlacedItem[];
  tasks: PlacedItem[];
}

const ymd = (d: Date) => format(d, "yyyy-MM-dd");

/** Lay items out over whole Monday-to-Sunday weeks covering every item and today, at least
 * `minWeeks` long, with today's week first when nothing is earlier. Pure: `today` is passed in. */
export function buildTimeline(items: TimelineItem[], today: string, minWeeks = 8): Timeline {
  const days = [today, ...items.map((i) => i.date)].map((d) => parseISO(d));
  const first = startOfISOWeek(new Date(Math.min(...days.map((d) => d.getTime()))));
  const lastDay = new Date(Math.max(...days.map((d) => d.getTime())));
  let weeks = Math.floor(differenceInCalendarDays(lastDay, first) / 7) + 1;
  weeks = Math.max(weeks, minWeeks);
  const end = addDays(first, weeks * 7);
  const span = weeks * 7;
  // Centre each item in its day.
  const at = (d: string) => (differenceInCalendarDays(parseISO(d), first) + 0.5) / span;
  const placed = [...items]
    .sort((a, b) => a.date.localeCompare(b.date) || a.title.localeCompare(b.title))
    .map((i) => ({ ...i, x: at(i.date) }));
  return {
    start: ymd(first),
    end: ymd(end),
    weeks: Array.from({ length: weeks }, (_, i) => ymd(addDays(first, i * 7))),
    todayX: at(today),
    milestones: placed.filter((i) => i.kind === "milestone"),
    tasks: placed.filter((i) => i.kind !== "milestone"),
  };
}
