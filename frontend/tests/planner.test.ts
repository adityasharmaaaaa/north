import { describe, expect, it } from "vitest";

import { groupByDay, itemMinutes } from "@/features/planner/group";

const item = (start: string, minutes: number, accepted = true, action = "create") => ({
  action,
  accepted,
  start_at: start,
  end_at: new Date(Date.parse(start) + minutes * 60_000).toISOString(),
});

describe("planner grouping", () => {
  it("groups blocks by the user's local day, in time order", () => {
    const items = [
      item("2026-11-23T20:00:00Z", 60), // Tue 01:30 in India
      item("2026-11-23T04:00:00Z", 90),
      item("2026-11-23T03:30:00Z", 30, false),
      item("2026-11-22T03:30:00Z", 60, true, "mark_missed"),
    ];
    const groups = groupByDay(items, "Asia/Kolkata");
    expect(groups.map((g) => g.day)).toEqual(["2026-11-23", "2026-11-24"]);
    expect(groups[0]!.items.map((i) => i.start_at)).toEqual(["2026-11-23T03:30:00Z", "2026-11-23T04:00:00Z"]);
    expect(groups[0]!.minutes).toBe(90); // unticked blocks don't count
    expect(groupByDay(items, "UTC").map((g) => g.day)).toEqual(["2026-11-23"]);
  });

  it("measures item length", () => {
    expect(itemMinutes(item("2026-11-23T03:30:00Z", 75))).toBe(75);
    expect(itemMinutes({ action: "create", accepted: true })).toBe(0);
  });
});
