"use client";

import { ChartLine } from "lucide-react";
import { useState } from "react";

import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ChartFigure, HBars, heatStyle, LineChart, Metric, Segmented, StackedBars } from "@/components/ui/chart";
import { EmptyState, ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { errorMessage } from "@/lib/api/client";
import { minutesLabel } from "@/lib/utils";

import { useAnalytics, type Analytics } from "./api";
import { hourRange, relationDetail, relationSentence, rupees, WEEKDAY_SHORT } from "./text";

const RANGES = [
  { value: 4, label: "4 weeks" },
  { value: 12, label: "12 weeks" },
  { value: 26, label: "6 months" },
  { value: 52, label: "1 year" },
];

const shortDate = (d: string) =>
  new Date(`${d}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

/** /analytics: how the parts of your life move together, from computed facts only. */
export function AnalyticsView() {
  const [weeks, setWeeks] = useState(12);
  const data = useAnalytics(weeks);
  return (
    <div className="space-y-6">
      <PageHeader
        title="Analytics"
        description="Patterns across deep work, tasks, sleep, mood, exercise and money: computed, never guessed."
        actions={<Segmented label="Range" value={weeks} options={RANGES} onChange={setWeeks} />}
      />
      {data.error ? <ErrorNote message={errorMessage(data.error)} /> : null}
      {!data.data ? <Skeleton className="h-96" /> : <Body a={data.data} />}
    </div>
  );
}

function Body({ a }: { a: Analytics }) {
  if (!a.days_with_data)
    return (
      <EmptyState
        icon={<ChartLine className="size-6" />}
        title="Not enough data yet"
        description="Log focus sessions, journal entries, sleep or workouts for a few weeks and patterns appear here."
      />
    );
  const totalDeep = a.weeks.reduce((s, w) => s + w.deep_work_minutes, 0);
  const totalDone = a.weeks.reduce((s, w) => s + w.tasks_done, 0);
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-3">
        <Metric
          label="Deep work"
          value={minutesLabel(totalDeep)}
          hint={`${minutesLabel(Math.round(totalDeep / a.weeks.length))} a week`}
        />
        <Metric
          label="Tasks finished"
          value={String(totalDone)}
          hint={`${(totalDone / a.weeks.length).toFixed(1)} a week`}
        />
        <Metric
          label="Planned sessions kept"
          value={a.kept_rate === null ? "–" : `${Math.round(a.kept_rate * 100)}%`}
          hint="of blocks that have started"
        />
      </div>
      <Relationships a={a} />
      <Weekly a={a} />
      <div className="grid gap-6 lg:grid-cols-2">
        <Areas a={a} />
        <Reliability a={a} />
      </div>
      <Goals a={a} />
    </>
  );
}

function Relationships({ a }: { a: Analytics }) {
  return (
    <Card>
      <CardHeader
        title="What moves together"
        description={`Associations between your daily numbers (Spearman), shown with at least ${a.min_days} paired days. They describe your data, not causes.`}
      />
      <CardBody>
        {a.relationships.length ? (
          <ul className="space-y-3">
            {a.relationships.map((r) => (
              <li key={`${r.x}-${r.y}-${r.lag_days}`}>
                <p className="text-sm">{relationSentence(r)}</p>
                <p className="text-xs text-muted">{relationDetail(r)}</p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted">
            No clear patterns yet. They need about {a.min_days} days where both things were logged; you have data on{" "}
            {a.days_with_data} day{a.days_with_data === 1 ? "" : "s"} so far.
          </p>
        )}
      </CardBody>
    </Card>
  );
}

type Key = "deep_work_minutes" | "tasks_done" | "workouts" | "spend_paise";

function Weekly({ a }: { a: Analytics }) {
  const bars = (title: string, key: Key, fmt: (v: number) => string) => (
    <ChartFigure
      label={title}
      table={{ columns: ["Week of", title], rows: a.weeks.map((w) => [w.week_start, fmt(w[key])]) }}
    >
      <h3 className="mb-2 text-xs font-medium text-muted">{title}</h3>
      <StackedBars
        height={90}
        labelEvery={Math.ceil(a.weeks.length / 6)}
        columns={a.weeks.map((w) => ({
          key: w.week_start,
          label: shortDate(w.week_start),
          title: `${shortDate(w.week_start)}: ${fmt(w[key])}`,
          segments: [{ key: "v", value: w[key], className: "bg-accent" }],
        }))}
      />
    </ChartFigure>
  );
  const line = (title: string, key: "sleep_minutes_avg" | "mood_avg" | "energy_avg", fmt: (v: number) => string) => {
    const points = a.weeks
      .map((w, i) => ({ x: i, y: w[key] }))
      .filter((p): p is { x: number; y: number } => p.y !== null && p.y !== undefined);
    return (
      <ChartFigure
        label={title}
        table={{
          columns: ["Week of", title],
          rows: a.weeks.map((w) => [w.week_start, w[key] == null ? "–" : fmt(w[key]!)]),
        }}
      >
        <h3 className="mb-2 text-xs font-medium text-muted">{title}</h3>
        {points.length ? (
          <LineChart
            height={90}
            series={[{ key, className: "stroke-accent", points }]}
            yLabel={fmt}
            xLabels={[shortDate(a.weeks[0]!.week_start), shortDate(a.weeks.at(-1)!.week_start)]}
          />
        ) : (
          <p className="py-8 text-center text-xs text-muted">Nothing logged.</p>
        )}
      </ChartFigure>
    );
  };
  return (
    <Card>
      <CardHeader title="Week by week" description="Each measure on its own scale." />
      <CardBody className="grid gap-6 sm:grid-cols-2 xl:grid-cols-3">
        {bars("Deep work", "deep_work_minutes", (v) => minutesLabel(v))}
        {bars("Tasks finished", "tasks_done", (v) => String(v))}
        {line("Sleep (average a night)", "sleep_minutes_avg", (v) => minutesLabel(Math.round(v)))}
        {line("Mood (1–5)", "mood_avg", (v) => v.toFixed(1))}
        {line("Energy (1–5)", "energy_avg", (v) => v.toFixed(1))}
        {bars("Workouts and runs", "workouts", (v) => String(v))}
        {bars("Spending", "spend_paise", rupees)}
      </CardBody>
    </Card>
  );
}

function Areas({ a }: { a: Analytics }) {
  return (
    <Card>
      <CardHeader
        title="Time by life area"
        description="Deep work in this range, and active goals' average progress."
      />
      <CardBody>
        {a.areas.length ? (
          <HBars
            rows={a.areas.map((r) => ({
              key: r.area_id ?? "none",
              label: r.name,
              value: r.minutes,
              display: `${minutesLabel(r.minutes)}${r.progress_avg !== null && r.progress_avg !== undefined ? ` · goals ${Math.round(r.progress_avg * 100)}%` : ""}`,
            }))}
          />
        ) : (
          <p className="text-sm text-muted">No focused time yet.</p>
        )}
      </CardBody>
    </Card>
  );
}

function Reliability({ a }: { a: Analytics }) {
  const hours = hourRange(a.reliability);
  const at = (d: number, h: number) => a.reliability.find((c) => c.weekday === d && c.hour === h);
  return (
    <Card>
      <CardHeader title="When plans hold" description="Share of planned work blocks kept, by weekday and start hour." />
      <CardBody>
        {hours.length ? (
          <ChartFigure
            label="Planned blocks kept by weekday and hour"
            table={{
              columns: ["Slot", "Planned", "Kept"],
              rows: a.reliability.map((c) => [`${WEEKDAY_SHORT[c.weekday]} ${c.hour}:00`, c.planned, c.kept]),
            }}
          >
            <div className="overflow-x-auto">
              <div
                className="grid gap-0.5 text-[10px] text-muted"
                style={{ gridTemplateColumns: `2.5rem repeat(${hours.length}, minmax(1.25rem, 1fr))` }}
              >
                <span />
                {hours.map((h) => (
                  <span key={h} className="text-center tabular-nums">
                    {h}
                  </span>
                ))}
                {WEEKDAY_SHORT.map((label, d) => (
                  <div key={label} className="contents">
                    <span className="self-center">{label}</span>
                    {hours.map((h) => {
                      const c = at(d, h);
                      return (
                        <span
                          key={h}
                          className="h-5 rounded-sm"
                          style={c ? heatStyle(c.kept / c.planned) : { backgroundColor: "transparent" }}
                          title={c ? `${label} ${h}:00 · ${c.kept} of ${c.planned} kept` : undefined}
                        />
                      );
                    })}
                  </div>
                ))}
              </div>
            </div>
            <p className="mt-2 text-[11px] text-muted">Darker is more reliable. Empty slots had nothing planned.</p>
          </ChartFigure>
        ) : (
          <p className="text-sm text-muted">No planned blocks have started in this range.</p>
        )}
      </CardBody>
    </Card>
  );
}

function Goals({ a }: { a: Analytics }) {
  if (!a.goals.length) return null;
  return (
    <Card>
      <CardHeader title="Goal pace" description="Active goals, latest forecast first." />
      <CardBody className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-muted">
              <th className="py-1 font-normal">Goal</th>
              <th className="py-1 text-right font-normal">Progress</th>
              <th className="py-1 text-right font-normal">Expected</th>
              <th className="py-1 text-right font-normal">Tasks / week</th>
              <th className="py-1 text-right font-normal">Forecast</th>
            </tr>
          </thead>
          <tbody>
            {a.goals.map((g) => (
              <tr key={g.id} className="border-t border-border">
                <td className="py-1.5">{g.title}</td>
                <td className="text-right tabular-nums">{Math.round(g.progress * 100)}%</td>
                <td className="text-right text-muted tabular-nums">
                  {g.expected_progress == null ? "–" : `${Math.round(g.expected_progress * 100)}%`}
                </td>
                <td className="text-right tabular-nums">{g.tasks_per_week}</td>
                <td className="text-right tabular-nums">
                  {g.days_late == null ? (
                    <span className="text-muted">–</span>
                  ) : g.days_late > 0 ? (
                    <span className="text-warning">{g.days_late} days late</span>
                  ) : (
                    <span>on time</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </CardBody>
    </Card>
  );
}
