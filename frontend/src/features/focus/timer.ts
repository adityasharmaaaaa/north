/** Focus timer maths. Pure: everything is derived from the session's server timestamps and
 * a `now`, so the clock survives reloads and agrees across tabs. */

import type { S } from "@/lib/api/client";

export type FocusSession = S["SessionOut"];
export type FocusMode = NonNullable<FocusSession["mode"]>;

export interface PomodoroConfig {
  work: number;
  shortBreak: number;
  longBreak: number;
  longEvery: number;
}

export type Phase = "focus" | "paused" | "break" | "break_over" | "overtime";

export interface TimerView {
  phase: Phase;
  /** Seconds to show: remaining for countdowns and breaks, elapsed otherwise. */
  seconds: number;
  /** Total focused seconds (pauses and breaks excluded). */
  focused: number;
  /** 0..1 through the current countdown, round or break; null for a stopwatch. */
  progress: number | null;
  label: string;
  /** The current pomodoro round has run its length: time to start the break. */
  roundDone: boolean;
}

const ms = (iso: string | null | undefined) => (iso ? Date.parse(iso) : null);

export function focusedSeconds(s: FocusSession, now: number): number {
  const start = ms(s.actual_start_at);
  if (start === null) return 0;
  const end = ms(s.actual_end_at) ?? now;
  const pausedAt = ms(s.paused_at);
  let paused = s.paused_seconds;
  if (pausedAt !== null && s.status === "in_progress") paused += Math.floor((now - pausedAt) / 1000);
  return Math.max(0, Math.floor((end - start) / 1000) - paused);
}

/** Which break follows the round just finished: every `longEvery`-th one is long. */
export function breakMinutes(cycles: number, cfg: PomodoroConfig): number {
  return cycles > 0 && cycles % cfg.longEvery === 0 ? cfg.longBreak : cfg.shortBreak;
}

export function timerView(s: FocusSession, now: number, cfg: PomodoroConfig): TimerView {
  const focused = focusedSeconds(s, now);
  const pausedAt = ms(s.paused_at);
  const base = { focused, roundDone: false };

  if (s.mode === "pomodoro") {
    const round = s.cycles + 1;
    if (pausedAt !== null) {
      const len = breakMinutes(s.cycles, cfg) * 60;
      const left = len - Math.floor((now - pausedAt) / 1000);
      const kind = s.cycles > 0 && s.cycles % cfg.longEvery === 0 ? "Long" : "Short";
      return left > 0
        ? { ...base, phase: "break", seconds: left, progress: 1 - left / len, label: `${kind} break` }
        : { ...base, phase: "break_over", seconds: 0, progress: 1, label: "Break's over" };
    }
    const len = (s.target_minutes ?? cfg.work) * 60;
    const started = ms(s.interval_started_at) ?? ms(s.actual_start_at) ?? now;
    const left = len - Math.floor((now - started) / 1000);
    return {
      ...base,
      phase: "focus",
      seconds: Math.max(0, left),
      progress: Math.min(1, 1 - left / len),
      label: `Round ${round}`,
      roundDone: left <= 0,
    };
  }

  if (pausedAt !== null) {
    const seconds = s.mode === "countdown" ? Math.max(0, (s.target_minutes ?? 0) * 60 - focused) : focused;
    return { ...base, phase: "paused", seconds, progress: null, label: "Paused" };
  }

  if (s.mode === "countdown" && s.target_minutes) {
    const len = s.target_minutes * 60;
    const left = len - focused;
    return left > 0
      ? { ...base, phase: "focus", seconds: left, progress: focused / len, label: "Focus" }
      : { ...base, phase: "overtime", seconds: -left, progress: 1, label: "Over time" };
  }
  return { ...base, phase: "focus", seconds: focused, progress: null, label: "Focus" };
}

/** 75 → "01:15"; 3725 → "1:02:05". */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(sec)}` : `${pad(m)}:${pad(sec)}`;
}

export function pomodoroConfig(settings?: S["SettingsOut"] | null): PomodoroConfig {
  return {
    work: settings?.pomodoro_work_minutes ?? 25,
    shortBreak: settings?.pomodoro_short_break_minutes ?? 5,
    longBreak: settings?.pomodoro_long_break_minutes ?? 15,
    longEvery: settings?.pomodoro_long_break_every ?? 4,
  };
}
