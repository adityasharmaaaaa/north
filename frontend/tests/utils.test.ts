import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/api/client";
import { minutesLabel, percent, titleCase } from "@/lib/utils";

describe("formatting helpers", () => {
  it("formats minutes", () => {
    expect(minutesLabel(0)).toBe("0m");
    expect(minutesLabel(45)).toBe("45m");
    expect(minutesLabel(60)).toBe("1h");
    expect(minutesLabel(150)).toBe("2h 30m");
  });
  it("formats percent and titles", () => {
    expect(percent(0.756)).toBe("76%");
    expect(titleCase("in_progress")).toBe("In progress");
  });
});

describe("ApiError", () => {
  it("reads problem+json", () => {
    const err = new ApiError(409, { detail: "This event is fixed.", code: "fixed_event_requires_confirmation" });
    expect(err.status).toBe(409);
    expect(err.code).toBe("fixed_event_requires_confirmation");
    expect(err.message).toBe("This event is fixed.");
  });
  it("summarises validation errors", () => {
    const err = new ApiError(422, {
      code: "validation_error",
      detail: "The request did not pass validation.",
      errors: [{ loc: ["body", "title"], msg: "Field required" }],
    });
    expect(err.errors).toHaveLength(1);
    expect(err.code).toBe("validation_error");
  });
  it("falls back when the body is not JSON", () => {
    const err = new ApiError(502, undefined);
    expect(err.code).toBe("http_error");
    expect(err.message).toContain("502");
  });
});
