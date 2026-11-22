"use client";

import { CalendarPlus, Clock, Link2, Pencil, Plus, Timer, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent, type ReactNode } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, Sheet } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/input";
import { ActivityPanel } from "@/features/activity/activity-panel";
import { useFocusMutations } from "@/features/focus/api";
import { useTimezone } from "@/features/me/api";
import { PRIORITY_TONE, recurrenceLabel, TASK_STATUSES } from "@/features/shared/options";
import { errorMessage, type S } from "@/lib/api/client";
import { fmtDue } from "@/lib/time";
import { minutesLabel, titleCase } from "@/lib/utils";

import { useTask, useTaskMutations, useTasks } from "./api";
import { useCompleteTask } from "./complete";
import { LogTimeDialog, ScheduleDialog } from "./session-dialogs";
import { SessionLine } from "./session-list";
import { TaskFormDialog } from "./task-form";
import { TaskCheckbox } from "./task-row";

export function TaskSheet({
  taskId,
  onClose,
  onOpen,
}: {
  taskId: string | null;
  onClose: () => void;
  onOpen: (id: string) => void;
}) {
  const { data: task, isLoading } = useTask(taskId);
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [scheduling, setScheduling] = useState(false);
  const [logging, setLogging] = useState(false);
  const { update, remove } = useTaskMutations();
  const { complete, dialog } = useCompleteTask();
  const tz = useTimezone();
  const focus = useFocusMutations();
  const router = useRouter();
  const startFocus = (id: string) =>
    focus.start.mutate(
      { task_id: id },
      {
        onSuccess: () => {
          onClose();
          router.push("/focus");
        },
        onError: (e) => toast.error(errorMessage(e)),
      },
    );

  return (
    <Sheet
      open={!!taskId}
      onOpenChange={(o) => !o && onClose()}
      title={task?.title ?? "Task"}
      headerAction={
        task ? (
          <>
            <Button variant="ghost" size="icon" aria-label="Edit task" onClick={() => setEditing(true)}>
              <Pencil className="size-4" />
            </Button>
            <Button variant="ghost" size="icon" aria-label="Delete task" onClick={() => setConfirmDelete(true)}>
              <Trash2 className="size-4" />
            </Button>
          </>
        ) : null
      }
    >
      {isLoading || !task ? (
        <div className="space-y-3 p-5">
          <Skeleton className="h-6 w-2/3" />
          <Skeleton className="h-24" />
        </div>
      ) : (
        <div className="space-y-6 p-5">
          <div className="flex items-start gap-3">
            <span className="pt-1">
              <TaskCheckbox task={task} onComplete={(id) => complete(id)} />
            </span>
            <div className="min-w-0 flex-1">
              <h2 className="text-lg leading-snug font-semibold">{task.title}</h2>
              {task.parent ? (
                <button className="mt-1 text-xs text-muted hover:text-text" onClick={() => onOpen(task.parent!.id)}>
                  Subtask of {task.parent.title}
                </button>
              ) : null}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Select
              aria-label="Status"
              className="h-8 w-auto text-xs"
              value={task.status}
              onChange={(e) => {
                const status = e.target.value as S["TaskStatus"];
                if (status === "completed") void complete(task.id);
                else update.mutate({ id: task.id, status });
              }}
            >
              {TASK_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {titleCase(s)}
                </option>
              ))}
            </Select>
            <Badge tone={PRIORITY_TONE[task.priority]}>{titleCase(task.priority)} priority</Badge>
            {task.overdue ? <Badge tone="danger">Overdue</Badge> : null}
            {task.recurrence_rule ? <Badge tone="accent">{recurrenceLabel(task.recurrence_rule)}</Badge> : null}
          </div>

          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
            <Meta label="Goal">
              {task.goal ? (
                <Link className="text-accent hover:underline" href={`/goals/${task.goal.id}`}>
                  {task.goal.title}
                </Link>
              ) : (
                "—"
              )}
            </Meta>
            <Meta label="Milestone">{task.milestone_title ?? "—"}</Meta>
            {task.topic ? (
              <Meta label="Topic">
                <Link
                  className="text-accent hover:underline"
                  href={`/learning/${task.topic.subject_id}?topic=${task.topic.id}`}
                >
                  {task.topic.title}
                </Link>
                <span className="text-muted"> · {task.topic.subject_name}</span>
              </Meta>
            ) : null}
            <Meta label="Due">{task.due_at ? fmtDue(task.due_at, tz, task.due_all_day) : "—"}</Meta>
            <Meta label="Estimate">{task.estimated_minutes ? minutesLabel(task.estimated_minutes) : "—"}</Meta>
            <Meta label="Planned">{minutesLabel(task.planned_minutes)}</Meta>
            <Meta label="Actually worked">{minutesLabel(task.actual_minutes)}</Meta>
            {task.blocked_reason ? <Meta label="Blocked because">{task.blocked_reason}</Meta> : null}
            {task.tags.length ? (
              <Meta label="Tags">
                <span className="flex flex-wrap gap-1">
                  {task.tags.map((t) => (
                    <Badge key={t.id}>{t.name}</Badge>
                  ))}
                </span>
              </Meta>
            ) : null}
          </dl>

          {task.description ? <p className="text-sm whitespace-pre-wrap text-text/90">{task.description}</p> : null}

          <Section
            title="Work sessions"
            action={
              <div className="flex gap-1">
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => setScheduling(true)}
                  disabled={task.status === "completed" || task.status === "archived"}
                >
                  <CalendarPlus className="size-3.5" /> Schedule
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => startFocus(task.id)}
                  loading={focus.start.isPending}
                  disabled={task.status === "completed" || task.status === "archived"}
                >
                  <Timer className="size-3.5" /> Focus
                </Button>
                <Button size="sm" variant="secondary" onClick={() => setLogging(true)}>
                  <Clock className="size-3.5" /> Log time
                </Button>
              </div>
            }
          >
            {task.sessions.length ? (
              <ul className="divide-y divide-border">
                {task.sessions.map((s) => (
                  <SessionLine key={s.id} session={s} />
                ))}
              </ul>
            ) : (
              <p className="text-xs text-muted">
                Nothing scheduled. Schedule a block or drag the task onto the calendar.
              </p>
            )}
          </Section>

          <Subtasks task={task} onOpen={onOpen} />
          <Dependencies task={task} onOpen={onOpen} />

          <Section title="History">
            <ActivityPanel entityType="task" entityId={task.id} />
          </Section>

          <TaskFormDialog open={editing} onOpenChange={setEditing} task={task} />
          <ScheduleDialog
            taskId={task.id}
            defaultMinutes={task.estimated_minutes}
            open={scheduling}
            onOpenChange={setScheduling}
          />
          <LogTimeDialog taskId={task.id} open={logging} onOpenChange={setLogging} />
          <Dialog
            open={confirmDelete}
            onOpenChange={setConfirmDelete}
            title="Delete this task?"
            description="Its subtasks and future planned sessions are deleted too. Past sessions stay in your history."
            footer={
              <>
                <Button variant="secondary" onClick={() => setConfirmDelete(false)}>
                  Cancel
                </Button>
                <Button
                  variant="danger"
                  loading={remove.isPending}
                  onClick={async () => {
                    await remove.mutateAsync(task.id);
                    setConfirmDelete(false);
                    onClose();
                  }}
                >
                  Delete task
                </Button>
              </>
            }
          />
          {dialog}
        </div>
      )}
    </Sheet>
  );
}

