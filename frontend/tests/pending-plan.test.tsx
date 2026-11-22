import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PendingPlanBanner, replanMessage, type PendingPlan } from "@/features/planner/pending-plan";

const plan = (over: Partial<PendingPlan> = {}): PendingPlan => ({
  id: "p1",
  title: "Re-plan: 2 missed sessions",
  automatic: true,
  item_count: 3,
  created_at: new Date().toISOString(),
  ...over,
});

describe("pending plan badge", () => {
  it("flags an automatic re-plan and links to the planner", () => {
    render(<PendingPlanBanner plan={plan()} />);
    const link = screen.getByRole("link");
    expect(link.getAttribute("href")).toBe("/planner");
    expect(link.textContent).toContain("Your plan needs attention");
    expect(link.textContent).toContain("Re-plan: 2 missed sessions · 3 changes · prepared");
  });

  it("words a plan the user made differently", () => {
    render(<PendingPlanBanner plan={plan({ automatic: false, item_count: 1, title: "Plan for the next 7 days" })} />);
    expect(screen.getByText("A plan is waiting for review")).toBeTruthy();
    expect(screen.getByRole("link").textContent).toContain("1 change · made");
  });
});

describe("replan check message", () => {
  const base = { missed: 0, conflicts: 0, proposal_id: null, skipped: null };
  it("covers every outcome", () => {
    expect(replanMessage({ ...base, missed: 1, proposal_id: "p" })).toMatch(/new plan is ready/);
    expect(replanMessage({ ...base, skipped: "already_proposed" })).toMatch(/Nothing new/);
    expect(replanMessage({ ...base, skipped: "user_reviewing" })).toMatch(/current plan/);
    expect(replanMessage({ ...base, skipped: "nothing_to_do" })).toMatch(/All good/);
  });
});
