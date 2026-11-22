import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { heatStyle } from "@/components/ui/chart";
import {
  cellIndex,
  heatLevel,
  hourLabel,
  hourSpan,
  keptRate,
  labelEvery,
  type FocusAnalytics,
  type HeatCell,
} from "@/features/focus/insights";
import { FocusInsights } from "@/features/focus/insights-view";
import {
  adherence,
  confidenceLabel,
  cumulativeCompleted,
  dayColumns,
  studyLevel,
  subjectColumns,
  subjectTotals,
  type LearningAnalytics,
} from "@/features/learning/insights";
import { LearningInsights } from "@/features/learning/insights-view";
import { api } from "@/lib/api/client";

afterEach(() => vi.restoreAllMocks());

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const cell = (over: Partial<HeatCell>): HeatCell => ({
  weekday: 0,
  hour: 9,
  minutes: 60,
  sessions: 1,
  avg_rating: 8,
  rated_minutes: 60,
  ...over,
});

function focus(over: Partial<FocusAnalytics> = {}): FocusAnalytics {
  return {
    start: "2026-10-26",
    end: "2026-11-22",
    weeks: 4,
    total_minutes: 150,
    sessions: 3,
    avg_rating: 7.5,
    best_hour: 9,
    heatmap: [cell({}), cell({ weekday: 2, hour: 14, minutes: 90, avg_rating: 7, rated_minutes: 90 })],
    weekly: ["2026-10-26", "2026-11-02", "2026-11-09", "2026-11-16"].map((w, i) => ({
      week_start: w,
      planned_minutes: 60 * i,
      actual_minutes: i === 3 ? 150 : 0,
      blocks_resolved: i === 3 ? 4 : 0,
      blocks_kept: i === 3 ? 3 : 0,
    })),
    by_goal: [
      { goal: { id: "g1", title: "Ship the thesis", status: "active" }, minutes: 120 },
      { goal: null, minutes: 30 },
    ],
    ...over,
  };
}

function learning(over: Partial<LearningAnalytics> = {}): LearningAnalytics {
  return {
    start: "2026-11-09",
    end: "2026-11-22",
    weeks: 2,
    subjects: [
      { id: "s1", name: "Probability", color: "plum" },
      { id: "s2", name: "C++", color: "clay" },
    ],
    weekly: [
      {
        week_start: "2026-11-09",
        minutes: 90,
        by_subject: [{ subject_id: "s1", minutes: 90 }],
        topics_completed: 1,
        card_reviews: 4,
        retention: 0.75,
      },
      {
        week_start: "2026-11-16",
        minutes: 100,
        by_subject: [
          { subject_id: "s1", minutes: 40 },
          { subject_id: "s2", minutes: 60 },
        ],
        topics_completed: 2,
        card_reviews: 0,
        retention: null,
      },
    ],
    total_minutes: 190,
    week_minutes: 100,
    topics_total: 10,
    topics_completed: 3,
    topics_completed_before: 2,
    confidence: [
      { confidence: null, topics: 4 },
      { confidence: 1, topics: 0 },
      { confidence: 2, topics: 3 },
      { confidence: 3, topics: 2 },
      { confidence: 4, topics: 1 },
      { confidence: 5, topics: 0 },
    ],
    card_reviews: 4,
    retention: 0.75,
    card_adherence: { on_time: 3, total: 4 },
    revision_adherence: { on_time: 1, total: 2 },
    overdue_cards: 2,
    overdue_revisions: 0,
    days: Array.from({ length: 14 }, (_, i) => ({
      day: `2026-11-${String(9 + i).padStart(2, "0")}`,
      minutes: i % 3 ? 30 : 0,
    })),
    study_days: 9,
    current_streak: 2,
    longest_streak: 2,
    ...over,
  };
}

