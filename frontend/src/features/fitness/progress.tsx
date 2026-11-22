"use client";

import { Trophy } from "lucide-react";
import { useState } from "react";

import { Card, CardBody, CardHeader } from "@/components/ui/card";
import {
  ChartFigure,
  LegendItem,
  LineChart,
  Metric,
  PairedBars,
  RANGES,
  Segmented,
  StackedBars,
} from "@/components/ui/chart";
import { EmptyState, ErrorNote, Skeleton } from "@/components/ui/feedback";
import { errorMessage } from "@/lib/api/client";

import { useFitnessInsights, type FitnessInsights } from "./api";
import { fmtDuration, fmtKg, fmtPace, RECORD_LABELS, trim } from "./format";

const dayX = (d: string) => Date.parse(`${d}T00:00:00Z`);
const short = (d: string) => `${Number(d.slice(8))}/${Number(d.slice(5, 7))}`;

export function ProgressTab() {
  const [weeks, setWeeks] = useState(12);
  const ins = useFitnessInsights(weeks);
  if (ins.error) return <ErrorNote message={errorMessage(ins.error)} />;
  const d = ins.data;
  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <Segmented label="Range" value={weeks} onChange={setWeeks} options={RANGES} />
      </div>
      {d ? <Charts d={d} /> : <Skeleton className="h-96" />}
    </div>
  );
}

function Charts({ d }: { d: FitnessInsights }) {
  const total = d.weeks.reduce((a, w) => a + w.workouts, 0);
  const km = d.weeks.reduce((a, w) => a + w.run_km, 0);
  const target = d.targets.weekly_workout_target;
  const hit = target ? d.weeks.filter((w) => w.workouts >= target).length : null;
  const labelEvery = d.weeks.length > 12 ? 4 : 2;
  const weekLabel = (w: { week_start: string }) => short(w.week_start);

  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Metric label="Workouts" value={String(total)} hint={`${trim(total / d.weeks.length)} a week`} />
        <Metric
          label="Weeks on target"
          value={hit != null ? `${hit} of ${d.weeks.length}` : "—"}
          hint={target ? `${target} workouts a week` : "Set a weekly target"}
        />
        <Metric label="Running" value={`${trim(km)} km`} hint={`${trim(km / d.weeks.length)} km a week`} />
        <Metric
          label="Body weight"
          value={d.weight.length ? fmtKg(d.weight[d.weight.length - 1]!.avg_7) : "—"}
          hint={d.weight.length ? "7-day average" : "Log your weight to see the trend"}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Workouts per week" description={target ? `Target ${target}` : undefined} />
          <CardBody>
            <ChartFigure
              label="Workouts per week"
              table={{ columns: ["Week of", "Workouts"], rows: d.weeks.map((w) => [w.week_start, w.workouts]) }}
            >
              <StackedBars
                labelEvery={labelEvery}
                max={target ?? undefined}
                columns={d.weeks.map((w) => ({
                  key: w.week_start,
                  label: weekLabel(w),
                  title: `${w.workouts} workouts`,
                  segments: [
                    {
                      key: "n",
                      value: w.workouts,
                      className: target && w.workouts >= target ? "bg-success" : "bg-accent",
                    },
                  ],
                }))}
              />
            </ChartFigure>
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Weekly volume" description="Reps × kg across every set" />
          <CardBody>
            <ChartFigure
              label="Weekly training volume in kg"
              table={{ columns: ["Week of", "Volume kg"], rows: d.weeks.map((w) => [w.week_start, w.volume_kg]) }}
            >
              <StackedBars
                labelEvery={labelEvery}
                columns={d.weeks.map((w) => ({
                  key: w.week_start,
                  label: weekLabel(w),
                  title: `${trim(w.volume_kg, 0)} kg`,
                  segments: [{ key: "v", value: w.volume_kg, className: "bg-subject-clay" }],
                }))}
              />
            </ChartFigure>
          </CardBody>
        </Card>
        <Card>
          <CardHeader
            title="Weekly distance"
            description={d.targets.weekly_run_km_target ? `Target ${d.targets.weekly_run_km_target} km` : undefined}
          />
          <CardBody>
            <ChartFigure
              label="Kilometres run per week"
              table={{ columns: ["Week of", "km"], rows: d.weeks.map((w) => [w.week_start, w.run_km]) }}
            >
              <StackedBars
                labelEvery={labelEvery}
                max={d.targets.weekly_run_km_target ?? undefined}
                columns={d.weeks.map((w) => ({
                  key: w.week_start,
                  label: weekLabel(w),
                  title: `${trim(w.run_km)} km`,
                  segments: [{ key: "km", value: w.run_km, className: "bg-subject-teal" }],
                }))}
              />
            </ChartFigure>
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Pace" description="Per run; higher on the chart is faster" />
          <CardBody>
            {d.pace.length ? (
              <ChartFigure
                label="Pace per run"
                table={{
                  columns: ["Day", "km", "Pace"],
                  rows: d.pace.map((p) => [p.day, trim(p.distance_km, 2), fmtPace(p.pace_s_per_km)]),
                }}
              >
                <LineChart
                  invert
                  yLabel={(y) => fmtDuration(y)}
                  xLabels={[short(d.pace[0]!.day), short(d.pace[d.pace.length - 1]!.day)]}
                  series={[
                    {
                      key: "pace",
                      className: "stroke-subject-teal",
                      points: d.pace.map((p) => ({ x: dayX(p.day), y: p.pace_s_per_km })),
                    },
                  ]}
                />
              </ChartFigure>
            ) : (
              <p className="text-sm text-muted">Log a run to see your pace trend.</p>
            )}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Body weight" />
          <CardBody>
            {d.weight.length ? (
              <ChartFigure
                label="Body weight and 7-day average"
                table={{
                  columns: ["Day", "Weight kg", "7-day average"],
                  rows: d.weight.map((p) => [p.day, p.weight_kg, p.avg_7]),
                }}
              >
                <LineChart
                  yLabel={(y) => `${trim(y)} kg`}
                  xLabels={[short(d.weight[0]!.day), short(d.weight[d.weight.length - 1]!.day)]}
                  series={[
                    {
                      key: "w",
                      className: "stroke-muted",
                      dashed: true,
                      points: d.weight.map((p) => ({ x: dayX(p.day), y: p.weight_kg })),
                    },
                    {
                      key: "avg",
                      className: "stroke-accent",
                      points: d.weight.map((p) => ({ x: dayX(p.day), y: p.avg_7 })),
                    },
                  ]}
                />
                <div className="mt-3 flex gap-4">
                  <LegendItem className="bg-muted">Daily</LegendItem>
                  <LegendItem className="bg-accent">7-day average</LegendItem>
                </div>
              </ChartFigure>
            ) : (
              <p className="text-sm text-muted">Log your weight in the body log to see the trend.</p>
            )}
          </CardBody>
        </Card>
        <Card>
          <CardHeader
            title="Calories and protein"
            description={
              [
                d.targets.daily_kcal_target ? `${d.targets.daily_kcal_target} kcal` : null,
                d.targets.daily_protein_g_target ? `${d.targets.daily_protein_g_target} g protein` : null,
              ]
                .filter(Boolean)
                .join(" · ") || "Against your targets, as a share"
            }
          />
          <CardBody>
            {d.nutrition.length ? (
              <NutritionChart d={d} />
            ) : (
              <p className="text-sm text-muted">Log meals to compare them with your targets.</p>
            )}
          </CardBody>
        </Card>
      </div>

      <Records d={d} />
    </>
  );
}

