import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Project } from "@/features/projects/api";
import { parseStack } from "@/features/projects/options";
import { ProjectCard } from "@/features/projects/project-bits";
import { ProjectFormDialog } from "@/features/projects/project-form";
import { buildTimeline, type TimelineItem } from "@/features/projects/timeline";
import { api } from "@/lib/api/client";

afterEach(() => vi.restoreAllMocks());

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

function project(over: Partial<Project> = {}): Project {
  return {
    id: "p1",
    name: "Command Center",
    description: "Personal OS",
    status: "active",
    repo_url: null,
    deploy_url: null,
    tech_stack: ["Next.js", "FastAPI"],
    objectives: null,
    area_id: null,
    color: "teal",
    position: "a0",
    created_at: "2026-11-01T00:00:00Z",
    updated_at: "2026-11-01T00:00:00Z",
    task_count: 4,
    tasks_done: 2,
    open_bugs: 1,
    progress: 0.5714,
    minutes_this_week: 90,
    total_minutes: 300,
    goal_count: 1,
    next_milestone: {
      id: "m1",
      goal_id: "g1",
      goal_title: "Ship v1",
      title: "Alpha",
      target_date: "2026-11-29",
      status: "pending",
    },
    ...over,
  };
}

const item = (over: Partial<TimelineItem>): TimelineItem => ({
  id: "x",
  kind: "task",
  title: "Task",
  date: "2026-11-25",
  done: false,
  ...over,
});

describe("buildTimeline", () => {
  it("covers today and every item in whole Monday weeks, at least minWeeks long", () => {
    // Sunday 22 Nov 2026; one task the Wednesday after.
    const tl = buildTimeline([item({})], "2026-11-22", 4);
    expect(tl.start).toBe("2026-11-16");
    expect(tl.weeks).toEqual(["2026-11-16", "2026-11-23", "2026-11-30", "2026-12-07"]);
    expect(tl.end).toBe("2026-12-14");
    // Days are centred: Sunday is day 6 of 28, the Wednesday day 9.
    expect(tl.todayX).toBeCloseTo(6.5 / 28);
    expect(tl.tasks[0]!.x).toBeCloseTo(9.5 / 28);
  });

  it("starts at an earlier item, grows past minWeeks, and splits and sorts lanes", () => {
    const tl = buildTimeline(
      [
        item({ id: "late", date: "2027-01-20", title: "B" }),
        item({ id: "ms", kind: "milestone", date: "2026-12-01" }),
        item({ id: "old", kind: "bug", date: "2026-11-03", done: true }),
        item({ id: "same", date: "2027-01-20", title: "A" }),
      ],
      "2026-11-22",
      2,
    );
    expect(tl.start).toBe("2026-11-02");
    expect(tl.weeks).toHaveLength(12); // 2 Nov to the week of 18 Jan
    expect(tl.milestones.map((m) => m.id)).toEqual(["ms"]);
    expect(tl.tasks.map((t) => t.id)).toEqual(["old", "same", "late"]);
    expect(tl.tasks.every((t) => t.x > 0 && t.x < 1)).toBe(true);
  });
});

describe("parseStack", () => {
  it("splits on commas and drops blanks", () => {
    expect(parseStack(" React, FastAPI ,, Postgres ")).toEqual(["React", "FastAPI", "Postgres"]);
    expect(parseStack("")).toEqual([]);
  });
});

describe("ProjectCard", () => {
  it("shows progress, bugs, hours and the next milestone, and links to the project", () => {
    wrap(<ProjectCard project={project()} />);
    expect(screen.getByRole("link")).toHaveAttribute("href", "/projects/p1");
    expect(screen.getByText("2/4 tasks")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Command Center progress" })).toHaveAttribute("aria-valuenow", "57");
    expect(screen.getByText("1 open bug")).toBeInTheDocument();
    expect(screen.getByText("1h 30m this week")).toBeInTheDocument();
    expect(screen.getByText("Alpha · 2026-11-29")).toBeInTheDocument();
    expect(screen.getByText("Active")).toBeInTheDocument();
  });
});

describe("ProjectFormDialog", () => {
  it("creates a project with cleaned links and stack", async () => {
    vi.spyOn(api, "GET").mockResolvedValue({ data: [], response: new Response() } as never);
    const post = vi.spyOn(api, "POST").mockResolvedValue({
      data: { ...project(), weekly_minutes: [], goals: [], milestones: [] },
      response: new Response(),
    } as never);
    const saved = vi.fn();
    wrap(<ProjectFormDialog open onOpenChange={() => {}} onSaved={saved} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Name"), "Command Center");
    await user.type(screen.getByLabelText("Repository URL"), "https://github.com/me/cc");
    await user.type(screen.getByLabelText(/Tech stack/), "Next.js, FastAPI,");
    await user.click(screen.getByLabelText("Plum"));
    await user.click(screen.getByRole("button", { name: "Create project" }));
    expect(post).toHaveBeenCalledWith("/api/v1/projects", {
      body: expect.objectContaining({
        name: "Command Center",
        repo_url: "https://github.com/me/cc",
        deploy_url: null,
        tech_stack: ["Next.js", "FastAPI"],
        status: "active",
        color: "plum",
      }),
    });
    await waitFor(() => expect(saved).toHaveBeenCalledWith("p1"));
  });
});
