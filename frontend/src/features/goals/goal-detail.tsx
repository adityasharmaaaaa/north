"use client";

import { ArrowLeft, Link2, Pencil, Plus, Sparkles, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { useQuickAdd } from "@/components/shell/quick-add";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState, ErrorNote, Skeleton } from "@/components/ui/feedback";
import { Select } from "@/components/ui/input";
import { ProgressBar } from "@/components/ui/progress";
import { TabList, TabPanel, Tabs } from "@/components/ui/tabs";
import { ActivityPanel } from "@/features/activity/activity-panel";
import { useTasks } from "@/features/tasks/api";
import { useCompleteTask } from "@/features/tasks/complete";
import { KanbanBoard } from "@/features/tasks/kanban";
import { TaskRow } from "@/features/tasks/task-row";
import { TaskSheet } from "@/features/tasks/task-sheet";
import { PRIORITY_TONE } from "@/features/shared/options";
import { errorMessage } from "@/lib/api/client";
import { minutesLabel, percent, titleCase } from "@/lib/utils";

import { useGoal, useGoalMutations, useGoals } from "./api";
import { GoalCard, HealthBadge, healthTone } from "./goal-bits";
import { GoalFormDialog } from "./goal-form";
import { Milestones } from "./milestones";

export function GoalDetailView({ id }: { id: string }) {
  const { data: goal, isLoading, error } = useGoal(id);
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [openTask, setOpenTask] = useState<string | null>(null);
  const { remove } = useGoalMutations();
  const router = useRouter();
  const add = useQuickAdd();

  if (error) return <ErrorNote message={errorMessage(error)} />;
  if (isLoading || !goal) return <Skeleton className="h-64" />;

  return (
    <div className="space-y-6">
      <div>
        <Link href="/goals" className="mb-3 inline-flex items-center gap-1 text-xs text-muted hover:text-text">
          <ArrowLeft className="size-3.5" /> All goals
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="mb-1 flex flex-wrap items-center gap-1.5">
              <Badge tone="accent">{titleCase(goal.horizon)}</Badge>
              <Badge tone={PRIORITY_TONE[goal.priority]}>{titleCase(goal.priority)}</Badge>
              {goal.status !== "active" ? <Badge>{titleCase(goal.status)}</Badge> : null}
              <HealthBadge goal={goal} />
            </div>
            <h1 className="font-display text-2xl font-medium tracking-tight">{goal.title}</h1>
            {goal.parent ? (
              <p className="mt-1 text-sm text-muted">
                Supports{" "}
                <Link className="text-accent hover:underline" href={`/goals/${goal.parent.id}`}>
                  {goal.parent.title}
                </Link>
              </p>
            ) : null}
          </div>
          <div className="flex gap-2">
            <Link href={`/planner?goal=${goal.id}`}>
              <Button>
                <Sparkles className="size-4" /> Plan this goal
              </Button>
            </Link>
            <Button variant="secondary" onClick={() => setEditing(true)}>
              <Pencil className="size-4" /> Edit
            </Button>
            <Button variant="ghost" size="icon" aria-label="Delete goal" onClick={() => setDeleting(true)}>
              <Trash2 className="size-4" />
            </Button>
          </div>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardBody className="space-y-4">
            <div className="flex items-end justify-between">
              <div>
                <p className="text-xs text-muted">Progress</p>
                <p className="text-3xl font-semibold tabular-nums">{percent(goal.progress)}</p>
              </div>
              <div className="text-right text-xs text-muted">
                {goal.expected_progress != null ? (
                  <p>{percent(goal.expected_progress)} expected by now (estimate)</p>
                ) : null}
                {goal.forecast_date ? <p>At this pace: {goal.forecast_date}</p> : null}
              </div>
            </div>
            <ProgressBar
              value={goal.progress}
              marker={goal.expected_progress}
              tone={healthTone(goal.health)}
              label="Goal progress"
              className="h-2"
            />
            {goal.progress_mode === "metric" ? (
              <p className="text-sm">
                {String(goal.metric_current ?? goal.metric_start)} / {String(goal.metric_target)} {goal.metric_unit}
              </p>
            ) : null}
            {goal.completion_criteria ? (
              <p className="text-sm">
                <span className="text-muted">Done when: </span>
                {goal.completion_criteria}
              </p>
            ) : null}
            {goal.description ? <p className="text-sm whitespace-pre-wrap text-muted">{goal.description}</p> : null}
          </CardBody>
        </Card>
        <Card>
          <CardBody>
            <dl className="grid grid-cols-2 gap-3 text-sm">
              <Stat label="Start">{goal.start_date}</Stat>
              <Stat label="Target">{goal.target_date ?? "—"}</Stat>
              <Stat label="Tasks done">
                {goal.task_counts.completed}/{goal.task_counts.total}
              </Stat>
              <Stat label="Overdue">{goal.task_counts.overdue}</Stat>
              <Stat label="Planned">{minutesLabel(goal.planned_minutes)}</Stat>
              <Stat label="Worked">{minutesLabel(goal.actual_minutes)}</Stat>
            </dl>
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title="Milestones" description="Drag to reorder. Progress counts the tasks inside each one." />
        <CardBody>
          <Milestones goal={goal} />
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="Tasks"
          action={
            <Button size="sm" variant="secondary" onClick={() => add.task({ goal_id: goal.id })}>
              <Plus className="size-3.5" /> Task
            </Button>
          }
        />
        <CardBody>
          <Tabs defaultValue="list">
            <div className="mb-3">
              <TabList
                items={[
                  { value: "list", label: "List" },
                  { value: "board", label: "Board" },
                ]}
              />
            </div>
            <TabPanel value="list">
              <GoalTasks goalId={goal.id} onOpen={setOpenTask} />
            </TabPanel>
            <TabPanel value="board">
              <KanbanBoard goalId={goal.id} onOpen={setOpenTask} />
            </TabPanel>
          </Tabs>
        </CardBody>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="Supporting goals"
            action={
              <Button size="sm" variant="secondary" onClick={() => add.goal(goal.id)}>
                <Plus className="size-3.5" /> Goal
              </Button>
            }
          />
          <CardBody>
            {goal.children.length ? (
              <div className="grid gap-2">
                {goal.children.map((c) => (
                  <GoalCard key={c.id} goal={c} />
                ))}
              </div>
            ) : (
              <p className="text-xs text-muted">
                No supporting goals. Progress of supporting goals blends into this one.
              </p>
            )}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Depends on" />
          <CardBody>
            <GoalDependencies goal={goal} />
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title="History" />
        <CardBody>
          <ActivityPanel entityType="goal" entityId={goal.id} />
        </CardBody>
      </Card>

      <GoalFormDialog open={editing} onOpenChange={setEditing} goal={goal} />
      <TaskSheet taskId={openTask} onClose={() => setOpenTask(null)} onOpen={setOpenTask} />
      <Dialog
        open={deleting}
        onOpenChange={setDeleting}
        title="Delete this goal?"
        description="Milestones are deleted with it. Tasks are kept but unlinked; supporting goals become top-level."
        footer={
          <>
            <Button variant="secondary" onClick={() => setDeleting(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={remove.isPending}
              onClick={async () => {
                await remove.mutateAsync(goal.id);
                router.push("/goals");
              }}
            >
              Delete goal
            </Button>
          </>
        }
      />
    </div>
  );
}

function Stat({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 font-medium tabular-nums">{children}</dd>
    </div>
  );
}

function GoalTasks({ goalId, onOpen }: { goalId: string; onOpen: (id: string) => void }) {
  const { data, isLoading } = useTasks({
    goal_id: goalId,
    top_level: true,
    include_completed: true,
    order: "due",
    limit: 200,
  });
  const { complete, dialog } = useCompleteTask();
  if (isLoading) return <Skeleton className="h-24" />;
  if (!data?.items.length)
    return (
      <EmptyState
        title="No tasks linked yet"
        description="Add tasks here or link existing ones from the task editor."
      />
    );
  return (
    <>
      <ul className="-mx-4 divide-y divide-border">
        {data.items.map((t) => (
          <TaskRow key={t.id} task={t} onOpen={onOpen} onComplete={(id) => complete(id)} />
        ))}
      </ul>
      {dialog}
    </>
  );
}

function GoalDependencies({
  goal,
}: {
  goal: {
    id: string;
    dependencies: { id: string; title: string; status: string }[];
    dependents: { id: string; title: string }[];
  };
}) {
  const goals = useGoals();
  const { addDependency, removeDependency } = useGoalMutations();
  const [pick, setPick] = useState("");
  const taken = new Set([goal.id, ...goal.dependencies.map((d) => d.id)]);
  return (
    <div className="space-y-3">
      {goal.dependencies.length ? (
        <ul className="space-y-1">
          {goal.dependencies.map((d) => (
            <li key={d.id} className="flex items-center gap-2 text-sm">
              <Link2 className="size-3.5 text-muted" aria-hidden />
              <Link href={`/goals/${d.id}`} className="flex-1 truncate hover:underline">
                {d.title}
              </Link>
              <Badge>{titleCase(d.status)}</Badge>
              <Button
                size="sm"
                variant="ghost"
                aria-label={`Remove dependency on ${d.title}`}
                onClick={() => removeDependency.mutate({ id: goal.id, dependsOn: d.id })}
              >
                <X className="size-3.5" />
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-muted">No dependencies.</p>
      )}
      {goal.dependents.length ? (
        <p className="text-xs text-muted">Required by: {goal.dependents.map((d) => d.title).join(", ")}</p>
      ) : null}
      <div className="flex gap-2">
        <Select aria-label="Goal this depends on" value={pick} onChange={(e) => setPick(e.target.value)}>
          <option value="">Choose a goal…</option>
          {goals.data
            ?.filter((g) => !taken.has(g.id))
            .map((g) => (
              <option key={g.id} value={g.id}>
                {g.title}
              </option>
            ))}
        </Select>
        <Button
          variant="secondary"
          disabled={!pick}
          onClick={() => addDependency.mutate({ id: goal.id, dependsOn: pick }, { onSuccess: () => setPick("") })}
        >
          Add
        </Button>
      </div>
    </div>
  );
}
