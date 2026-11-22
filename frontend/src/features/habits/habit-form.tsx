"use client";

import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ErrorNote } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { useGoals } from "@/features/goals/api";
import { errorMessage } from "@/lib/api/client";
import { cn } from "@/lib/utils";

import { useHabitMutations, type Habit, type HabitSchedule } from "./api";
import { WEEKDAY_SHORT } from "./grid";

const SCHEDULES: { value: HabitSchedule; label: string }[] = [
  { value: "daily", label: "Every day" },
  { value: "weekly", label: "Times a week" },
  { value: "weekdays", label: "On weekdays" },
];

export function HabitFormDialog({
  open,
  onOpenChange,
  habit,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  habit?: Habit;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={habit ? "Edit habit" : "New habit"}>
      {open ? <HabitForm habit={habit} onDone={() => onOpenChange(false)} /> : null}
    </Dialog>
  );
}

function HabitForm({ habit, onDone }: { habit?: Habit; onDone: () => void }) {
  const [name, setName] = useState(habit?.name ?? "");
  const [description, setDescription] = useState(habit?.description ?? "");
  const [schedule, setSchedule] = useState<HabitSchedule>(habit?.schedule ?? "daily");
  const [perWeek, setPerWeek] = useState(habit?.times_per_week ?? 3);
  const [weekdays, setWeekdays] = useState<number[]>(habit?.weekdays ?? [0, 1, 2, 3, 4]);
  const [target, setTarget] = useState(habit?.target_count ?? 1);
  const [goalId, setGoalId] = useState(habit?.goal_id ?? "");
  const goals = useGoals({ status: ["active", "draft", "paused"] });
  const { create, update } = useHabitMutations();
  const m = habit ? update : create;
  const noDays = schedule === "weekdays" && weekdays.length === 0;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (noDays) return;
    const body = {
      name: name.trim(),
      description: description.trim() || null,
      schedule,
      times_per_week: schedule === "weekly" ? perWeek : null,
      weekdays: schedule === "weekdays" ? weekdays : null,
      target_count: target,
      goal_id: goalId || null,
    };
    try {
      if (habit) await update.mutateAsync({ id: habit.id, ...body });
      else {
        await create.mutateAsync(body);
        toast.success(`Added ${body.name}`);
      }
      onDone();
    } catch {
      // shown below
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {m.error ? <ErrorNote message={errorMessage(m.error)} /> : null}
      <Field id="h-name" label="Habit">
        <Input
          id="h-name"
          autoFocus
          required
          maxLength={120}
          placeholder="Read 20 pages"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      </Field>
      <fieldset>
        <legend className="mb-1.5 text-xs font-medium text-muted">How often</legend>
        <div className="flex flex-wrap gap-2">
          {SCHEDULES.map((s) => (
            <Chip key={s.value} name="h-schedule" checked={schedule === s.value} onChange={() => setSchedule(s.value)}>
              {s.label}
            </Chip>
          ))}
        </div>
      </fieldset>
      {schedule === "weekly" ? (
        <Field id="h-per-week" label="Days a week" hint="Any days of each Monday–Sunday week.">
          <Select id="h-per-week" value={perWeek} onChange={(e) => setPerWeek(Number(e.target.value))}>
            {[1, 2, 3, 4, 5, 6, 7].map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
      {schedule === "weekdays" ? (
        <fieldset>
          <legend className="mb-1.5 text-xs font-medium text-muted">Days</legend>
          <div className="flex flex-wrap gap-1.5">
            {WEEKDAY_SHORT.map((label, d) => (
              <Chip
                key={label}
                type="checkbox"
                name="h-weekdays"
                checked={weekdays.includes(d)}
                onChange={() =>
                  setWeekdays(
                    weekdays.includes(d) ? weekdays.filter((x) => x !== d) : [...weekdays, d].sort((a, b) => a - b),
                  )
                }
              >
                {label}
              </Chip>
            ))}
          </div>
          {noDays ? (
            <p role="alert" className="mt-1.5 text-xs text-danger">
              Pick at least one day.
            </p>
          ) : null}
        </fieldset>
      ) : null}
      <Field id="h-target" label="Times a day" hint="A day counts once you reach this. Most habits are 1.">
        <Input
          id="h-target"
          type="number"
          min={1}
          max={100}
          required
          value={target}
          onChange={(e) => setTarget(Math.max(1, Number(e.target.value) || 1))}
        />
      </Field>
      <Field id="h-goal" label="Counts toward goal" hint="Its last 30 days feed the goal's health.">
        <Select id="h-goal" value={goalId} onChange={(e) => setGoalId(e.target.value)}>
          <option value="">No goal</option>
          {goals.data?.map((g) => (
            <option key={g.id} value={g.id}>
              {g.title}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="h-desc" label="Notes">
        <Textarea id="h-desc" maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} />
      </Field>
      <div className="flex justify-end">
        <Button type="submit" loading={m.isPending} disabled={noDays}>
          {habit ? "Save" : "Create habit"}
        </Button>
      </div>
    </form>
  );
}

function Chip({
  children,
  checked,
  onChange,
  name,
  type = "radio",
}: {
  children: string;
  checked: boolean;
  onChange: () => void;
  name: string;
  type?: "radio" | "checkbox";
}) {
  return (
    <label
      className={cn(
        "flex cursor-pointer items-center rounded-full border px-2.5 py-1 text-xs has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring/40",
        checked ? "border-accent bg-accent-soft text-accent" : "border-border hover:bg-surface-2",
      )}
    >
      <input type={type} name={name} checked={checked} onChange={onChange} className="sr-only" />
      {children}
    </label>
  );
}
