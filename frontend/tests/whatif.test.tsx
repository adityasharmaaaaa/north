import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { WhatIf } from "@/features/planner/api";
import { WhatIfResult } from "@/features/planner/what-if";
import { compareGoals, nextDays, shiftLabel } from "@/features/planner/whatif";

const goal = (id: string, title: string, over: Record<string, unknown> = {}) => ({
  goal: { id, title, status: "active" as const },
  target_date: null,
  remaining_minutes: 240,
  placed_minutes: 240,
  unplaced_minutes: 0,
  finish_at: "2026-11-25T10:00:00Z",
  on_track: true as boolean | null,
  late_tasks: 0,
  ...over,
});

describe("what-if helpers", () => {
  it("lists the next local days, today first", () => {
    // 20:00 UTC on the 22nd is already the 23rd in India.
    const days = nextDays("Asia/Kolkata", 3, "2026-11-22T20:00:00Z");
    expect(days.map((d) => d.iso)).toEqual(["2026-11-23", "2026-11-24", "2026-11-25"]);
    expect(days[0]!.label).toBe("Today");
    expect(days[1]!.label).toBe("Tue 24");
  });

  it("puts goals that would slip first and measures the shift", () => {
    const before = [goal("a", "Alpha"), goal("b", "Beta")];
    const after = [
      goal("a", "Alpha", { finish_at: "2026-11-25T13:00:00Z" }),
      goal("b", "Beta", { on_track: false, unplaced_minutes: 60, finish_at: "2026-11-27T10:00:00Z" }),
    ];
    const rows = compareGoals(before, after);
    expect(rows.map((r) => r.id)).toEqual(["b", "a"]);
    expect(rows[0]!.slips).toBe(true);
    expect(rows[1]!.shiftMinutes).toBe(180);
    expect(compareGoals(before, null).every((r) => r.after === null && r.shiftMinutes === null)).toBe(true);
  });

  it("labels shifts", () => {
    expect(shiftLabel(null)).toBe("");
    expect(shiftLabel(10)).toBe("same");
    expect(shiftLabel(-45)).toBe("45 min earlier");
    expect(shiftLabel(180)).toBe("3 h later");
    expect(shiftLabel(2 * 1440)).toBe("2 d later");
  });
});

describe("WhatIfResult", () => {
  it("shows the scenario's shortfall, goal status and where time goes", () => {
    const outlook = (goals: ReturnType<typeof goal>[], unplaced = 0) => ({
      placed_minutes: 240,
      unplaced_minutes: unplaced,
      free_minutes: 3000,
      goals,
      extra: [],
    });
    const result: WhatIf = {
      window_start: "2026-11-22T00:00:00Z",
      window_end: "2026-12-06T00:00:00Z",
      baseline: outlook([goal("a", "Ship app")]),
      scenario: {
        ...outlook([goal("a", "Ship app", { on_track: false, unplaced_minutes: 90 })], 90),
        extra: [{ label: "C++", requested_minutes: 600, placed_minutes: 480 }],
      },
      additional_minutes_needed: 105,
      time_by_goal: [
        { goal: { id: "a", title: "Ship app", status: "active" }, logged_minutes: 45, planned_minutes: 60 },
      ],
    };
    render(<WhatIfResult result={result} tz="Asia/Kolkata" />);
    expect(screen.getByText("Would slip")).toBeInTheDocument();
    expect(screen.getByText(/C\+\+: 8h of 10h fits/)).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Goal outlook" });
    expect(within(table).getByText("Ship app")).toBeInTheDocument();
    expect(screen.getByText(/45m done · 1h planned/)).toBeInTheDocument();
  });
});
