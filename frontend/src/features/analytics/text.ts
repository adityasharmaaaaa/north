import type { Relationship } from "./api";

const NOUN: Record<Relationship["x"], string> = {
  deep_work: "deep work",
  tasks_done: "finished tasks",
  sleep: "sleep",
  mood: "mood",
  energy: "energy",
  workout: "exercise",
  spending: "spending",
};

// How each series reads as "more" / "less" in a sentence.
const MORE: Record<Relationship["x"], [string, string]> = {
  deep_work: ["do more deep work", "do less deep work"],
  tasks_done: ["finish more tasks", "finish fewer tasks"],
  sleep: ["sleep more", "sleep less"],
  mood: ["feel better", "feel worse"],
  energy: ["have more energy", "have less energy"],
  workout: ["exercise", "skip exercise"],
  spending: ["spend more", "spend less"],
};

/** "On days you sleep more, you tend to do more deep work." Associations, never causes. */
export function relationSentence(r: Relationship): string {
  const [up] = MORE[r.x];
  const [yUp, yDown] = MORE[r.y];
  const when = r.lag_days === 1 ? "the next day" : "the same day";
  return `On days you ${up}, you tend to ${r.rho > 0 ? yUp : yDown} ${when}.`;
}

export function relationDetail(r: Relationship): string {
  return `${r.strength} association between ${NOUN[r.x]} and ${NOUN[r.y]}, ρ = ${r.rho.toFixed(2)} over ${r.days} days`;
}

export function rupees(paise: number): string {
  return `₹${Math.round(paise / 100).toLocaleString("en-IN")}`;
}

export const WEEKDAY_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** Hours to show in the reliability grid: every hour from the first to the last planned. */
export function hourRange(cells: { hour: number }[]): number[] {
  if (!cells.length) return [];
  const hours = cells.map((c) => c.hour);
  const lo = Math.min(...hours);
  const hi = Math.max(...hours);
  return Array.from({ length: hi - lo + 1 }, (_, i) => lo + i);
}
