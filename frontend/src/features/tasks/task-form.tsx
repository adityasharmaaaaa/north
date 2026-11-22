"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { useGoal, useGoals } from "@/features/goals/api";
import { TopicSelect } from "@/features/learning/topic-select";
import { ProjectSelect } from "@/features/projects/project-select";
import { useAreas, useTags, useTimezone } from "@/features/me/api";
import { PRIORITIES, TASK_STATUSES } from "@/features/shared/options";
import { RecurrenceField } from "@/features/shared/recurrence-field";
import type { S } from "@/lib/api/client";
import { isoToLocalInput, localDate, localInputToIso } from "@/lib/time";
import { cn, titleCase } from "@/lib/utils";

import { useTaskMutations } from "./api";

export interface TaskDefaults {
  goal_id?: string | null;
  milestone_id?: string | null;
  parent_task_id?: string | null;
  topic_id?: string | null;
  project_id?: string | null;
  kind?: S["TaskKind"];
  status?: S["TaskStatus"];
}

type Draft = {
  title: string;
  description: string;
  status: S["TaskStatus"];
  priority: S["Priority"];
  goal_id: string;
  milestone_id: string;
  area_id: string;
  topic_id: string;
  project_id: string;
  kind: S["TaskKind"];
  due_date: string;
  due_time: string;
  due_all_day: boolean;
  estimated_minutes: string;
  difficulty: string;
  energy: string;
  recurrence_rule: string;
  tag_ids: string[];
  blocked_reason: string;
};

function initial(task: S["TaskOut"] | undefined, defaults: TaskDefaults, tz: string): Draft {
  const due = task?.due_at ? isoToLocalInput(task.due_at, tz) : "";
  return {
    title: task?.title ?? "",
    description: task?.description ?? "",
    status: task?.status ?? defaults.status ?? "todo",
    priority: task?.priority ?? "medium",
    goal_id: task?.goal_id ?? defaults.goal_id ?? "",
    milestone_id: task?.milestone_id ?? defaults.milestone_id ?? "",
    area_id: task?.area_id ?? "",
    topic_id: task?.topic_id ?? defaults.topic_id ?? "",
    project_id: task?.project_id ?? defaults.project_id ?? "",
    kind: task?.kind ?? defaults.kind ?? "task",
    due_date: due.slice(0, 10),
    due_time: task?.due_all_day ? "" : due.slice(11, 16),
    due_all_day: task?.due_all_day ?? false,
    estimated_minutes: task?.estimated_minutes?.toString() ?? "",
    difficulty: task?.difficulty?.toString() ?? "",
    energy: task?.energy ?? "",
    recurrence_rule: task?.recurrence_rule ?? "",
    tag_ids: task?.tags.map((t) => t.id) ?? [],
    blocked_reason: task?.blocked_reason ?? "",
  };
}

export function TaskFormDialog({
  open,
  onOpenChange,
  task,
  defaults = {},
  onSaved,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  task?: S["TaskOut"];
  defaults?: TaskDefaults;
  onSaved?: (task: S["TaskDetail"]) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={task ? "Edit task" : "New task"} className="max-w-xl">
      {open ? (
        <TaskForm
          task={task}
          defaults={defaults}
          onDone={(t) => {
            onOpenChange(false);
            onSaved?.(t);
          }}
        />
      ) : null}
    </Dialog>
  );
}

