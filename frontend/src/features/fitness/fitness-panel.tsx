"use client";

import { Droplets, Dumbbell, Footprints, Plus, Utensils } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { ProgressBar } from "@/components/ui/progress";

import { useFitnessMutations, type FitnessToday } from "./api";
import { share, trim } from "./format";

/** The dashboard's "Fitness today": the week's workouts and km, today's food and water. */
export function FitnessSummary({ today: t }: { today: FitnessToday }) {
  const { setWater } = useFitnessMutations();
  const rows = [
    {
      key: "workouts",
      icon: <Dumbbell className="size-4" aria-hidden />,
      label: "Workouts this week",
      value: t.week_workouts,
      target: t.targets.weekly_workout_target,
      unit: "",
    },
    {
      key: "km",
      icon: <Footprints className="size-4" aria-hidden />,
      label: "Km this week",
      value: t.week_run_km,
      target: t.targets.weekly_run_km_target,
      unit: " km",
    },
    {
      key: "kcal",
      icon: <Utensils className="size-4" aria-hidden />,
      label: "Calories",
      value: t.totals.kcal,
      target: t.targets.daily_kcal_target,
      unit: "",
    },
    {
      key: "protein",
      icon: <Utensils className="size-4" aria-hidden />,
      label: "Protein",
      value: t.totals.protein_g,
      target: t.targets.daily_protein_g_target,
      unit: " g",
    },
    {
      key: "water",
      icon: <Droplets className="size-4" aria-hidden />,
      label: "Water",
      value: t.water_ml / 1000,
      target: t.targets.daily_water_ml_target ? t.targets.daily_water_ml_target / 1000 : null,
      unit: " L",
    },
  ];
  return (
    <div className="space-y-3">
      <ul className="space-y-2.5">
        {rows.map((r) => {
          const s = share(r.value, r.target);
          return (
            <li key={r.key} className="space-y-1">
              <p className="flex items-center gap-2 text-sm">
                <span className="text-muted">{r.icon}</span>
                <span className="flex-1">{r.label}</span>
                <span className="text-xs text-muted tabular-nums">
                  {trim(r.value)}
                  {r.target ? ` / ${trim(r.target)}` : ""}
                  {r.unit}
                </span>
              </p>
              {s != null ? (
                <ProgressBar value={s} label={`${r.label} against target`} tone={s >= 1 ? "success" : "accent"} />
              ) : null}
            </li>
          );
        })}
      </ul>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" onClick={() => setWater.mutate({ day: t.date, ml: t.water_ml + 250 })}>
          <Plus className="size-3" aria-hidden /> 250 ml water
        </Button>
        {t.open_workout ? (
          <Link
            href={`/fitness/workouts/${t.open_workout.id}`}
            className="inline-flex h-8 items-center rounded-md bg-accent px-2.5 text-xs text-accent-fg shadow-sm hover:opacity-90"
          >
            Resume {t.open_workout.name}
          </Link>
        ) : null}
      </div>
    </div>
  );
}
