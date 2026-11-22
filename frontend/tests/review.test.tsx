import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { dueLabel, SessionRunner } from "@/features/learning/review-view";
import { afterRating, intervalLabel, parseIntervals, reveal, startSession } from "@/features/learning/review-session";
import { useCompleteTask } from "@/features/tasks/complete";
import { api, type S } from "@/lib/api/client";

vi.mock("next/navigation", () => ({
  usePathname: () => "/learning/review",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => vi.restoreAllMocks());

const UNTIL = "2026-11-22T18:30:00Z"; // end of 22 Nov in Asia/Kolkata
const NOW = "2026-11-22T05:00:00Z";

function card(id: string, prompt: string, over: Partial<S["QueueCard"]> = {}): S["QueueCard"] {
  return {
    id,
    topic_id: "t1",
    prompt,
    answer: `Answer to ${prompt}`,
    source: "user",
    state: "learning",
    due: NOW,
    last_review_at: null,
    reps: 0,
    lapses: 0,
    created_at: NOW,
    topic: { id: "t1", title: "Bayes' theorem", status: "completed", subject_id: "s1", subject_name: "Probability" },
    next_due: {
      again: "2026-11-22T05:01:00Z",
      hard: "2026-11-22T05:06:00Z",
      good: "2026-11-22T05:10:00Z",
      easy: "2026-11-30T05:00:00Z",
    },
    ...over,
  };
}

function withQuery(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

function ok<T>(data: T) {
  return Promise.resolve({ data, error: undefined, response: new Response() }) as never;
}

describe("review session state", () => {
  const q = { cards: [card("a", "A"), card("b", "B")], until: UNTIL };

  it("puts a card due again today at the back and drops one due later", () => {
    let s = reveal(startSession(q));
    expect(s.revealed).toBe(true);
    s = afterRating(s, card("a", "A", { due: "2026-11-22T05:01:00Z" }), 1);
    expect(s.queue.map((c) => c.id)).toEqual(["b", "a"]);
    expect([s.revealed, s.reviewed, s.forgotten]).toEqual([false, 1, 1]);
    s = afterRating(s, card("b", "B", { due: "2026-11-30T05:00:00Z" }), 4);
    expect(s.queue.map((c) => c.id)).toEqual(["a"]);
    expect([s.reviewed, s.forgotten]).toEqual([2, 1]);
  });

  it("does not reveal an empty queue", () => {
    expect(reveal(startSession({ cards: [], until: UNTIL })).revealed).toBe(false);
  });

  it("labels intervals compactly", () => {
    const at = (ms: number) => new Date(Date.parse(NOW) + ms).toISOString();
    expect(intervalLabel(NOW, at(20_000))).toBe("<1m");
    expect(intervalLabel(NOW, at(10 * 60_000))).toBe("10m");
    expect(intervalLabel(NOW, at(5 * 3_600_000))).toBe("5h");
    expect(intervalLabel(NOW, at(8 * 86_400_000))).toBe("8d");
    expect(intervalLabel(NOW, at(62 * 86_400_000))).toBe("2mo");
    expect(intervalLabel(NOW, at(550 * 86_400_000))).toBe("1.5y");
  });

  it("parses and validates a revision ladder", () => {
    expect(parseIntervals("1, 3 7,14")).toEqual({ ok: true, value: [1, 3, 7, 14] });
    expect(parseIntervals("")).toMatchObject({ ok: false });
    expect(parseIntervals("3, 2")).toEqual({ ok: false, error: "Intervals must increase." });
    expect(parseIntervals("1, 1.5")).toMatchObject({ ok: false });
    expect(parseIntervals("0")).toMatchObject({ ok: false });
  });

  it("describes revision due dates against today", () => {
    expect(dueLabel("2026-11-22", "2026-11-22")).toBe("today");
    expect(dueLabel("2026-11-23", "2026-11-22")).toBe("tomorrow");
    expect(dueLabel("2026-11-25", "2026-11-22")).toBe("in 3 days");
    expect(dueLabel("2026-11-21", "2026-11-22")).toBe("1 day overdue");
    expect(dueLabel("2026-11-19", "2026-11-22")).toBe("3 days overdue");
  });
});

describe("card review session", () => {
  it("hides the answer until revealed, rates with keys and requeues Again", async () => {
    const post = vi
      .spyOn(api, "POST")
      .mockImplementationOnce(() => ok(card("a", "First", { due: "2026-11-22T05:01:00Z", reps: 1 })))
      .mockImplementationOnce(() => ok(card("b", "Second", { due: "2026-12-01T05:00:00Z", reps: 1 })))
      .mockImplementationOnce(() => ok(card("a", "First", { due: "2026-11-25T05:00:00Z", reps: 2 })));
    withQuery(
      <SessionRunner initial={{ cards: [card("a", "First"), card("b", "Second")], until: UNTIL }} onExit={() => {}} />,
    );

    expect(screen.getByText("First")).toBeInTheDocument();
    expect(screen.queryByText("Answer to First")).not.toBeInTheDocument();
    expect(screen.getByText("2 left · 0 reviewed")).toBeInTheDocument();

    await userEvent.keyboard(" ");
    expect(screen.getByText("Answer to First")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Easy 4 · back in/ })).toBeInTheDocument();

    await userEvent.keyboard("1"); // Again: due in a minute, so it comes back
    await waitFor(() => expect(screen.getByText("Second")).toBeInTheDocument());
    expect(post).toHaveBeenLastCalledWith("/api/v1/cards/{card_id}/review", {
      params: { path: { card_id: "a" } },
      body: { rating: 1 },
    });
    expect(screen.getByText("2 left · 1 reviewed")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /Show answer/ }));
    await userEvent.click(screen.getByRole("button", { name: /^Good 3 · back in/ }));
    await waitFor(() => expect(screen.getByText("First")).toBeInTheDocument());

    await userEvent.keyboard(" ");
    await userEvent.keyboard("4");
    expect(await screen.findByText("Session complete")).toBeInTheDocument();
    expect(screen.getByText(/3 reviews, 1 forgotten/)).toBeInTheDocument();
  });
});

