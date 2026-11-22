import { describe, expect, it } from "vitest";

import { reflectionFromForm } from "@/features/focus/reflection";
import { breakMinutes, clock, focusedSeconds, timerView, type FocusSession } from "@/features/focus/timer";

const T0 = Date.parse("2026-11-23T04:00:00Z");
const at = (min: number) => new Date(T0 + min * 60_000).toISOString();
const now = (min: number) => T0 + min * 60_000;
const cfg = { work: 25, shortBreak: 5, longBreak: 15, longEvery: 4 };

const session = (over: Partial<FocusSession> = {}): FocusSession =>
  ({
    id: "s1",
    task_id: null,
    calendar_event_id: null,
    status: "in_progress",
    actual_start_at: at(0),
    actual_end_at: null,
    actual_minutes: null,
    notes: null,
    created_at: at(0),
    needs_review: false,
    mode: "stopwatch",
    target_minutes: null,
    paused_at: null,
    paused_seconds: 0,
    interval_started_at: at(0),
    cycles: 0,
    ...over,
  }) as FocusSession;

describe("focus timer", () => {
  it("excludes pauses, including one still running", () => {
    expect(focusedSeconds(session({ paused_seconds: 300 }), now(30))).toBe(25 * 60);
    expect(focusedSeconds(session({ paused_at: at(20) }), now(30))).toBe(20 * 60);
    expect(focusedSeconds(session({ actual_start_at: null }), now(30))).toBe(0);
  });

  it("stopwatch counts up and shows paused", () => {
    expect(timerView(session(), now(12), cfg)).toMatchObject({ phase: "focus", seconds: 720, progress: null });
    expect(timerView(session({ paused_at: at(12) }), now(15), cfg)).toMatchObject({ phase: "paused", seconds: 720 });
  });

  it("countdown counts down, then into overtime", () => {
    const s = session({ mode: "countdown", target_minutes: 30 });
    expect(timerView(s, now(10), cfg)).toMatchObject({ phase: "focus", seconds: 1200 });
    expect(timerView(s, now(10), cfg).progress).toBeCloseTo(1 / 3);
    expect(timerView(s, now(32), cfg)).toMatchObject({ phase: "overtime", seconds: 120, label: "Over time" });
  });

  it("pomodoro: a round, its end, a short break, then a long one every 4th round", () => {
    const s = session({ mode: "pomodoro", target_minutes: 25 });
    expect(timerView(s, now(5), cfg)).toMatchObject({
      phase: "focus",
      seconds: 1200,
      label: "Round 1",
      roundDone: false,
    });
    expect(timerView(s, now(25), cfg)).toMatchObject({ seconds: 0, roundDone: true });

    const onBreak = session({ mode: "pomodoro", target_minutes: 25, cycles: 1, paused_at: at(25) });
    expect(timerView(onBreak, now(27), cfg)).toMatchObject({ phase: "break", seconds: 180, label: "Short break" });
    expect(timerView(onBreak, now(31), cfg)).toMatchObject({ phase: "break_over", label: "Break's over" });

    const long = session({ mode: "pomodoro", target_minutes: 25, cycles: 4, paused_at: at(100) });
    expect(timerView(long, now(105), cfg)).toMatchObject({ phase: "break", seconds: 600, label: "Long break" });

    // The next round is timed from its own start, not the session's.
    const round2 = session({ mode: "pomodoro", target_minutes: 25, cycles: 1, interval_started_at: at(30) });
    expect(timerView(round2, now(40), cfg)).toMatchObject({ label: "Round 2", seconds: 900 });
  });

  it("picks break lengths", () => {
    expect([1, 2, 3, 4, 5, 8].map((c) => breakMinutes(c, cfg))).toEqual([5, 5, 5, 15, 5, 15]);
  });

  it("formats the clock", () => {
    expect(clock(75)).toBe("01:15");
    expect(clock(3725)).toBe("1:02:05");
    expect(clock(-3)).toBe("00:00");
  });
});

describe("reflection form", () => {
  it("records only what was answered", () => {
    const f = new FormData();
    f.set("focus_rating", "8");
    f.set("distractions", "");
    f.set("work_done", "  Finished chapter 3 ");
    f.set("distraction_notes", "   ");
    expect(reflectionFromForm(f)).toEqual({
      status: "completed",
      focus_rating: 8,
      distractions: null,
      distraction_notes: null,
      difficulty: null,
      productivity: null,
      work_done: "Finished chapter 3",
    });
    f.set("partial", "on");
    expect(reflectionFromForm(f).status).toBe("partial");
  });
});
