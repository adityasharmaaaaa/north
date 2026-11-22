import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import { SidebarNav } from "@/components/shell/sidebar";
import { NAV } from "@/components/shell/nav";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/input";
import { ProgressBar } from "@/components/ui/progress";
import { HealthBadge } from "@/features/goals/goal-bits";
import { TaskRow } from "@/features/tasks/task-row";
import type { S } from "@/lib/api/client";

vi.mock("next/navigation", () => ({ usePathname: () => "/tasks" }));

function withQuery(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  qc.setQueryData(["me"], {
    id: "u",
    email: "me@x.test",
    display_name: "Me",
    timezone: "Asia/Kolkata",
    created_at: "",
  });
  return <QueryClientProvider client={qc}>{ui}</QueryClientProvider>;
}

describe("design system primitives", () => {
  it("disables a loading button and marks it busy", async () => {
    const onClick = vi.fn();
    render(
      <Button loading onClick={onClick}>
        Save
      </Button>,
    );
    const btn = screen.getByRole("button", { name: "Save" });
    expect(btn).toBeDisabled();
    expect(btn).toHaveAttribute("aria-busy", "true");
    await userEvent.click(btn);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("wires a field label and announces errors", () => {
    render(
      <Field id="email" label="Email" error="Required">
        <Input id="email" />
      </Field>,
    );
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Required");
  });

  it("exposes progress to assistive tech", () => {
    render(<ProgressBar value={0.42} label="Goal progress" />);
    expect(screen.getByRole("progressbar", { name: "Goal progress" })).toHaveAttribute("aria-valuenow", "42");
  });

  it("renders badges and empty states", () => {
    render(
      <>
        <Badge tone="danger">Overdue</Badge>
        <EmptyState title="Nothing here" description="Add something" />
      </>,
    );
    expect(screen.getByText("Overdue")).toBeInTheDocument();
    expect(screen.getByText("Nothing here")).toBeInTheDocument();
  });

  it("opens an accessible dialog and closes it", async () => {
    const onOpenChange = vi.fn();
    render(
      <Dialog open onOpenChange={onOpenChange} title="New task">
        <p>body</p>
      </Dialog>,
    );
    expect(screen.getByRole("dialog", { name: "New task" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});

describe("shell", () => {
  it("lists every section, with later phases disabled", () => {
    render(<SidebarNav />);
    expect(NAV).toHaveLength(16);
    expect(screen.getByRole("link", { name: "Habits" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Knowledge Hub" })).toHaveAttribute("href", "/notes");
    expect(screen.getByRole("link", { name: "Journal" })).toHaveAttribute("href", "/journal");
    expect(screen.getByRole("link", { name: "Planner" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Tasks" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Calendar" })).not.toHaveAttribute("aria-current");
    expect(screen.getByRole("link", { name: "Finance" })).toHaveAttribute("href", "/finance");
    const assistant = screen.getByText("AI Assistant").closest("[aria-disabled]");
    expect(assistant).toHaveAttribute("aria-disabled", "true");
    expect(screen.queryByRole("link", { name: /AI Assistant/ })).toBeNull();
  });
});

describe("feature components", () => {
  const task = {
    id: "t1",
    title: "Write report",
    status: "todo",
    priority: "high",
    due_at: "2020-01-01T00:00:00Z",
    due_all_day: true,
    overdue: true,
    tags: [{ id: "g", name: "deep", color: null }],
    goal: { id: "g1", title: "Graduate", status: "active" },
    milestone_title: null,
    subtask_count: 2,
    subtasks_completed: 1,
    estimated_minutes: 90,
    recurrence_rule: null,
  } as unknown as S["TaskOut"];

  it("renders a task row and completes through the callback", async () => {
    const onComplete = vi.fn();
    const onOpen = vi.fn();
    render(withQuery(<TaskRow task={task} onOpen={onOpen} onComplete={onComplete} />));
    expect(screen.getByText("High")).toBeInTheDocument();
    expect(screen.getByText("1/2 subtasks")).toBeInTheDocument();
    expect(screen.getByText("1h 30m")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: "Complete Write report" }));
    expect(onComplete).toHaveBeenCalledWith("t1");
    await userEvent.click(screen.getByText("Write report"));
    expect(onOpen).toHaveBeenCalledWith("t1");
  });

  it("labels goal health as an estimate", () => {
    render(<HealthBadge goal={{ health: "at_risk", expected_progress: 0.5 }} />);
    const badge = screen.getByText("At risk");
    expect(badge.closest("[title]")?.getAttribute("title")).toMatch(/Estimate/);
  });
});