function Meta({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 truncate">{children}</dd>
    </div>
  );
}

function Section({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section>
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="text-xs font-semibold tracking-wide text-muted uppercase">{title}</h3>
        {action}
      </div>
      {children}
    </section>
  );
}

function Subtasks({ task, onOpen }: { task: S["TaskDetail"]; onOpen: (id: string) => void }) {
  const [title, setTitle] = useState("");
  const { create } = useTaskMutations();
  const { complete, dialog } = useCompleteTask();

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!title.trim()) return;
    await create.mutateAsync({
      title: title.trim(),
      parent_task_id: task.id,
      goal_id: task.goal_id,
      milestone_id: task.milestone_id,
    });
    setTitle("");
  }

  return (
    <Section title={`Subtasks${task.subtasks.length ? ` · ${task.subtasks_completed}/${task.subtask_count}` : ""}`}>
      <ul className="mb-2 space-y-1">
        {task.subtasks.map((s) => (
          <li key={s.id} className="flex items-center gap-2.5">
            <TaskCheckbox task={s} onComplete={(id) => complete(id)} />
            <button
              className={`truncate text-left text-sm ${s.status === "completed" ? "text-muted line-through" : ""}`}
              onClick={() => onOpen(s.id)}
            >
              {s.title}
            </button>
          </li>
        ))}
      </ul>
      <form onSubmit={add} className="flex gap-2">
        <Input
          aria-label="New subtask"
          placeholder="Add a subtask"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          className="h-8"
        />
        <Button type="submit" size="sm" variant="secondary" loading={create.isPending} aria-label="Add subtask">
          <Plus className="size-3.5" />
        </Button>
      </form>
      {dialog}
    </Section>
  );
}

