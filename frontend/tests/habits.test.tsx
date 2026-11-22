import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { withCount, type Habit } from "@/features/habits/api";
import {
  canEdit,
  cellState,
  countsOf,
  gridWeeks,
  nextCount,
  scheduleLabel,
  streakLabel,
  weekday,
} from "@/features/habits/grid";
import { HabitCheck, HabitUndo } from "@/features/habits/habit-check";
import { api } from "@/lib/api/client";

afterEach(() => vi.restoreAllMocks());

const TODAY = "2026-11-22"; // a Sunday

function habit(over: Partial<Habit> = {}): Habit {
  return {
    id: "h1",
    name: "Stretch",
    description: null,
    area_id: null,
    goal_id: null,
    goal: null,
    schedule: "daily",
    times_per_week: null,
    weekdays: null,
    target_count: 1,
    archived_at: null,
    created_at: "2026-11-01T00:00:00Z",
    start_date: "2026-11-01",
    today_count: 0,
    done_today: false,
    on_today_list: true,
    week_done: 0,
    streak: 0,
    adherence_30: null,
    adherence_90: null,
    days: [],
    ...over,
  };
}

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

describe("habit grid", () => {
  it("lays out Mon–Sun weeks ending with this week", () => {
    expect(weekday(TODAY)).toBe(6);
    expect(weekday("2026-11-16")).toBe(0);
    const weeks = gridWeeks("2026-11-19", 2); // a Thursday
    expect(weeks).toHaveLength(2);
    expect(weeks[0]![0]).toBe("2026-11-09");
    expect(weeks[1]![3]).toBe("2026-11-19");
    expect(weeks[1]!.slice(4)).toEqual([null, null, null]); // days after today
  });

  it("allows edits today and 7 days back only", () => {
    expect(canEdit(TODAY, TODAY)).toBe(true);
    expect(canEdit("2026-11-15", TODAY)).toBe(true);
    expect(canEdit("2026-11-14", TODAY)).toBe(false);
    expect(canEdit("2026-11-23", TODAY)).toBe(false);
  });

  it("colours cells by schedule, target and start", () => {
    const h = habit({ schedule: "weekdays", weekdays: [0, 2], target_count: 2, start_date: "2026-11-10" });
    const counts = new Map([
      ["2026-11-16", 2],
      ["2026-11-18", 1],
    ]);
    expect(cellState(h, counts, "2026-11-16", TODAY)).toBe("done");
    expect(cellState(h, counts, "2026-11-18", TODAY)).toBe("partial");
    expect(cellState(h, counts, "2026-11-11", TODAY)).toBe("missed"); // a Wednesday
    expect(cellState(h, counts, "2026-11-12", TODAY)).toBe("rest"); // not scheduled
    expect(cellState(h, counts, "2026-11-09", TODAY)).toBe("before");
    // Weekly habits never show a missed day; today is still open.
    expect(cellState(habit({ schedule: "weekly", times_per_week: 3 }), new Map(), "2026-11-11", TODAY)).toBe("rest");
    expect(cellState(habit(), new Map(), TODAY, TODAY)).toBe("rest");
  });

  it("cycles counts and labels schedules", () => {
    expect(nextCount(0, 1)).toBe(1);
    expect(nextCount(1, 1)).toBe(0);
    expect(nextCount(2, 3)).toBe(3);
    expect(nextCount(3, 3)).toBe(0);
    expect(scheduleLabel(habit())).toBe("Every day");
    expect(scheduleLabel(habit({ schedule: "weekly", times_per_week: 3, target_count: 2 }))).toBe(
      "3× a week · 2× a day",
    );
    expect(scheduleLabel(habit({ schedule: "weekdays", weekdays: [0, 4] }))).toBe("Mon, Fri");
    expect(streakLabel(habit({ streak: 1, schedule: "weekly" }))).toBe("1 week");
    expect(streakLabel(habit({ streak: 4 }))).toBe("4 days");
  });

  it("applies a count locally for the optimistic update", () => {
    const h = habit({ days: [{ day: "2026-11-20", count: 1 }] });
    const ticked = withCount(h, TODAY, 1, TODAY);
    expect(ticked.done_today).toBe(true);
    expect([...countsOf(ticked).keys()]).toEqual(["2026-11-20", TODAY]);
    const cleared = withCount(ticked, "2026-11-20", 0, TODAY);
    expect(cleared.days).toEqual([{ day: TODAY, count: 1 }]);
    expect(cleared.done_today).toBe(true);
  });
});

describe("HabitCheck", () => {
  it("ticks a single-count habit for today", async () => {
    const put = vi.spyOn(api, "PUT").mockResolvedValue({ data: habit({ done_today: true }), response: {} } as never);
    wrap(<HabitCheck habit={habit()} today={TODAY} />);
    const box = screen.getByRole("checkbox", { name: "Stretch done today" });
    expect(box).toHaveAttribute("aria-checked", "false");
    await userEvent.click(box);
    await waitFor(() => expect(put).toHaveBeenCalled());
    const [, opts] = put.mock.calls[0]! as unknown as [string, { params: unknown; body: unknown }];
    expect(opts.params).toEqual({ path: { habit_id: "h1", day: TODAY } });
    expect(opts.body).toEqual({ count: 1 });
  });

  it("steps a counted habit up and down", async () => {
    const put = vi.spyOn(api, "PUT").mockResolvedValue({ data: habit(), response: {} } as never);
    const water = habit({ name: "Water", target_count: 8, today_count: 3 });
    wrap(
      <>
        <HabitCheck habit={water} today={TODAY} />
        <HabitUndo habit={water} today={TODAY} />
      </>,
    );
    const more = screen.getByRole("button", { name: "One more Water (3 of 8 today)" });
    expect(more).toHaveTextContent("3/8");
    await userEvent.click(more);
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect((put.mock.calls[0]![1] as { body: unknown }).body).toEqual({ count: 4 });
    await userEvent.click(screen.getByRole("button", { name: "One less Water" }));
    await waitFor(() => expect(put).toHaveBeenCalledTimes(2));
    expect((put.mock.calls[1]![1] as { body: unknown }).body).toEqual({ count: 2 });
  });

  it("hides the undo button with nothing to undo", () => {
    wrap(<HabitUndo habit={habit({ target_count: 8, today_count: 0 })} today={TODAY} />);
    expect(screen.queryByRole("button")).toBeNull();
  });
});