describe("completing a Revise task", () => {
  function Harness() {
    const { complete, dialog } = useCompleteTask();
    return (
      <>
        <button type="button" onClick={() => void complete("task1")}>
          Complete
        </button>
        {dialog}
      </>
    );
  }

  const detail = {
    id: "task1",
    title: "Revise: Bayes' theorem",
    revision_id: "rev1",
    topic: { id: "t1", title: "Bayes' theorem", subject_id: "s1", subject_name: "Probability" },
    future_planned_sessions: 0,
  };

  it("asks for recall and sends it to the revision", async () => {
    vi.spyOn(api, "GET").mockImplementation(() => ok(detail));
    const post = vi
      .spyOn(api, "POST")
      .mockImplementation(() =>
        ok({ id: "rev2", step: 1, interval_days: 3, due_on: "2026-11-25", done_at: null, recall: null, task_id: null }),
      );
    const patch = vi.spyOn(api, "PATCH");
    withQuery(<Harness />);

    await userEvent.click(screen.getByRole("button", { name: "Complete" }));
    expect(await screen.findByText("How well did you recall it?")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /^4 Good/ }));

    await waitFor(() =>
      expect(post).toHaveBeenCalledWith("/api/v1/revisions/{revision_id}/complete", {
        params: { path: { revision_id: "rev1" } },
        body: { recall: 4 },
      }),
    );
    expect(patch).not.toHaveBeenCalled(); // the revision endpoint completes the task
  });

  it("completes the task normally when the rating is skipped", async () => {
    vi.spyOn(api, "GET").mockImplementation(() => ok(detail));
    const patch = vi.spyOn(api, "PATCH").mockImplementation(() => ok({ ...detail, status: "completed" }));
    const post = vi.spyOn(api, "POST");
    withQuery(<Harness />);

    await userEvent.click(screen.getByRole("button", { name: "Complete" }));
    await userEvent.click(await screen.findByRole("button", { name: "Skip rating" }));
    await waitFor(() =>
      expect(patch).toHaveBeenCalledWith("/api/v1/tasks/{task_id}", {
        params: { path: { task_id: "task1" } },
        body: { status: "completed", cancel_future_sessions: false },
      }),
    );
    expect(post).not.toHaveBeenCalled();
  });
});