function Dependencies({ task, onOpen }: { task: S["TaskDetail"]; onOpen: (id: string) => void }) {
  const [adding, setAdding] = useState(false);
  const [q, setQ] = useState("");
  const { addDependency, removeDependency } = useTaskMutations();
  const candidates = useTasks({ q: q || undefined, limit: 8 }, adding);
  const exclude = new Set([task.id, ...task.dependencies.map((d) => d.id)]);

  return (
    <Section
      title="Depends on"
      action={
        <Button size="sm" variant="ghost" onClick={() => setAdding((a) => !a)}>
          <Link2 className="size-3.5" /> {adding ? "Done" : "Add"}
        </Button>
      }
    >
      {task.dependencies.length ? (
        <ul className="mb-2 space-y-1">
          {task.dependencies.map((d) => (
            <li key={d.id} className="flex items-center gap-2 text-sm">
              <button
                className={`flex-1 truncate text-left ${d.status === "completed" ? "text-muted line-through" : ""}`}
                onClick={() => onOpen(d.id)}
              >
                {d.title}
              </button>
              <Button
                size="sm"
                variant="ghost"
                aria-label={`Remove dependency on ${d.title}`}
                onClick={() => removeDependency.mutate({ id: task.id, dependsOn: d.id })}
              >
                <X className="size-3.5" />
              </Button>
            </li>
          ))}
        </ul>
      ) : !adding ? (
        <p className="text-xs text-muted">No dependencies.</p>
      ) : null}
      {task.dependents.length ? (
        <p className="mb-2 text-xs text-muted">Blocks: {task.dependents.map((d) => d.title).join(", ")}</p>
      ) : null}
      {adding ? (
        <div className="space-y-1.5">
          <Input
            aria-label="Search tasks"
            placeholder="Search tasks…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className="h-8"
          />
          <ul className="max-h-48 overflow-y-auto rounded-md border border-border">
            {candidates.data?.items
              .filter((t) => !exclude.has(t.id))
              .map((t) => (
                <li key={t.id}>
                  <button
                    className="w-full truncate px-3 py-1.5 text-left text-sm hover:bg-surface-2"
                    onClick={() => addDependency.mutate({ id: task.id, dependsOn: t.id })}
                  >
                    {t.title}
                  </button>
                </li>
              ))}
          </ul>
        </div>
      ) : null}
    </Section>
  );
}
