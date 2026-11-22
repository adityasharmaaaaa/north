"use client";

import { Inbox, Search } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState, Skeleton } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/input";
import { useQuickAdd } from "@/components/shell/quick-add";
import { useGoals } from "@/features/goals/api";
import { PRIORITIES, TASK_STATUSES } from "@/features/shared/options";
import type { S } from "@/lib/api/client";
import { titleCase } from "@/lib/utils";

import { useTasks, type TaskQuery } from "./api";
import { useCompleteTask } from "./complete";
import { TaskRow } from "./task-row";

export function TaskList({ onOpen }: { onOpen: (id: string) => void }) {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("open");
  const [priority, setPriority] = useState("");
  const [goal, setGoal] = useState("");
  const [order, setOrder] = useState<NonNullable<TaskQuery["order"]>>("due");
  const [limit, setLimit] = useState(100);
  const goals = useGoals();
  const add = useQuickAdd();
  const { complete, dialog } = useCompleteTask();

  const query: TaskQuery = {
    q: q || undefined,
    status: status === "open" || status === "all" || status === "overdue" ? undefined : [status as S["TaskStatus"]],
    include_completed: status === "all",
    overdue: status === "overdue" ? true : undefined,
    priority: priority ? [priority as S["Priority"]] : undefined,
    goal_id: goal || undefined,
    top_level: !q,
    order,
    limit,
  };
  const { data, isLoading, isFetching } = useTasks(query);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-48 flex-1">
          <Search className="absolute top-2.5 left-2.5 size-4 text-muted" aria-hidden />
          <Input
            aria-label="Search tasks"
            placeholder="Search tasks…"
            className="pl-8"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </div>
        <Select
          aria-label="Status filter"
          className="w-auto"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
        >
          <option value="open">Open</option>
          <option value="overdue">Overdue</option>
          <option value="all">All</option>
          {TASK_STATUSES.map((s) => (
            <option key={s} value={s}>
              {titleCase(s)}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Priority filter"
          className="w-auto"
          value={priority}
          onChange={(e) => setPriority(e.target.value)}
        >
          <option value="">Any priority</option>
          {PRIORITIES.map((p) => (
            <option key={p} value={p}>
              {titleCase(p)}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Goal filter"
          className="w-auto max-w-48"
          value={goal}
          onChange={(e) => setGoal(e.target.value)}
        >
          <option value="">Any goal</option>
          {goals.data?.map((g) => (
            <option key={g.id} value={g.id}>
              {g.title}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Sort"
          className="w-auto"
          value={order}
          onChange={(e) => setOrder(e.target.value as typeof order)}
        >
          <option value="due">By due date</option>
          <option value="priority">By priority</option>
          <option value="sort">Manual order</option>
          <option value="created">Newest</option>
        </Select>
      </div>
      <Card aria-busy={isFetching}>
        {isLoading ? (
          <div className="space-y-2 p-4">
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
          </div>
        ) : data?.items.length ? (
          <ul className="divide-y divide-border">
            {data.items.map((t) => (
              <TaskRow key={t.id} task={t} onOpen={onOpen} onComplete={(id) => complete(id)} />
            ))}
          </ul>
        ) : (
          <div className="p-4">
            <EmptyState
              icon={<Inbox className="size-6" />}
              title={q || priority || goal || status !== "open" ? "No tasks match these filters" : "No open tasks"}
              description="Tasks are the only to-do list in the app: link them to goals and schedule them on the calendar."
              action={<Button onClick={() => add.task()}>New task</Button>}
            />
          </div>
        )}
      </Card>
      {data?.next_cursor ? (
        <div className="flex justify-center">
          <Button variant="secondary" onClick={() => setLimit((l) => l + 100)}>
            Show more
          </Button>
        </div>
      ) : null}
      {dialog}
    </div>
  );
}
