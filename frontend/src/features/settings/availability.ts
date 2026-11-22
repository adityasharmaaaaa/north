import type { S } from "@/lib/api/client";

export type Window = S["AvailabilityWindowIn"];

const hhmm = (t: string) => t.slice(0, 5);

/** Overlapping windows on the same weekday (the API rejects these too). */
export function findOverlap(windows: Window[]): number | null {
  for (let day = 0; day < 7; day++) {
    const ws = windows
      .filter((w) => w.weekday === day)
      .sort((a, b) => hhmm(a.start_time).localeCompare(hhmm(b.start_time)));
    for (let i = 1; i < ws.length; i++) {
      if (hhmm(ws[i]!.start_time) < hhmm(ws[i - 1]!.end_time)) return day;
    }
  }
  return null;
}

export function totalMinutes(windows: Window[]): number {
  return windows.reduce((sum, w) => {
    const [sh, sm] = hhmm(w.start_time).split(":").map(Number);
    const [eh, em] = hhmm(w.end_time).split(":").map(Number);
    return sum + Math.max(0, eh! * 60 + em! - (sh! * 60 + sm!));
  }, 0);
}

export function copyDay(windows: Window[], from: number, to: number[]): Window[] {
  const source = windows.filter((w) => w.weekday === from);
  return [
    ...windows.filter((w) => !to.includes(w.weekday)),
    ...to.flatMap((d) => source.map((w) => ({ ...w, weekday: d }))),
  ];
}
