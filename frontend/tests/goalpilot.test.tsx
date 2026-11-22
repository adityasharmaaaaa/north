import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { Draft, Plan } from "@/features/goalpilot/api";
import {
  addMilestone,
  addTask,
  nextKey,
  planMinutes,
  planProblems,
  removeMilestone,
  removeTask,
  taskCount,
  updateTask,
} from "@/features/goalpilot/plan-edit";
import { PilotView } from "@/features/goalpilot/pilot-view";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/goals/pilot",
  useSearchParams: () => new URLSearchParams(),
}));

const task = (key: string, title: string, minutes: number, deps: string[] = []) => ({
  key,
  title,
  description: null,
  estimated_minutes: minutes,
  priority: "medium" as const,
  difficulty: null,
  energy: null,
  depends_on: deps,
  topic_id: null,
});

const plan = (): Plan => ({
  title: "Master PostgreSQL",
  description: null,
  completion_criteria: "Tune a slow query",
  horizon: "monthly",
  priority: "high",
  target_date: "2026-12-21",
  assumptions: ["You know basic SQL."],
  questions: ["How many hours a day can you give this?"],
  subject_id: null,
  milestones: [
    {
      title: "Fundamentals",
      description: null,
      target_date: null,
      tasks: [task("t1", "Read architecture chapter", 60), task("t2", "Set up a cluster", 45, ["t1"])],
    },
    { title: "Indexing", description: null, target_date: null, tasks: [task("t3", "Benchmark indexes", 90, ["t2"])] },
  ],
});

describe("plan edits", () => {
  it("totals minutes and tasks", () => {
    expect(planMinutes(plan())).toBe(195);
    expect(taskCount(plan())).toBe(3);
  });

  it("removing a task drops dependencies on it", () => {
    const p = removeTask(plan(), 0, 1);
    expect(taskCount(p)).toBe(2);
    expect(p.milestones[1]!.tasks[0]!.depends_on).toEqual([]);
  });

  it("removing a milestone drops dependencies on its tasks", () => {
    const p = removeMilestone(plan(), 0);
    expect(p.milestones).toHaveLength(1);
    expect(p.milestones[0]!.tasks[0]!.depends_on).toEqual([]);
  });

  it("adds tasks with fresh keys and never mutates the input", () => {
    const before = plan();
    const p = addTask(before, 1);
    expect(p.milestones[1]!.tasks.map((t) => t.key)).toEqual(["t3", "t4"]);
    expect(nextKey(p)).toBe("t5");
    expect(before.milestones[1]!.tasks).toHaveLength(1);
    expect(addMilestone(p).milestones).toHaveLength(3);
  });

  it("reports problems the server would reject", () => {
    expect(planProblems(plan())).toEqual([]);
    const p = updateTask({ ...plan(), title: " " }, 0, 0, { title: "", estimated_minutes: 0 });
    expect(planProblems(p)).toHaveLength(3);
    expect(planProblems({ ...plan(), milestones: [] })).toContain("Keep at least one milestone.");
  });
});

describe("GoalPilot page", () => {
  const draft: Draft = {
    id: "d1",
    status: "pending",
    prompt: "I want to master PostgreSQL in 30 days",
    plan: plan(),
    total_minutes: 195,
    goal_id: null,
    proposal_id: null,
    schedule_error: null,
    model: "claude-opus-5-5",
    created_at: "2026-11-21T10:00:00Z",
    updated_at: "2026-11-21T10:00:00Z",
    decided_at: null,
  };

  function setup(configured = true) {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
    qc.setQueryData(["goalpilot-status"], { configured, model: "claude-opus-5-5" });
    qc.setQueryData(
      ["goal-drafts"],
      [
        {
          id: "d1",
          status: "pending",
          title: "Master PostgreSQL",
          prompt: draft.prompt,
          task_count: 3,
          total_minutes: 195,
          goal_id: null,
          created_at: draft.created_at,
        },
      ],
    );
    qc.setQueryData(["goal-draft", "d1"], draft);
    render(
      <QueryClientProvider client={qc}>
        <PilotView />
      </QueryClientProvider>,
    );
  }

  it("shows the pending draft as an editable plan and updates totals live", async () => {
    setup();
    expect(screen.getByLabelText("Goal title")).toHaveValue("Master PostgreSQL");
    expect(screen.getByText("How many hours a day can you give this?")).toBeInTheDocument();
    expect(screen.getByText("After: Read architecture chapter")).toBeInTheDocument();
    expect(screen.getByText(/3h 15m · 3 tasks/)).toBeInTheDocument();

    const ms2 = screen.getByRole("region", { name: "Milestone 2" });
    await userEvent.click(within(ms2).getByRole("button", { name: "Remove task Benchmark indexes" }));
    expect(screen.getByText(/1h 45m · 2 tasks/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save changes" })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Create goal/ })).toBeEnabled();
  });

  it("blocks approval while the plan is invalid", async () => {
    setup();
    await userEvent.clear(screen.getByLabelText("Goal title"));
    expect(screen.getByText("The goal needs a title.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Create goal/ })).toBeDisabled();
  });

  it("explains how to enable AI when no key is set", () => {
    setup(false);
    expect(screen.getByRole("note")).toHaveTextContent("ANTHROPIC_API_KEY");
    expect(screen.getByRole("button", { name: /Draft plan/ })).toBeDisabled();
  });
});
