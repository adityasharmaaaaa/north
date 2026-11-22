import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { FitnessToday, WorkoutExercise, WorkoutSet } from "@/features/fitness/api";
import { FitnessSummary } from "@/features/fitness/fitness-panel";
import {
  draftToSet,
  fmtDuration,
  fmtPace,
  nextSetDraft,
  parseDuration,
  remainingFromLastTime,
  setLabel,
} from "@/features/fitness/format";
import { RunsCard } from "@/features/fitness/today-cards";
import { api } from "@/lib/api/client";

afterEach(() => vi.restoreAllMocks());

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const set = (over: Partial<WorkoutSet> = {}): WorkoutSet => ({
  id: "s",
  workout_id: "w0",
  exercise_id: "e1",
  position: 1,
  reps: 5,
  weight_kg: 80,
  rpe: null,
  duration_s: null,
  records: [],
  ...over,
});

const block = (over: Partial<WorkoutExercise> = {}): WorkoutExercise => ({
  exercise: { id: "e1", name: "Bench press", muscle_group: "chest", kind: "strength", archived_at: null, set_count: 3 },
  sets: [],
  target_sets: null,
  target_reps: null,
  target_weight_kg: null,
  last_time: null,
  ...over,
});

function today(over: Partial<FitnessToday> = {}): FitnessToday {
  return {
    date: "2026-11-22",
    targets: {
      weekly_workout_target: 4,
      weekly_run_km_target: null,
      daily_kcal_target: 2400,
      daily_protein_g_target: 140,
      daily_water_ml_target: 3000,
      workout_goal_id: null,
      workout_goal: null,
    },
    week_workouts: 2,
    week_run_km: 7.5,
    workouts: [],
    runs: [],
    meals: [],
    totals: { kcal: 1200, protein_g: 70, carbs_g: 120, fat_g: 40 },
    water_ml: 1500,
    body: {
      day: "2026-11-22",
      weight_kg: null,
      sleep_minutes: null,
      measurements: null,
      recovery_notes: null,
      exists: false,
    },
    open_workout: null,
    ...over,
  };
}

describe("durations and pace", () => {
  it("formats and parses m:ss and h:mm:ss", () => {
    expect(fmtDuration(298)).toBe("4:58");
    expect(fmtDuration(3723)).toBe("1:02:03");
    expect(fmtPace(300)).toBe("5:00 /km");
    expect(parseDuration("25")).toBe(1500);
    expect(parseDuration("27:30")).toBe(1650);
    expect(parseDuration("1:02:03")).toBe(3723);
    expect(parseDuration("5:75")).toBeNull();
    expect(parseDuration("abc")).toBeNull();
    expect(parseDuration("0")).toBeNull();
  });
});

describe("set prefill", () => {
  const last = {
    workout_id: "w0",
    day: "2026-11-19",
    sets: [
      set({ id: "a", weight_kg: 80 }),
      set({ id: "b", weight_kg: 82.5 }),
      set({ id: "c", reps: 4, weight_kg: 85 }),
    ],
  };

  it("uses the same set from last time first", () => {
    expect(nextSetDraft(block({ last_time: last }))).toEqual({ reps: "5", weight: "80", duration: "" });
    expect(nextSetDraft(block({ last_time: last, sets: [set(), set()] }))).toEqual({
      reps: "4",
      weight: "85",
      duration: "",
    });
    expect(remainingFromLastTime(block({ last_time: last, sets: [set()] })).map((s) => s.id)).toEqual(["b", "c"]);
  });

  it("then the set just logged, then the routine target", () => {
    const fourth = block({ last_time: last, sets: [set(), set(), set({ reps: 3, weight_kg: 90 })] });
    expect(nextSetDraft(fourth)).toEqual({ reps: "3", weight: "90", duration: "" });
    expect(nextSetDraft(block({ target_reps: 8, target_weight_kg: 60 }))).toEqual({
      reps: "8",
      weight: "60",
      duration: "",
    });
    expect(nextSetDraft(block())).toEqual({ reps: "", weight: "", duration: "" });
  });

  it("validates a draft into a request body", () => {
    expect(draftToSet({ reps: "5", weight: "82.5", duration: "" }, "strength")).toEqual({
      ok: true,
      body: { reps: 5, weight_kg: 82.5, duration_s: null },
    });
    expect(draftToSet({ reps: "", weight: "", duration: "20:00" }, "cardio")).toEqual({
      ok: true,
      body: { reps: null, weight_kg: null, duration_s: 1200 },
    });
    expect(draftToSet({ reps: "", weight: "60", duration: "" }, "strength")).toEqual({
      ok: false,
      error: "Enter reps.",
    });
    expect(draftToSet({ reps: "2.5", weight: "", duration: "" }, "strength").ok).toBe(false);
    expect(setLabel(set({ reps: 10, weight_kg: null }))).toBe("10 reps");
    expect(setLabel(set({ rpe: 8 }))).toBe("5 × 80 kg · RPE 8");
  });
});

describe("FitnessSummary", () => {
  it("shows the week and today against targets and adds water", async () => {
    const put = vi.spyOn(api, "PUT").mockResolvedValue({
      data: { day: "2026-11-22", ml: 1750 },
      response: new Response(),
    } as never);
    wrap(<FitnessSummary today={today()} />);
    expect(screen.getByText("2 / 4")).toBeInTheDocument();
    expect(screen.getByText("7.5 km")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Protein against target" })).toHaveAttribute("aria-valuenow", "50");
    expect(screen.getByText("1.5 / 3 L")).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: /250 ml water/ }));
    expect(put).toHaveBeenCalledWith("/api/v1/fitness/water/{day}", {
      params: { path: { day: "2026-11-22" } },
      body: { ml: 1750 },
    });
  });
});

describe("RunsCard", () => {
  it("logs a run from km and mm:ss, and refuses a bad time", async () => {
    const post = vi.spyOn(api, "POST").mockResolvedValue({
      data: {
        id: "r1",
        day: "2026-11-22",
        distance_m: 5000,
        duration_s: 1650,
        notes: null,
        pace_s_per_km: 330,
        records: [],
      },
      response: new Response(),
    } as never);
    wrap(<RunsCard today={today()} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Distance km"), "5");
    await user.type(screen.getByLabelText("Time"), "27:75");
    await user.click(screen.getByRole("button", { name: "Log run" }));
    expect(await screen.findByText(/Enter the time/)).toBeInTheDocument();
    expect(post).not.toHaveBeenCalled();
    await user.clear(screen.getByLabelText("Time"));
    await user.type(screen.getByLabelText("Time"), "27:30");
    await user.click(screen.getByRole("button", { name: "Log run" }));
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith("/api/v1/fitness/runs", {
        body: { day: "2026-11-22", distance_m: 5000, duration_s: 1650 },
      }),
    );
  });
});
