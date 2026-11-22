"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { useAreas } from "@/features/me/api";
import { ProjectSelect } from "@/features/projects/project-select";
import { GOAL_STATUSES, HORIZONS, PRIORITIES } from "@/features/shared/options";
import type { S } from "@/lib/api/client";
import { titleCase } from "@/lib/utils";

import { useGoalMutations, useGoals } from "./api";

type Draft = {
  title: string;
  description: string;
  completion_criteria: string;
  horizon: S["GoalHorizon"];
  status: S["GoalStatus"];
  priority: S["Priority"];
  parent_goal_id: string;
  area_id: string;
  project_id: string;
  start_date: string;
  target_date: string;
  progress_mode: S["ProgressMode"];
  manual_progress: string;
  metric_unit: string;
  metric_start: string;
  metric_target: string;
  metric_current: string;
};

const num = (v: string | number | null | undefined) => (v === null || v === undefined ? "" : String(v));

function initial(goal?: S["GoalOut"], parentId?: string | null): Draft {
  return {
    title: goal?.title ?? "",
    description: goal?.description ?? "",
    completion_criteria: goal?.completion_criteria ?? "",
    horizon: goal?.horizon ?? "quarterly",
    status: goal?.status ?? "active",
    priority: goal?.priority ?? "medium",
    parent_goal_id: goal?.parent_goal_id ?? parentId ?? "",
    area_id: goal?.area_id ?? "",
    project_id: goal?.project_id ?? "",
    start_date: goal?.start_date ?? "",
    target_date: goal?.target_date ?? "",
    progress_mode: goal?.progress_mode ?? "tasks",
    manual_progress: goal?.manual_progress != null ? String(Math.round(Number(goal.manual_progress) * 100)) : "",
    metric_unit: goal?.metric_unit ?? "",
    metric_start: num(goal?.metric_start),
    metric_target: num(goal?.metric_target),
    metric_current: num(goal?.metric_current),
  };
}

export function GoalFormDialog({
  open,
  onOpenChange,
  goal,
  parentId,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  goal?: S["GoalOut"];
  parentId?: string | null;
  onSaved?: (goal: S["GoalDetail"]) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={goal ? "Edit goal" : "New goal"} className="max-w-xl">
      {open ? (
        <GoalForm
          goal={goal}
          parentId={parentId}
          onDone={(g) => {
            onOpenChange(false);
            onSaved?.(g);
          }}
        />
      ) : null}
    </Dialog>
  );
}

