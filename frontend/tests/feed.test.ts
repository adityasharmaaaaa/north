import { describe, expect, it } from "vitest";

import { describe as describeActivity } from "@/features/activity/activity-panel";
import { freeTimeInputs, toEventInput } from "@/features/calendar/feed-map";
import type { S } from "@/lib/api/client";

const base = {
  all_day: false,
  busy: true,
  is_exception: false,
  is_recurring: false,
  needs_review: false,
  overdue: false,
  virtual: false,
  start_at: "2026-01-05T03:30:00Z",
  end_at: "2026-01-05T04:30:00Z",
} as const;

describe("feed → FullCalendar", () => {
  it("never lets deadlines be dragged (they are not events)", () => {
    const e = toEventInput({
      ...base,
      id: "due:1",
      type: "due",
      virtual: true,
      title: "Essay",
      overdue: true,
    } as S["FeedItem"]);
    expect(e.startEditable).toBe(false);
    expect(e.durationEditable).toBe(false);
    expect(e.end).toBeUndefined();
    expect(e.title).toContain("Essay");
    expect(e.classNames).toContain("ev-due");
  });

  it("marks fixed events and blocks needing review", () => {
    const ev = toEventInput({ ...base, id: "e", type: "event", title: "Class", flexibility: "fixed" } as S["FeedItem"]);
    expect(ev.classNames).toContain("ev-fixed");
    expect(ev.startEditable).toBe(true);
    const block = toEventInput({
      ...base,
      id: "b",
      type: "work_block",
      title: "Revise",
      flexibility: "flexible",
      needs_review: true,
      session_status: "planned",
    } as S["FeedItem"]);
    expect(block.classNames).toEqual(expect.arrayContaining(["ev-review", "ev-flexible"]));
  });

  it("uses dates for all-day items", () => {
    const e = toEventInput({
      ...base,
      id: "h",
      type: "event",
      title: "Holiday",
      all_day: true,
      start_date: "2026-01-26",
      end_date: "2026-01-27",
      start_at: null,
      end_at: null,
    } as S["FeedItem"]);
    expect(e).toMatchObject({ allDay: true, start: "2026-01-26", end: "2026-01-27" });
  });

  it("renders free time as background events", () => {
    const [slot] = freeTimeInputs([{ start: "a", end: "b", minutes: 30, purpose: "general" }]);
    expect(slot).toMatchObject({ display: "background", classNames: ["free-time"] });
  });
});

describe("activity descriptions", () => {
  const item = (over: Partial<S["ActivityOut"]>) =>
    ({
      id: 1,
      entity_type: "task",
      entity_id: "x",
      actor: "user",
      action: "updated",
      changes: null,
      created_at: "",
      ...over,
    }) as S["ActivityOut"];
  it("describes changes", () => {
    expect(describeActivity(item({ action: "created" }))).toBe("Created");
    expect(describeActivity(item({ action: "status_changed", changes: { status: ["todo", "completed"] } }))).toBe(
      "Status Todo → Completed",
    );
    expect(describeActivity(item({ changes: { title: ["a", "b"], due_at: [null, "x"] } }))).toBe(
      "Changed title, due at",
    );
    expect(describeActivity(item({ action: "created", actor: "system" }))).toBe("Created by the system");
  });
});
