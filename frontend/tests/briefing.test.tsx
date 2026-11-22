import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BriefingCard, dayLine } from "@/features/insights/briefing-card";
import { suggestionHref } from "@/features/insights/narrative";
import { deltaLabel, periodLabel } from "@/features/insights/reviews-view";
import { api, type S } from "@/lib/api/client";

vi.mock("next/navigation", () => ({
  usePathname: () => "/dashboard",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => vi.restoreAllMocks());

function withQuery(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

function ok<T>(data: T) {
  return Promise.resolve({ data, error: undefined, response: new Response() }) as never;
}

function facts(over: Partial<S["DailyFacts"]> = {}): S["DailyFacts"] {
  return {
    date: "2026-11-23",
    priorities: [
      {
        id: "t1",
        title: "Write report",
        priority: "high",
        due_date: "2026-11-21",
        goal_id: null,
        goal: null,
        estimated_minutes: 60,
        reason: "overdue",
      },
      {
        id: "t2",
        title: "Probability set 4",
        priority: "medium",
        due_date: null,
        goal_id: "g1",
        goal: "Master probability",
        estimated_minutes: 90,
        reason: "goal_at_risk",
      },
    ],
    agenda: [],
    deadlines: [],
    overdue: [],
    overdue_count: 1,
    goals_attention: [],
    cards_due: 12,
    revisions_due: [],
    habits_left: ["Read"],
    payments_due: [],
    free_minutes_left: 150,
    planned_minutes: 0,
    focused_minutes: 0,
    focus_target_minutes: null,
    sessions_to_review: 0,
    plan_waiting: false,
    ...over,
  };
}

const NARRATIVE: S["Narrative"] = {
  headline: "Clear the overdue report before lunch.",
  body: "- Spend **90 minutes** on probability.",
  suggestions: [
    { text: "Two short probability blocks", action: "goal", goal_id: "g1" },
    { text: "Note what keeps slipping", action: "journal", goal_id: null },
  ],
  generated_at: "2026-11-23T01:00:00Z",
  ai_run_id: null,
};

describe("briefing helpers", () => {
  it("links each suggestion to where it can be acted on", () => {
    const s = (action: S["Suggestion"]["action"], goal_id: string | null = null) => ({ text: "x", action, goal_id });
    expect(suggestionHref(s("plan"), "2026-11-23")).toBe("/planner");
    expect(suggestionHref(s("what_if"), "2026-11-23")).toBe("/planner#what-if");
    expect(suggestionHref(s("review_cards"), "2026-11-23")).toBe("/learning/review");
    expect(suggestionHref(s("goal", "g1"), "2026-11-23")).toBe("/goals/g1");
    expect(suggestionHref(s("goal"), "2026-11-23")).toBeNull();
    expect(suggestionHref(s("journal"), "2026-11-23")).toBe("/journal/2026-11-23");
    expect(suggestionHref(s("none"), "2026-11-23")).toBeNull();
  });

  it("summarises the day in one line", () => {
    expect(dayLine(facts())).toBe("2h 30m free · 1 overdue · 12 cards to review · 1 habit left");
    expect(dayLine(facts({ overdue_count: 0, cards_due: 0, habits_left: [] }))).toBe("2h 30m free");
  });

  it("labels periods and deltas", () => {
    expect(periodLabel("weekly", "2026-11-16", "2026-11-22")).toBe("16 – 22 Nov 2026");
    expect(periodLabel("weekly", "2026-11-30", "2026-12-06")).toBe("30 Nov – 6 Dec 2026");
    expect(periodLabel("weekly", "2026-12-28", "2027-01-03")).toBe("28 Dec 2026 – 3 Jan 2027");
    expect(periodLabel("monthly", "2026-11-01", "2026-11-30")).toBe("November 2026");
    expect(deltaLabel(300, 260, "weekly")).toBe("+40m vs last week");
    expect(deltaLabel(60, 130, "monthly")).toBe("−1h 10m vs last month");
    expect(deltaLabel(5, 5, "weekly")).toBe("same as last week");
  });
});

describe("BriefingCard", () => {
  it("shows the priorities without AI and never asks for a narrative", async () => {
    vi.spyOn(api, "GET").mockReturnValue(ok({ facts: facts(), narrative: null, ai_available: false }));
    const post = vi.spyOn(api, "POST");
    withQuery(<BriefingCard />);
    expect(await screen.findByText("Write report")).toBeInTheDocument();
    expect(screen.getByText("Overdue")).toBeInTheDocument();
    expect(screen.getByText("Goal behind")).toBeInTheDocument();
    expect(screen.getByText(/ANTHROPIC_API_KEY/)).toBeInTheDocument();
    expect(post).not.toHaveBeenCalled();
  });

  it("writes today's narrative once on first open", async () => {
    vi.spyOn(api, "GET").mockReturnValue(ok({ facts: facts(), narrative: null, ai_available: true }));
    const post = vi
      .spyOn(api, "POST")
      .mockReturnValue(ok({ facts: facts(), narrative: NARRATIVE, ai_available: true }));
    withQuery(<BriefingCard />);
    expect(await screen.findByText(NARRATIVE.headline)).toBeInTheDocument();
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post).toHaveBeenCalledWith("/api/v1/insights/daily/narrative");
    expect(screen.getByRole("link", { name: /open goal/i })).toHaveAttribute("href", "/goals/g1");
    expect(screen.getByRole("link", { name: /open journal/i })).toHaveAttribute("href", "/journal/2026-11-23");
    expect(screen.getByRole("button", { name: /rewrite today's briefing/i })).toBeInTheDocument();
  });
});
