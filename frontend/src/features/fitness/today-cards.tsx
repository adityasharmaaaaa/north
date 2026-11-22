"use client";

import { Droplets, Footprints, Minus, Plus, Trash2, Trophy } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote } from "@/components/ui/feedback";
import { Field, Input, Textarea } from "@/components/ui/input";
import { ProgressBar } from "@/components/ui/progress";
import { useTimezone } from "@/features/me/api";
import { errorMessage } from "@/lib/api/client";
import { fmtTime } from "@/lib/time";

import { useFitnessMutations, useSavedMeals, type FitnessToday } from "./api";
import { fmtDuration, fmtKm, fmtPace, parseDuration, RECORD_LABELS, share, trim } from "./format";

function TargetLine({
  label,
  value,
  target,
  unit,
}: {
  label: string;
  value: number;
  target?: number | null;
  unit: string;
}) {
  const s = share(value, target);
  return (
    <div className="space-y-1">
      <p className="flex items-baseline justify-between gap-2 text-sm">
        <span className="text-muted">{label}</span>
        <span className="font-medium tabular-nums">
          {trim(value)}
          {target ? ` / ${trim(target)}` : ""} {unit}
        </span>
      </p>
      {s != null ? (
        <ProgressBar value={s} label={`${label} against target`} tone={s >= 1 ? "success" : "accent"} />
      ) : null}
    </div>
  );
}

