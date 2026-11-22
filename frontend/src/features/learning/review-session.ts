import type { S } from "@/lib/api/client";

type QueueCard = S["QueueCard"];

export const RATINGS = [
  { value: 1, label: "Again", key: "again" },
  { value: 2, label: "Hard", key: "hard" },
  { value: 3, label: "Good", key: "good" },
  { value: 4, label: "Easy", key: "easy" },
] as const;

export const RECALL = [
  { value: 1, label: "Forgot", hint: "Back one step" },
  { value: 2, label: "Hazy", hint: "Back one step" },
  { value: 3, label: "Okay", hint: "Same interval" },
  { value: 4, label: "Good", hint: "Next step" },
  { value: 5, label: "Perfect", hint: "Skip a step" },
] as const;

export type Session = {
  queue: QueueCard[];
  /** End of today: a card due before this comes back in this session. */
  until: string;
  revealed: boolean;
  reviewed: number;
  forgotten: number;
};

export function startSession(q: S["ReviewQueue"]): Session {
  return { queue: q.cards, until: q.until, revealed: false, reviewed: 0, forgotten: 0 };
}

export function reveal(s: Session): Session {
  return s.queue.length ? { ...s, revealed: true } : s;
}

/** Drop the rated card from the front; if its new due time is still today (Again, or a
 * learning step) it goes to the back of the queue. */
export function afterRating(s: Session, rated: QueueCard, rating: number): Session {
  const rest = s.queue.filter((c) => c.id !== rated.id);
  const again = new Date(rated.due) < new Date(s.until);
  return {
    ...s,
    queue: again ? [...rest, rated] : rest,
    revealed: false,
    reviewed: s.reviewed + 1,
    forgotten: s.forgotten + (rating === 1 ? 1 : 0),
  };
}

/** A compact "comes back in" label: <1m, 10m, 5h, 3d, 2mo, 1.5y. */
export function intervalLabel(fromIso: string, toIso: string): string {
  const minutes = (new Date(toIso).getTime() - new Date(fromIso).getTime()) / 60_000;
  if (minutes < 1) return "<1m";
  if (minutes < 60) return `${Math.round(minutes)}m`;
  const hours = minutes / 60;
  if (hours < 24) return `${Math.round(hours)}h`;
  const days = hours / 24;
  if (days < 30) return `${Math.round(days)}d`;
  if (days < 365) return `${Math.round(days / 30)}mo`;
  const years = days / 365;
  return `${years < 10 ? Math.round(years * 10) / 10 : Math.round(years)}y`;
}

/** Parse "1, 3, 7, 14" into a revision ladder, or explain what's wrong. */
export function parseIntervals(text: string): { ok: true; value: number[] } | { ok: false; error: string } {
  const parts = text
    .split(/[\s,]+/)
    .map((p) => p.trim())
    .filter(Boolean);
  if (!parts.length) return { ok: false, error: "Enter at least one interval." };
  if (parts.length > 12) return { ok: false, error: "At most 12 steps." };
  const value = parts.map(Number);
  if (value.some((n) => !Number.isInteger(n) || n < 1 || n > 365))
    return { ok: false, error: "Each interval is a whole number of days, 1 to 365." };
  if (value.some((n, i) => i > 0 && n <= value[i - 1]!)) return { ok: false, error: "Intervals must increase." };
  return { ok: true, value };
}