function GoalForm({
  goal,
  parentId,
  onDone,
}: {
  goal?: S["GoalOut"];
  parentId?: string | null;
  onDone: (g: S["GoalDetail"]) => void;
}) {
  const [d, setD] = useState<Draft>(() => initial(goal, parentId));
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((p) => ({ ...p, [k]: v }));
  const goals = useGoals();
  const areas = useAreas();
  const { create, update } = useGoalMutations();

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = {
      title: d.title.trim(),
      description: d.description || null,
      completion_criteria: d.completion_criteria || null,
      horizon: d.horizon,
      status: d.status,
      priority: d.priority,
      parent_goal_id: d.parent_goal_id || null,
      area_id: d.area_id || null,
      project_id: d.project_id || null,
      start_date: d.start_date || null,
      target_date: d.target_date || null,
      progress_mode: d.progress_mode,
      manual_progress:
        d.progress_mode === "manual" && d.manual_progress !== "" ? Number(d.manual_progress) / 100 : null,
      metric_unit: d.metric_unit || null,
      metric_start: d.metric_start === "" ? null : Number(d.metric_start),
      metric_target: d.metric_target === "" ? null : Number(d.metric_target),
      metric_current: d.metric_current === "" ? null : Number(d.metric_current),
    };
    if (goal) {
      const { start_date, ...rest } = body;
      onDone(await update.mutateAsync({ id: goal.id, ...rest, ...(start_date ? { start_date } : {}) }));
    } else {
      onDone(await create.mutateAsync(body));
    }
  }

  const parents = goals.data?.filter((g) => g.id !== goal?.id) ?? [];

  return (
    <form onSubmit={submit} className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      <Field id="g-title" label="Goal" className="sm:col-span-2">
        <Input
          id="g-title"
          autoFocus
          required
          maxLength={300}
          value={d.title}
          onChange={(e) => set("title", e.target.value)}
          placeholder="e.g. Run a sub-25 minute 5K"
        />
      </Field>
      <Field id="g-criteria" label="Done when…" className="sm:col-span-2" hint="Concrete completion criteria">
        <Input
          id="g-criteria"
          value={d.completion_criteria}
          onChange={(e) => set("completion_criteria", e.target.value)}
        />
      </Field>
      <Field id="g-desc" label="Why it matters" className="sm:col-span-2">
        <Textarea id="g-desc" value={d.description} onChange={(e) => set("description", e.target.value)} />
      </Field>
      <Field id="g-horizon" label="Horizon">
        <Select id="g-horizon" value={d.horizon} onChange={(e) => set("horizon", e.target.value as S["GoalHorizon"])}>
          {HORIZONS.map((h) => (
            <option key={h} value={h}>
              {titleCase(h)}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="g-priority" label="Priority">
        <Select id="g-priority" value={d.priority} onChange={(e) => set("priority", e.target.value as S["Priority"])}>
          {PRIORITIES.map((p) => (
            <option key={p} value={p}>
              {titleCase(p)}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="g-start" label="Start date" hint={goal ? undefined : "Defaults to today"}>
        <Input id="g-start" type="date" value={d.start_date} onChange={(e) => set("start_date", e.target.value)} />
      </Field>
      <Field id="g-target" label="Target date">
        <Input
          id="g-target"
          type="date"
          value={d.target_date}
          min={d.start_date || undefined}
          onChange={(e) => set("target_date", e.target.value)}
        />
      </Field>
      <Field id="g-status" label="Status">
        <Select id="g-status" value={d.status} onChange={(e) => set("status", e.target.value as S["GoalStatus"])}>
          {GOAL_STATUSES.map((s) => (
            <option key={s} value={s}>
              {titleCase(s)}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="g-parent" label="Supports goal">
        <Select id="g-parent" value={d.parent_goal_id} onChange={(e) => set("parent_goal_id", e.target.value)}>
          <option value="">None (top level)</option>
          {parents.map((g) => (
            <option key={g.id} value={g.id}>
              {g.title}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="g-area" label="Area">
        <Select id="g-area" value={d.area_id} onChange={(e) => set("area_id", e.target.value)}>
          <option value="">No area</option>
          {areas.data?.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="g-project" label="Project">
        <ProjectSelect id="g-project" value={d.project_id} onChange={(v) => set("project_id", v)} />
      </Field>
      <Field id="g-mode" label="Measure progress by">
        <Select
          id="g-mode"
          value={d.progress_mode}
          onChange={(e) => set("progress_mode", e.target.value as S["ProgressMode"])}
        >
          <option value="tasks">Completed tasks</option>
          <option value="manual">Manual percentage</option>
          <option value="metric">A number (metric)</option>
        </Select>
      </Field>
      {d.progress_mode === "manual" ? (
        <Field id="g-manual" label="Progress (%)">
          <Input
            id="g-manual"
            type="number"
            min={0}
            max={100}
            value={d.manual_progress}
            onChange={(e) => set("manual_progress", e.target.value)}
          />
        </Field>
      ) : null}
      {d.progress_mode === "metric" ? (
        <div className="grid grid-cols-2 gap-4 sm:col-span-2 sm:grid-cols-4">
          <Field id="g-unit" label="Unit">
            <Input
              id="g-unit"
              value={d.metric_unit}
              placeholder="km, INR…"
              onChange={(e) => set("metric_unit", e.target.value)}
            />
          </Field>
          <Field id="g-mstart" label="Start">
            <Input
              id="g-mstart"
              type="number"
              step="any"
              required
              value={d.metric_start}
              onChange={(e) => set("metric_start", e.target.value)}
            />
          </Field>
          <Field id="g-mtarget" label="Target">
            <Input
              id="g-mtarget"
              type="number"
              step="any"
              required
              value={d.metric_target}
              onChange={(e) => set("metric_target", e.target.value)}
            />
          </Field>
          <Field id="g-mcur" label="Current">
            <Input
              id="g-mcur"
              type="number"
              step="any"
              value={d.metric_current}
              onChange={(e) => set("metric_current", e.target.value)}
            />
          </Field>
        </div>
      ) : null}
      <div className="flex justify-end sm:col-span-2">
        <Button type="submit" loading={create.isPending || update.isPending}>
          {goal ? "Save goal" : "Create goal"}
        </Button>
      </div>
    </form>
  );
}
