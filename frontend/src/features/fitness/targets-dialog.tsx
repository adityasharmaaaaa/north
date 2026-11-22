"use client";

import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ErrorNote, Skeleton } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import { useGoals } from "@/features/goals/api";
import { api, errorMessage, unwrap } from "@/lib/api/client";

import { useFitnessMutations, type Targets } from "./api";

export function TargetsDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const targets = useQuery({
    queryKey: ["fitness", "targets"],
    queryFn: () => unwrap(api.GET("/api/v1/fitness/targets")),
    enabled: open,
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Fitness targets"
      description="Leave a field empty for no target."
    >
      {targets.data ? (
        <TargetsForm targets={targets.data} onDone={() => onOpenChange(false)} />
      ) : (
        <Skeleton className="h-64" />
      )}
    </Dialog>
  );
}

const num = (v: string) => (v.trim() ? Number(v) : null);
const str = (v: number | null | undefined) => (v != null ? String(v) : "");

function TargetsForm({ targets: t, onDone }: { targets: Targets; onDone: () => void }) {
  const [workouts, setWorkouts] = useState(str(t.weekly_workout_target));
  const [km, setKm] = useState(str(t.weekly_run_km_target));
  const [kcal, setKcal] = useState(str(t.daily_kcal_target));
  const [protein, setProtein] = useState(str(t.daily_protein_g_target));
  const [water, setWater] = useState(str(t.daily_water_ml_target));
  const [goalId, setGoalId] = useState(t.workout_goal_id ?? "");
  const goals = useGoals({ status: ["active", "draft", "paused"] });
  const { updateTargets } = useFitnessMutations();

  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await updateTargets.mutateAsync({
        weekly_workout_target: num(workouts),
        weekly_run_km_target: num(km),
        daily_kcal_target: num(kcal),
        daily_protein_g_target: num(protein),
        daily_water_ml_target: num(water),
        workout_goal_id: goalId || null,
      });
      onDone();
    } catch {
      // shown below
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {updateTargets.error ? <ErrorNote message={errorMessage(updateTargets.error)} /> : null}
      <div className="grid grid-cols-2 gap-3">
        <Field id="t-workouts" label="Workouts per week">
          <Input
            id="t-workouts"
            type="number"
            min={1}
            max={21}
            value={workouts}
            onChange={(e) => setWorkouts(e.target.value)}
          />
        </Field>
        <Field id="t-km" label="Running km per week">
          <Input id="t-km" type="number" min={0} step="0.5" value={km} onChange={(e) => setKm(e.target.value)} />
        </Field>
        <Field id="t-kcal" label="Calories per day">
          <Input id="t-kcal" type="number" min={1} value={kcal} onChange={(e) => setKcal(e.target.value)} />
        </Field>
        <Field id="t-protein" label="Protein g per day">
          <Input id="t-protein" type="number" min={1} value={protein} onChange={(e) => setProtein(e.target.value)} />
        </Field>
        <Field id="t-water" label="Water ml per day">
          <Input
            id="t-water"
            type="number"
            min={1}
            step={250}
            value={water}
            onChange={(e) => setWater(e.target.value)}
          />
        </Field>
      </div>
      <Field
        id="t-goal"
        label="Workouts count toward goal"
        hint="Hitting the weekly workout target keeps this goal's health on track."
      >
        <Select id="t-goal" value={goalId} onChange={(e) => setGoalId(e.target.value)}>
          <option value="">No goal</option>
          {goals.data?.map((g) => (
            <option key={g.id} value={g.id}>
              {g.title}
            </option>
          ))}
        </Select>
      </Field>
      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onDone}>
          Cancel
        </Button>
        <Button type="submit" loading={updateTargets.isPending}>
          Save targets
        </Button>
      </div>
    </form>
  );
}
