import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AnalyticsView } from "@/features/analytics/analytics-view";
import { hourRange, relationDetail, relationSentence, rupees } from "@/features/analytics/text";
import { api } from "@/lib/api/client";

afterEach(() => vi.restoreAllMocks());

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const rel = { x: "sleep", y: "deep_work", lag_days: 0, rho: 0.62, days: 20, strength: "strong" } as const;

describe("analytics text", () => {
  it("words associations plainly, both ways and with a lag", () => {
    expect(relationSentence(rel)).toBe("On days you sleep more, you tend to do more deep work the same day.");
    expect(relationSentence({ ...rel, x: "workout", y: "mood", lag_days: 1, rho: -0.4 })).toBe(
      "On days you exercise, you tend to feel worse the next day.",
    );
    expect(relationDetail(rel)).toBe("strong association between sleep and deep work, ρ = 0.62 over 20 days");
  });

  it("formats money and hour ranges", () => {
    expect(rupees(123456)).toBe("₹1,235");
    expect(hourRange([{ hour: 9 }, { hour: 12 }])).toEqual([9, 10, 11, 12]);
    expect(hourRange([])).toEqual([]);
  });
});

describe("AnalyticsView", () => {
  it("shows relationships, weekly charts and the reliability grid", async () => {
    vi.spyOn(api, "GET").mockResolvedValue({
      data: {
        weeks: [
          {
            week_start: "2026-11-09",
            deep_work_minutes: 600,
            tasks_done: 4,
            sleep_minutes_avg: 420,
            mood_avg: 3.5,
            energy_avg: null,
            workouts: 2,
            spend_paise: 150000,
          },
          {
            week_start: "2026-11-16",
            deep_work_minutes: 900,
            tasks_done: 6,
            sleep_minutes_avg: 450,
            mood_avg: 4,
            energy_avg: null,
            workouts: 3,
            spend_paise: 90000,
          },
        ],
        areas: [{ area_id: "a1", name: "Career", minutes: 1500, active_goals: 1, progress_avg: 0.4 }],
        goals: [
          {
            id: "g1",
            title: "Ship thesis",
            progress: 0.4,
            expected_progress: 0.5,
            target_date: "2027-01-31",
            forecast_date: "2027-02-10",
            days_late: 10,
            tasks_done: 3,
            tasks_per_week: 1.5,
          },
        ],
        reliability: [{ weekday: 0, hour: 9, planned: 2, kept: 1 }],
        kept_rate: 0.5,
        relationships: [rel],
        days_with_data: 20,
        min_days: 14,
      },
      response: new Response(),
    } as never);
    wrap(<AnalyticsView />);
    expect(await screen.findByText(/On days you sleep more/)).toBeInTheDocument();
    expect(screen.getByText("Planned sessions kept").parentElement).toHaveTextContent("50%");
    expect(screen.getByRole("table", { name: "Spending" })).toHaveTextContent("₹1,500");
    expect(screen.getByRole("table", { name: "Energy (1–5)" })).toHaveTextContent("–");
    expect(screen.getByTitle("Mon 9:00 · 1 of 2 kept")).toBeInTheDocument();
    expect(screen.getByText("10 days late")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Range" })).toBeInTheDocument();
  });

  it("says when there's nothing yet", async () => {
    vi.spyOn(api, "GET").mockResolvedValue({
      data: {
        weeks: [],
        areas: [],
        goals: [],
        reliability: [],
        kept_rate: null,
        relationships: [],
        days_with_data: 0,
        min_days: 14,
      },
      response: new Response(),
    } as never);
    wrap(<AnalyticsView />);
    expect(await screen.findByText("Not enough data yet")).toBeInTheDocument();
  });
});
