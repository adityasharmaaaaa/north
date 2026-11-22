import type { S } from "@/lib/api/client";

export const MOOD_LABELS = ["Awful", "Low", "Okay", "Good", "Great"];
export const ENERGY_LABELS = ["Drained", "Tired", "Steady", "Energetic", "Charged"];

export const PROMPTS: {
  key: "accomplished" | "learned" | "challenges" | "grateful" | "thoughts";
  label: string;
  hint: string;
}[] = [
  { key: "accomplished", label: "What I accomplished", hint: "Work shipped, things finished, progress made." },
  { key: "learned", label: "What I learned", hint: "An idea, a fix, a fact worth keeping." },
  { key: "challenges", label: "Challenges", hint: "What got in the way, and what you'd change." },
  { key: "grateful", label: "Grateful for", hint: "People, moments, small wins." },
  { key: "thoughts", label: "Thoughts", hint: "Anything else on your mind." },
];

/** Adds days to a yyyy-MM-dd calendar date (no timezone involved). */
export function addDays(day: string, n: number): string {
  const [y, m, d] = day.split("-").map(Number);
  const t = new Date(Date.UTC(y!, m! - 1, d! + n));
  return t.toISOString().slice(0, 10);
}

/** One point per day from `end - days + 1` to `end`, null where nothing was written. */
export function fillSeries(series: S["MoodPoint"][], end: string, days: number): S["MoodPoint"][] {
  const byDay = new Map(series.map((p) => [p.day, p]));
  return Array.from({ length: days }, (_, i) => {
    const day = addDays(end, i - days + 1);
    return byDay.get(day) ?? { day, mood: null, energy: null };
  });
}

/** "Sat 22 Nov" for a yyyy-MM-dd date. */
export function dayLabel(day: string, pattern: "long" | "short" = "long"): string {
  const [y, m, d] = day.split("-").map(Number);
  const date = new Date(Date.UTC(y!, m! - 1, d!));
  return date.toLocaleDateString("en-GB", {
    timeZone: "UTC",
    weekday: pattern === "long" ? "long" : "short",
    day: "numeric",
    month: pattern === "long" ? "long" : "short",
    ...(pattern === "long" ? { year: "numeric" } : {}),
  });
}

export type Draft = Omit<S["JournalIn"], "priority_task_ids"> & { priority_task_ids: string[] };

export function draftFrom(entry: S["JournalEntryOut"]): Draft {
  return {
    accomplished: entry.accomplished ?? "",
    learned: entry.learned ?? "",
    challenges: entry.challenges ?? "",
    grateful: entry.grateful ?? "",
    thoughts: entry.thoughts ?? "",
    mood: entry.mood,
    energy: entry.energy,
    priority_task_ids: entry.priorities.map((t) => t.id),
  };
}

export function sameDraft(a: Draft, b: Draft): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}