describe("focus insight helpers", () => {
  it("shows at least 6am–10pm and widens for late hours", () => {
    expect(hourSpan([cell({})])).toEqual(Array.from({ length: 17 }, (_, i) => 6 + i));
    const span = hourSpan([cell({ hour: 23 }), cell({ hour: 5 })]);
    expect(span[0]).toBe(5);
    expect(span.at(-1)).toBe(23);
  });

  it("labels hours on a 12-hour clock", () => {
    expect([0, 9, 12, 15].map(hourLabel)).toEqual(["12am", "9am", "12pm", "3pm"]);
  });

  it("scales minutes to the busiest cell and ratings to 1–10", () => {
    const cells = cellIndex([cell({ minutes: 30 }), cell({ hour: 10, minutes: 120, avg_rating: null })]);
    expect(heatLevel(cells.get("0:9"), "minutes", 120)).toBe(0.25);
    expect(heatLevel(cells.get("0:9"), "rating", 120)).toBeCloseTo(7 / 9);
    expect(heatLevel(cells.get("0:10"), "rating", 120)).toBe(0);
    expect(heatLevel(undefined, "minutes", 120)).toBe(0);
    // A rating of 1 is still visible.
    expect(heatLevel(cell({ avg_rating: 1 }), "rating", 60)).toBeGreaterThan(0);
  });

  it("mixes heat colours from tokens only", () => {
    expect(heatStyle(0).backgroundColor).toBe("var(--surface-2)");
    expect(heatStyle(1).backgroundColor).toBe("color-mix(in oklch, var(--accent) 100%, var(--surface-2))");
  });

  it("totals kept blocks and thins out week labels", () => {
    expect(keptRate(focus().weekly)).toEqual({ kept: 3, resolved: 4, rate: 0.75 });
    expect(keptRate([]).rate).toBeNull();
    expect([4, 12, 26].map(labelEvery)).toEqual([1, 2, 4]);
  });
});

describe("learning insight helpers", () => {
  it("stacks weekly minutes by subject with subject colours", () => {
    const cols = subjectColumns(learning());
    expect(cols[1]!.segments.map((s) => [s.key, s.value, s.className])).toEqual([
      ["s1", 40, "bg-subject-plum"],
      ["s2", 60, "bg-subject-clay"],
    ]);
    expect(subjectTotals(learning()).map((t) => [t.subject.name, t.minutes])).toEqual([
      ["Probability", 130],
      ["C++", 60],
    ]);
  });

  it("builds a running total of completed topics", () => {
    expect(cumulativeCompleted(learning())).toEqual([3, 5]);
  });

  it("combines card and revision adherence", () => {
    expect(adherence(learning())).toEqual({ onTime: 4, total: 6, rate: 4 / 6 });
    const none = learning({ card_adherence: { on_time: 0, total: 0 }, revision_adherence: { on_time: 0, total: 0 } });
    expect(adherence(none).rate).toBeNull();
  });

  it("lays study days out in week columns", () => {
    const cols = dayColumns(learning().days.slice(0, 10));
    expect(cols).toHaveLength(2);
    expect(cols[1]!.filter(Boolean)).toHaveLength(3);
    expect([0, 1, 30, 31, 200].map(studyLevel)).toEqual([0, 0.25, 0.25, 0.5, 1]);
    expect(confidenceLabel(null)).toBe("Not rated");
    expect(confidenceLabel(5)).toBe("5 · Mastered");
  });
});

describe("insights pages", () => {
  it("renders focus insights and switches range and metric", async () => {
    const get = vi
      .spyOn(api, "GET")
      .mockImplementation(((_: string, opts: { params: { query: { weeks: number } } }) =>
        Promise.resolve({ data: focus({ weeks: opts.params.query.weeks }), response: new Response() })) as never);
    wrap(<FocusInsights />);
    expect(await screen.findByText("9am–10am")).toBeInTheDocument();
    expect(screen.getByText("75%")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ship the thesis" })).toHaveAttribute("href", "/goals/g1");
    // The heatmap's numbers are available as a table.
    const table = screen.getByRole("table", { name: "Focus by weekday and hour" });
    expect(within(table).getByRole("rowheader", { name: "Wed 2pm" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Focus rating" }));
    expect(screen.getByText("Average focus rating by weekday and hour")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "4 weeks" }));
    expect(screen.getByRole("button", { name: "4 weeks" })).toHaveAttribute("aria-pressed", "true");
    expect(get).toHaveBeenLastCalledWith("/api/v1/focus/analytics", { params: { query: { weeks: 4 } } });
  });

  it("shows an empty state before any focus", async () => {
    vi.spyOn(api, "GET").mockResolvedValue({
      data: focus({ sessions: 0, total_minutes: 0, heatmap: [], by_goal: [], weekly: [] }),
      response: new Response(),
    } as never);
    wrap(<FocusInsights />);
    expect(await screen.findByText("Nothing to chart yet")).toBeInTheDocument();
  });

  it("renders learning insights", async () => {
    vi.spyOn(api, "GET").mockResolvedValue({ data: learning(), response: new Response() } as never);
    wrap(<LearningInsights />);
    expect(await screen.findByText("Hours per subject")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Probability" })).toHaveAttribute("href", "/learning/s1");
    expect(screen.getByText("5 of 10 in all")).toBeInTheDocument();
    expect(screen.getByText("67%")).toBeInTheDocument(); // reviews on time
    expect(screen.getByText("2 overdue now")).toBeInTheDocument();
    expect(screen.getByText(/current streak 2/)).toBeInTheDocument();
  });
});