function TaskForm({
  task,
  defaults,
  onDone,
}: {
  task?: S["TaskOut"];
  defaults: TaskDefaults;
  onDone: (t: S["TaskDetail"]) => void;
}) {
  const tz = useTimezone();
  const [d, setD] = useState<Draft>(() => initial(task, defaults, tz));
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((prev) => ({ ...prev, [k]: v }));
  const goals = useGoals();
  const goal = useGoal(d.goal_id);
  const areas = useAreas();
  const tags = useTags();
  const { create, update } = useTaskMutations();
  const busy = create.isPending || update.isPending;

  function dueAt(): string | null {
    if (!d.due_date) return null;
    return localInputToIso(`${d.due_date}T${d.due_all_day || !d.due_time ? "00:00" : d.due_time}`, tz);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const allDay = !!d.due_date && (d.due_all_day || !d.due_time);
    const body = {
      title: d.title.trim(),
      description: d.description || null,
      status: d.status,
      priority: d.priority,
      goal_id: d.goal_id || null,
      milestone_id: d.milestone_id || null,
      area_id: d.area_id || null,
      topic_id: d.topic_id || null,
      project_id: d.project_id || null,
      kind: d.kind,
      due_at: dueAt(),
      due_all_day: allDay,
      estimated_minutes: d.estimated_minutes ? Number(d.estimated_minutes) : null,
      difficulty: d.difficulty ? Number(d.difficulty) : null,
      energy: (d.energy || null) as S["Energy"] | null,
      recurrence_rule: d.recurrence_rule || null,
      tag_ids: d.tag_ids,
      blocked_reason: d.status === "blocked" ? d.blocked_reason || null : null,
    };
    const saved = task
      ? await update.mutateAsync({ id: task.id, ...body })
      : await create.mutateAsync({ ...body, parent_task_id: defaults.parent_task_id ?? null });
    onDone(saved);
  }

  return (
    <form onSubmit={submit} className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      <Field id="t-title" label="Title" className="sm:col-span-2">
        <Input
          id="t-title"
          autoFocus
          required
          maxLength={500}
          value={d.title}
          onChange={(e) => set("title", e.target.value)}
        />
      </Field>
      <Field id="t-desc" label="Notes" className="sm:col-span-2">
        <Textarea
          id="t-desc"
          value={d.description}
          onChange={(e) => set("description", e.target.value)}
          placeholder="Markdown supported"
        />
      </Field>
      <Field id="t-status" label="Status">
        <Select id="t-status" value={d.status} onChange={(e) => set("status", e.target.value as S["TaskStatus"])}>
          {TASK_STATUSES.map((s) => (
            <option key={s} value={s}>
              {titleCase(s)}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="t-priority" label="Priority">
        <Select id="t-priority" value={d.priority} onChange={(e) => set("priority", e.target.value as S["Priority"])}>
          {PRIORITIES.map((p) => (
            <option key={p} value={p}>
              {titleCase(p)}
            </option>
          ))}
        </Select>
      </Field>
      {d.status === "blocked" ? (
        <Field id="t-blocked" label="Blocked because" className="sm:col-span-2">
          <Input id="t-blocked" value={d.blocked_reason} onChange={(e) => set("blocked_reason", e.target.value)} />
        </Field>
      ) : null}
      <Field id="t-goal" label="Goal">
        <Select
          id="t-goal"
          value={d.goal_id}
          onChange={(e) => setD((p) => ({ ...p, goal_id: e.target.value, milestone_id: "" }))}
        >
          <option value="">No goal</option>
          {goals.data?.map((g) => (
            <option key={g.id} value={g.id}>
              {g.title}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="t-ms" label="Milestone">
        <Select
          id="t-ms"
          value={d.milestone_id}
          disabled={!d.goal_id}
          onChange={(e) => set("milestone_id", e.target.value)}
        >
          <option value="">No milestone</option>
          {goal.data?.milestones.map((m) => (
            <option key={m.id} value={m.id}>
              {m.title}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="t-due" label="Due date">
        <Input id="t-due" type="date" value={d.due_date} onChange={(e) => set("due_date", e.target.value)} />
      </Field>
      <Field id="t-time" label="Due time" hint="Leave empty for an all-day deadline">
        <Input
          id="t-time"
          type="time"
          value={d.due_time}
          disabled={!d.due_date}
          onChange={(e) => setD((p) => ({ ...p, due_time: e.target.value, due_all_day: !e.target.value }))}
        />
      </Field>
      <Field id="t-est" label="Estimate (minutes)">
        <Input
          id="t-est"
          type="number"
          min={1}
          max={6000}
          value={d.estimated_minutes}
          onChange={(e) => set("estimated_minutes", e.target.value)}
        />
      </Field>
      <Field id="t-diff" label="Difficulty">
        <Select id="t-diff" value={d.difficulty} onChange={(e) => set("difficulty", e.target.value)}>
          <option value="">—</option>
          {[1, 2, 3, 4, 5].map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="t-energy" label="Energy">
        <Select id="t-energy" value={d.energy} onChange={(e) => set("energy", e.target.value)}>
          <option value="">—</option>
          <option value="low">Low</option>
          <option value="medium">Medium</option>
          <option value="high">High</option>
        </Select>
      </Field>
      <Field id="t-project" label="Project">
        <ProjectSelect id="t-project" value={d.project_id} onChange={(v) => set("project_id", v)} />
      </Field>
      <Field id="t-kind" label="Kind">
        <Select id="t-kind" value={d.kind} onChange={(e) => set("kind", e.target.value as S["TaskKind"])}>
          <option value="task">Task</option>
          <option value="bug">Bug</option>
        </Select>
      </Field>
      <Field id="t-topic" label="Learning topic">
        <TopicSelect id="t-topic" value={d.topic_id} onChange={(v) => set("topic_id", v)} />
      </Field>
      <Field id="t-area" label="Area">
        <Select id="t-area" value={d.area_id} onChange={(e) => set("area_id", e.target.value)}>
          <option value="">No area</option>
          {areas.data
            ?.filter((a) => !a.archived_at || a.id === d.area_id)
            .map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
        </Select>
      </Field>
      {d.due_date ? (
        <div className="sm:col-span-2">
          <RecurrenceField id="t-rrule" value={d.recurrence_rule} onChange={(v) => set("recurrence_rule", v)} />
        </div>
      ) : null}
      {tags.data?.length ? (
        <fieldset className="sm:col-span-2">
          <legend className="mb-1.5 text-xs font-medium text-muted">Tags</legend>
          <div className="flex flex-wrap gap-1.5">
            {tags.data.map((t) => {
              const on = d.tag_ids.includes(t.id);
              return (
                <button
                  type="button"
                  key={t.id}
                  aria-pressed={on}
                  onClick={() => set("tag_ids", on ? d.tag_ids.filter((x) => x !== t.id) : [...d.tag_ids, t.id])}
                  className={cn(
                    "rounded-full border px-2.5 py-0.5 text-xs",
                    on ? "border-accent bg-accent-soft text-accent" : "border-border text-muted hover:text-text",
                  )}
                >
                  {t.name}
                </button>
              );
            })}
          </div>
        </fieldset>
      ) : null}
      <div className="flex justify-end gap-2 sm:col-span-2">
        <Button type="submit" loading={busy}>
          {task ? "Save task" : "Create task"}
        </Button>
      </div>
      <p className="sr-only">
        Times are in {tz}. Today is {localDate(tz)}.
      </p>
    </form>
  );
}
