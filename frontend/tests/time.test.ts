import { describe, expect, it } from "vitest";

import { fmtDue, greeting, isoToLocalInput, localDate, localInputToIso } from "@/lib/time";

describe("timezone conversions", () => {
  it("reads datetime-local input as wall-clock time in the user's zone", () => {
    expect(localInputToIso("2026-01-05T09:00", "Asia/Kolkata")).toBe("2026-01-05T03:30:00.000Z");
    expect(localInputToIso("2026-07-01T09:00", "America/New_York")).toBe("2026-07-01T13:00:00.000Z");
    expect(localInputToIso("2026-01-01T09:00", "America/New_York")).toBe("2026-01-01T14:00:00.000Z");
  });

  it("round-trips", () => {
    for (const tz of ["Asia/Kolkata", "America/New_York", "Europe/London", "UTC"]) {
      const iso = localInputToIso("2026-03-29T14:45", tz);
      expect(isoToLocalInput(iso, tz)).toBe("2026-03-29T14:45");
    }
  });

  it("computes the local date, not the browser's", () => {
    // 20:00 UTC is already the next day in India.
    expect(localDate("Asia/Kolkata", "2026-01-05T20:00:00Z")).toBe("2026-01-06");
    expect(localDate("America/New_York", "2026-01-05T20:00:00Z")).toBe("2026-01-05");
  });

  it("labels due dates relative to today", () => {
    const soon = new Date(Date.now() + 60_000).toISOString();
    expect(fmtDue(soon, "UTC", true)).toMatch(/^(Today|Tomorrow)$/);
  });

  it("greets by time of day", () => {
    expect(greeting(8)).toBe("Good morning");
    expect(greeting(14)).toBe("Good afternoon");
    expect(greeting(20)).toBe("Good evening");
    expect(greeting(2)).toBe("Good night");
  });
});