/** Each day's kcal and protein as a share of target (100% is on target); raw numbers
 * without targets. */
function NutritionChart({ d }: { d: FitnessInsights }) {
  const kt = d.targets.daily_kcal_target;
  const pt = d.targets.daily_protein_g_target;
  const withTargets = Boolean(kt && pt);
  const pts = d.nutrition.slice(-28);
  return (
    <ChartFigure
      label="Calories and protein per day"
      table={{ columns: ["Day", "kcal", "Protein g"], rows: pts.map((p) => [p.day, p.kcal, p.protein_g]) }}
    >
      <PairedBars
        labelEvery={7}
        max={withTargets ? Math.max(1.2, ...pts.map((p) => Math.max(p.kcal / kt!, p.protein_g / pt!))) : undefined}
        columns={pts.map((p) => ({
          key: p.day,
          label: short(p.day),
          values: withTargets
            ? [
                { value: p.kcal / kt!, className: "bg-subject-amber" },
                { value: p.protein_g / pt!, className: "bg-subject-sage" },
              ]
            : [
                { value: p.kcal / 10, className: "bg-subject-amber" },
                { value: p.protein_g, className: "bg-subject-sage" },
              ],
        }))}
      />
      <div className="mt-3 flex gap-4">
        <LegendItem className="bg-subject-amber">{withTargets ? "kcal vs target" : "kcal ÷ 10"}</LegendItem>
        <LegendItem className="bg-subject-sage">{withTargets ? "Protein vs target" : "Protein g"}</LegendItem>
      </div>
    </ChartFigure>
  );
}

function Records({ d }: { d: FitnessInsights }) {
  if (!d.exercise_records.length && !d.run_records.length)
    return (
      <EmptyState
        icon={<Trophy className="size-6" />}
        title="No records yet"
        description="Records appear once an exercise or a run has some history to beat."
      />
    );
  return (
    <Card>
      <CardHeader title="Personal records" description="All time" />
      <CardBody className="space-y-4">
        {d.run_records.length ? (
          <ul className="flex flex-wrap gap-3">
            {d.run_records.map((r) => (
              <li key={r.distance} className="rounded-md border border-border px-3 py-2 text-sm">
                <p className="text-xs text-muted">{RECORD_LABELS[r.distance]}</p>
                <p className="font-medium tabular-nums">
                  {fmtDuration(r.time_s)} <span className="text-xs text-muted">({fmtPace(r.pace_s_per_km)})</span>
                </p>
              </li>
            ))}
          </ul>
        ) : null}
        {d.exercise_records.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-muted">
                  <th scope="col" className="py-1.5 font-medium">
                    Exercise
                  </th>
                  <th scope="col" className="py-1.5 text-right font-medium">
                    Heaviest
                  </th>
                  <th scope="col" className="py-1.5 text-right font-medium">
                    Best 1RM (est.)
                  </th>
                  <th scope="col" className="py-1.5 text-right font-medium">
                    Most reps
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {d.exercise_records.map((r) => (
                  <tr key={r.exercise.id}>
                    <th scope="row" className="py-1.5 text-left font-normal">
                      {r.exercise.name}
                    </th>
                    <td className="py-1.5 text-right tabular-nums">{fmtKg(r.records.max_weight_kg)}</td>
                    <td className="py-1.5 text-right tabular-nums">{fmtKg(r.records.best_e1rm_kg)}</td>
                    <td className="py-1.5 text-right tabular-nums">{r.records.max_reps ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}
