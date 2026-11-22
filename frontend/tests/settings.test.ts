import { describe, expect, it } from "vitest";

import { copyDay, findOverlap, totalMinutes, type Window } from "@/features/settings/availability";
import { moveWidget, visibleWidgets } from "@/features/dashboard/widgets";

const w = (weekday: number, start_time: string, end_time: string): Window => ({
  weekday,
  start_time,
  end_time,
  purpose: "general",
});

describe("availability helpers", () => {
  it("detects overlaps per weekday", () => {
    expect(findOverlap([w(0, "09:00", "12:00"), w(0, "12:00", "13:00")])).toBeNull();
    expect(findOverlap([w(0, "09:00", "12:00"), w(1, "10:00", "11:00")])).toBeNull();
    expect(findOverlap([w(2, "09:00", "12:00"), w(2, "11:30", "13:00")])).toBe(2);
  });
  it("totals minutes", () => {
    expect(totalMinutes([w(0, "09:00", "12:00"), w(1, "14:00", "15:30")])).toBe(270);
  });
  it("copies a day to others, replacing what was there", () => {
    const out = copyDay([w(0, "09:00", "12:00"), w(1, "18:00", "19:00")], 0, [1, 2]);
    expect(out.filter((x) => x.weekday === 1).map((x) => x.start_time)).toEqual(["09:00"]);
    expect(out.filter((x) => x.weekday === 2)).toHaveLength(1);
  });
});

describe("dashboard widgets", () => {
  const layout = {
    widgets: [
      { id: "agenda" as const, visible: true },
      { id: "progress" as const, visible: true },
      { id: "goals" as const, visible: false },
      { id: "focus" as const, visible: true },
    ],
  };
  it("splits visible widgets by kind, keeping order", () => {
    expect(visibleWidgets(layout, "stat")).toEqual(["progress", "focus"]);
    expect(visibleWidgets(layout, "panel")).toEqual(["agenda"]);
  });
  it("reorders and clamps", () => {
    expect(moveWidget(layout.widgets, 1, -1).map((x) => x.id)).toEqual(["progress", "agenda", "goals", "focus"]);
    expect(moveWidget(layout.widgets, 0, -1)).toBe(layout.widgets);
  });
});