export function WeekCard({ today: t }: { today: FitnessToday }) {
  return (
    <Card>
      <CardHeader title="This week" description="Monday to Sunday" />
      <CardBody className="space-y-4">
        <TargetLine label="Workouts" value={t.week_workouts} target={t.targets.weekly_workout_target} unit="" />
        <TargetLine label="Running" value={t.week_run_km} target={t.targets.weekly_run_km_target} unit="km" />
        {t.workouts.length ? (
          <ul className="space-y-1 border-t border-border pt-3 text-sm">
            {t.workouts.map((w) => (
              <li key={w.id}>
                <Link
                  href={`/fitness/workouts/${w.id}`}
                  className="flex items-center justify-between gap-2 hover:underline"
                >
                  <span className="truncate">{w.name}</span>
                  <span className="shrink-0 text-xs text-muted tabular-nums">
                    {w.set_count} sets{w.record_count ? ` · ${w.record_count} PR` : ""}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <p className="border-t border-border pt-3 text-xs text-muted">No workout today yet.</p>
        )}
        {t.targets.workout_goal ? (
          <p className="text-xs text-muted">Counts toward “{t.targets.workout_goal.title}”.</p>
        ) : null}
      </CardBody>
    </Card>
  );
}

export function NutritionCard({ today: t }: { today: FitnessToday }) {
  const tz = useTimezone();
  const saved = useSavedMeals();
  const { logMeal, deleteMeal, logSavedMeal } = useFitnessMutations();
  const [name, setName] = useState("");
  const [kcal, setKcal] = useState("");
  const [protein, setProtein] = useState("");
  const [carbs, setCarbs] = useState("");
  const [fat, setFat] = useState("");
  const [save, setSave] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    try {
      await logMeal.mutateAsync({
        name: name.trim(),
        kcal: Number(kcal) || 0,
        protein_g: Number(protein) || 0,
        carbs_g: Number(carbs) || 0,
        fat_g: Number(fat) || 0,
        save,
      });
      setName("");
      setKcal("");
      setProtein("");
      setCarbs("");
      setFat("");
      setSave(false);
    } catch {
      // shown below
    }
  }

  return (
    <Card>
      <CardHeader title="Food" description={`${trim(t.totals.carbs_g)} g carbs · ${trim(t.totals.fat_g)} g fat`} />
      <CardBody className="space-y-4">
        <TargetLine label="Calories" value={t.totals.kcal} target={t.targets.daily_kcal_target} unit="kcal" />
        <TargetLine label="Protein" value={t.totals.protein_g} target={t.targets.daily_protein_g_target} unit="g" />
        {saved.data?.length ? (
          <div className="flex flex-wrap gap-1.5" aria-label="Saved meals">
            {saved.data.map((m) => (
              <Button
                key={m.id}
                size="sm"
                variant="secondary"
                onClick={() => logSavedMeal.mutate(m.id, { onError: (err) => toast.error(errorMessage(err)) })}
                title={`${m.kcal} kcal · ${trim(m.protein_g)} g protein`}
              >
                <Plus className="size-3" aria-hidden /> {m.name}
              </Button>
            ))}
          </div>
        ) : null}
        {t.meals.length ? (
          <ul className="divide-y divide-border border-y border-border text-sm">
            {t.meals.map((m) => (
              <li key={m.id} className="flex items-center gap-2 py-1.5">
                <span className="w-12 shrink-0 text-xs text-muted tabular-nums">{fmtTime(m.eaten_at, tz)}</span>
                <span className="min-w-0 flex-1 truncate">{m.name}</span>
                <span className="shrink-0 text-xs text-muted tabular-nums">
                  {m.kcal} kcal · {trim(m.protein_g)} g
                </span>
                <Button
                  size="icon"
                  variant="ghost"
                  className="size-7"
                  aria-label={`Delete ${m.name}`}
                  onClick={() => deleteMeal.mutate(m.id)}
                >
                  <Trash2 className="size-3.5" aria-hidden />
                </Button>
              </li>
            ))}
          </ul>
        ) : null}
        <form onSubmit={submit} className="space-y-2">
          {logMeal.error ? <ErrorNote message={errorMessage(logMeal.error)} /> : null}
          <Field id="meal-name" label="Meal">
            <Input id="meal-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Paneer wrap" />
          </Field>
          <div className="grid grid-cols-4 gap-2">
            <MacroInput id="meal-kcal" label="kcal" value={kcal} onChange={setKcal} />
            <MacroInput id="meal-protein" label="Protein g" value={protein} onChange={setProtein} />
            <MacroInput id="meal-carbs" label="Carbs g" value={carbs} onChange={setCarbs} />
            <MacroInput id="meal-fat" label="Fat g" value={fat} onChange={setFat} />
          </div>
          <div className="flex items-center justify-between gap-2">
            <label className="flex items-center gap-2 text-xs text-muted">
              <input
                type="checkbox"
                checked={save}
                onChange={(e) => setSave(e.target.checked)}
                className="accent-accent"
              />
              Save for one-tap logging
            </label>
            <Button type="submit" size="sm" loading={logMeal.isPending} disabled={!name.trim()}>
              Log meal
            </Button>
          </div>
        </form>
      </CardBody>
    </Card>
  );
}

function MacroInput({
  id,
  label,
  value,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <Field id={id} label={label}>
      <Input id={id} inputMode="decimal" value={value} onChange={(e) => onChange(e.target.value)} placeholder="0" />
    </Field>
  );
}

export function WaterCard({ today: t }: { today: FitnessToday }) {
  const { setWater } = useFitnessMutations();
  const ml = t.water_ml;
  const set = (next: number) => setWater.mutate({ day: t.date, ml: Math.max(0, next) });
  const target = t.targets.daily_water_ml_target;
  return (
    <Card>
      <CardHeader title="Water" description={target ? `Target ${trim(target / 1000, 2)} L` : "No target set"} />
      <CardBody className="space-y-4">
        <p className="flex items-center gap-2">
          <Droplets className="size-5 text-subject-teal" aria-hidden />
          <span className="text-2xl font-semibold tabular-nums">{trim(ml / 1000, 2)} L</span>
        </p>
        {target ? <ProgressBar value={Math.min(1, ml / target)} label="Water against target" /> : null}
        <div className="flex flex-wrap gap-2">
          {[250, 500].map((n) => (
            <Button key={n} size="sm" variant="secondary" onClick={() => set(ml + n)} disabled={setWater.isPending}>
              <Plus className="size-3" aria-hidden /> {n} ml
            </Button>
          ))}
          <Button
            size="sm"
            variant="ghost"
            onClick={() => set(ml - 250)}
            disabled={!ml || setWater.isPending}
            aria-label="Remove 250 ml"
          >
            <Minus className="size-3" aria-hidden /> 250
          </Button>
        </div>
      </CardBody>
    </Card>
  );
}

export function RunsCard({ today: t }: { today: FitnessToday }) {
  const { logRun, deleteRun } = useFitnessMutations();
  const [day, setDay] = useState(t.date);
  const [km, setKm] = useState("");
  const [time, setTime] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const distance = Math.round(Number(km) * 1000);
    const seconds = parseDuration(time);
    if (!distance || distance <= 0) return setError("Enter the distance in km.");
    if (!seconds) return setError("Enter the time as mm:ss or h:mm:ss.");
    setError(null);
    try {
      const run = await logRun.mutateAsync({ day, distance_m: distance, duration_s: seconds });
      if (run.records.length) toast.success(`New record: ${run.records.map((r) => RECORD_LABELS[r]).join(", ")}`);
      setKm("");
      setTime("");
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <Card>
      <CardHeader title="Runs" description="Pace and records are worked out for you" />
      <CardBody className="space-y-4">
        {t.runs.length ? (
          <ul className="space-y-1.5 text-sm">
            {t.runs.map((r) => (
              <li key={r.id} className="flex items-center gap-2">
                <Footprints className="size-4 shrink-0 text-muted" aria-hidden />
                <span className="tabular-nums">
                  {fmtKm(r.distance_m)} in {fmtDuration(r.duration_s)}
                </span>
                <span className="text-xs text-muted tabular-nums">{fmtPace(r.pace_s_per_km)}</span>
                {r.records.map((x) => (
                  <Badge key={x} tone="success">
                    <Trophy className="size-3" aria-hidden /> {RECORD_LABELS[x]}
                  </Badge>
                ))}
                <Button
                  size="icon"
                  variant="ghost"
                  className="ml-auto size-7"
                  aria-label="Delete run"
                  onClick={() => deleteRun.mutate(r.id)}
                >
                  <Trash2 className="size-3.5" aria-hidden />
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-muted">No run today.</p>
        )}
        <form onSubmit={submit} className="space-y-2">
          {error ? <ErrorNote message={error} /> : null}
          <div className="grid grid-cols-3 gap-2">
            <Field id="run-day" label="Day">
              <Input id="run-day" type="date" value={day} max={t.date} onChange={(e) => setDay(e.target.value)} />
            </Field>
            <Field id="run-km" label="Distance km">
              <Input
                id="run-km"
                inputMode="decimal"
                value={km}
                onChange={(e) => setKm(e.target.value)}
                placeholder="5"
              />
            </Field>
            <Field id="run-time" label="Time">
              <Input id="run-time" value={time} onChange={(e) => setTime(e.target.value)} placeholder="27:30" />
            </Field>
          </div>
          <div className="flex justify-end">
            <Button type="submit" size="sm" loading={logRun.isPending}>
              Log run
            </Button>
          </div>
        </form>
      </CardBody>
    </Card>
  );
}

export function BodyCard({ today: t }: { today: FitnessToday }) {
  const b = t.body;
  const { putBody } = useFitnessMutations();
  const [weight, setWeight] = useState(b.weight_kg != null ? trim(b.weight_kg, 2) : "");
  const [sleepH, setSleepH] = useState(b.sleep_minutes != null ? String(Math.floor(b.sleep_minutes / 60)) : "");
  const [sleepM, setSleepM] = useState(b.sleep_minutes != null ? String(b.sleep_minutes % 60) : "");
  const [waist, setWaist] = useState(b.measurements?.waist != null ? trim(b.measurements.waist) : "");
  const [notes, setNotes] = useState(b.recovery_notes ?? "");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const sleep = sleepH || sleepM ? (Number(sleepH) || 0) * 60 + (Number(sleepM) || 0) : null;
    const measurements = { ...(b.measurements ?? {}) };
    if (waist) measurements.waist = Number(waist);
    else delete measurements.waist;
    try {
      await putBody.mutateAsync({
        day: t.date,
        weight_kg: weight ? Number(weight) : null,
        sleep_minutes: sleep,
        measurements: Object.keys(measurements).length ? measurements : null,
        recovery_notes: notes.trim() || null,
      });
      toast.success("Body log saved");
    } catch {
      // shown below
    }
  }

  return (
    <Card>
      <CardHeader title="Body log" description="Weight, sleep and how you're recovering" />
      <CardBody>
        <form onSubmit={submit} className="space-y-3">
          {putBody.error ? <ErrorNote message={errorMessage(putBody.error)} /> : null}
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Field id="body-weight" label="Weight kg">
              <Input id="body-weight" inputMode="decimal" value={weight} onChange={(e) => setWeight(e.target.value)} />
            </Field>
            <Field id="body-sleep-h" label="Sleep hours">
              <Input id="body-sleep-h" inputMode="numeric" value={sleepH} onChange={(e) => setSleepH(e.target.value)} />
            </Field>
            <Field id="body-sleep-m" label="Sleep minutes">
              <Input id="body-sleep-m" inputMode="numeric" value={sleepM} onChange={(e) => setSleepM(e.target.value)} />
            </Field>
            <Field id="body-waist" label="Waist cm">
              <Input id="body-waist" inputMode="decimal" value={waist} onChange={(e) => setWaist(e.target.value)} />
            </Field>
          </div>
          <Field id="body-notes" label="Recovery notes">
            <Textarea
              id="body-notes"
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Sore legs, slept well…"
            />
          </Field>
          <div className="flex justify-end">
            <Button type="submit" size="sm" loading={putBody.isPending}>
              Save
            </Button>
          </div>
        </form>
      </CardBody>
    </Card>
  );
}
