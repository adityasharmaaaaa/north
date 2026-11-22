"use client";

import { ArrowLeft, ChartColumn } from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";

import { Card, CardBody, CardHeader } from "@/components/ui/card";
import {
  ChartFigure,
  HBars,
  heatStyle,
  LegendItem,
  Metric,
  PairedBars,
  RANGES,
  Segmented,
} from "@/components/ui/chart";
import { EmptyState, ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { errorMessage } from "@/lib/api/client";
import { minutesLabel, percent } from "@/lib/utils";

import { useFocusAnalytics } from "./api";
import {
  cellIndex,
  heatLevel,
  hourLabel,
  hourSpan,
  keptRate,
  labelEvery,
  weekLabel,
  WEEKDAYS,
  type FocusAnalytics,
  type HeatMetric,
} from "./insights";

export function FocusInsights() {
  const [weeks, setWeeks] = useState(12);
  const { data, isLoading, error } = useFocusAnalytics(weeks);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Focus insights"
        description="When you focus best, how plans hold up, and where your attention goes."
        actions={
          <>
            <Link
              href="/focus"
              className="inline-flex h-9 items-center gap-2 rounded-md px-3 text-sm text-muted hover:bg-surface-2 hover:text-text"
            >
              <ArrowLeft className="size-4" aria-hidden /> Deep Work
            </Link>
            <Segmented label="Time range" value={weeks} options={RANGES} onChange={setWeeks} />
          </>
        }
      />
      {error ? <ErrorNote message={errorMessage(error)} /> : null}
      {isLoading ? (
        <div className="space-y-4">
          <Skeleton className="h-24" />
          <Skeleton className="h-64" />
        </div>
      ) : data && !data.sessions && !data.weekly.some((w) => w.planned_minutes) ? (
        <EmptyState
          icon={<ChartColumn className="size-5" />}
          title="Nothing to chart yet"
          description="Finish a few focus sessions (and rate them) and your patterns will show up here."
        />
      ) : data ? (
        <Insights data={data} />
      ) : null}
    </div>
  );
}

function Insights({ data }: { data: FocusAnalytics }) {
  const kept = keptRate(data.weekly);
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Metric
          label="Focused"
          value={minutesLabel(data.total_minutes)}
          hint={`${data.sessions} session${data.sessions === 1 ? "" : "s"} · ${minutesLabel(Math.round(data.total_minutes / data.weeks))} a week`}
        />
        <Metric
          label="Average focus"
          value={data.avg_rating != null ? `${data.avg_rating} / 10` : "—"}
          hint="From your reflections"
        />
        <Metric
          label="Best hour"
          value={data.best_hour != null ? `${hourLabel(data.best_hour)}–${hourLabel((data.best_hour + 1) % 24)}` : "—"}
          hint={data.best_hour != null ? "Highest rated focus" : "Rate an hour or more of sessions"}
        />
        <Metric
          label="Blocks kept"
          value={kept.rate != null ? percent(kept.rate) : "—"}
          hint={kept.resolved ? `${kept.kept} of ${kept.resolved} planned blocks` : "No planned blocks resolved"}
        />
      </div>
      <Heatmap data={data} />
      <div className="grid gap-6 lg:grid-cols-2">
        <PlannedVsActual data={data} />
        <Attention data={data} />
      </div>
    </>
  );
}

function Heatmap({ data }: { data: FocusAnalytics }) {
  const [metric, setMetric] = useState<HeatMetric>("minutes");
  const hours = hourSpan(data.heatmap);
  const cells = cellIndex(data.heatmap);
  const maxMinutes = Math.max(0, ...data.heatmap.map((c) => c.minutes));
  const describe = (d: number, h: number) => {
    const c = cells.get(`${d}:${h}`);
    if (!c) return `${WEEKDAYS[d]} ${hourLabel(h)}: no focus`;
    const rating = c.avg_rating != null ? `, focus ${c.avg_rating}/10` : "";
    return `${WEEKDAYS[d]} ${hourLabel(h)}: ${minutesLabel(c.minutes)}${rating}`;
  };

  return (
    <Card>
      <CardHeader
        title="When you focus best"
        description={
          metric === "minutes" ? "Focused minutes by weekday and hour" : "Average focus rating by weekday and hour"
        }
        action={
          <Segmented
            label="Heatmap shows"
            value={metric}
            onChange={setMetric}
            options={[
              { value: "minutes", label: "Minutes" },
              { value: "rating", label: "Focus rating" },
            ]}
          />
        }
      />
      <CardBody>
        <ChartFigure
          label="Focus by weekday and hour"
          table={{
            columns: ["Weekday and hour", "Minutes", "Average focus"],
            rows: data.heatmap.map((c) => [
              `${WEEKDAYS[c.weekday]} ${hourLabel(c.hour)}`,
              minutesLabel(c.minutes),
              c.avg_rating ?? "not rated",
            ]),
          }}
        >
          <div className="overflow-x-auto">
            <div
              className="grid min-w-[36rem] gap-0.5"
              style={{ gridTemplateColumns: `2.5rem repeat(${hours.length}, minmax(0, 1fr))` }}
            >
              <span />
              {hours.map((h) => (
                <span key={h} className="text-center text-[10px] text-muted">
                  {h % 3 === 0 ? hourLabel(h) : ""}
                </span>
              ))}
              {WEEKDAYS.map((name, d) => (
                <Row key={name} name={name}>
                  {hours.map((h) => (
                    <span
                      key={h}
                      title={describe(d, h)}
                      className="aspect-square rounded-[3px]"
                      style={heatStyle(heatLevel(cells.get(`${d}:${h}`), metric, maxMinutes))}
                    />
                  ))}
                </Row>
              ))}
            </div>
          </div>
        </ChartFigure>
        <div className="mt-3 flex items-center justify-end gap-1.5 text-[10px] text-muted">
          {metric === "minutes" ? "Less" : "Low"}
          {[0, 0.25, 0.5, 0.75, 1].map((l) => (
            <span key={l} className="size-2.5 rounded-[3px]" style={heatStyle(l)} aria-hidden />
          ))}
          {metric === "minutes" ? "More" : "High"}
        </div>
      </CardBody>
    </Card>
  );
}

function Row({ name, children }: { name: string; children: ReactNode }) {
  return (
    <>
      <span className="self-center text-[11px] text-muted">{name}</span>
      {children}
    </>
  );
}

function PlannedVsActual({ data }: { data: FocusAnalytics }) {
  const planned = data.weekly.reduce((s, w) => s + w.planned_minutes, 0);
  return (
    <Card>
      <CardHeader
        title="Planned vs actual"
        description={`${minutesLabel(planned)} planned in work blocks, ${minutesLabel(data.total_minutes)} focused`}
      />
      <CardBody>
        <ChartFigure
          label="Planned and focused minutes per week"
          table={{
            columns: ["Week of", "Planned", "Focused", "Blocks kept"],
            rows: data.weekly.map((w) => [
              weekLabel(w.week_start),
              minutesLabel(w.planned_minutes),
              minutesLabel(w.actual_minutes),
              `${w.blocks_kept} of ${w.blocks_resolved}`,
            ]),
          }}
        >
          <PairedBars
            labelEvery={labelEvery(data.weeks)}
            columns={data.weekly.map((w) => ({
              key: w.week_start,
              label: weekLabel(w.week_start),
              values: [
                { value: w.planned_minutes, className: "bg-border" },
                { value: w.actual_minutes, className: "bg-accent" },
              ],
            }))}
          />
        </ChartFigure>
        <div className="mt-3 flex gap-4">
          <LegendItem className="bg-border">Planned</LegendItem>
          <LegendItem className="bg-accent">Focused</LegendItem>
        </div>
      </CardBody>
    </Card>
  );
}

function Attention({ data }: { data: FocusAnalytics }) {
  const rows = data.by_goal.map((s) => ({
    key: s.goal?.id ?? "none",
    label: s.goal ? (
      <Link href={`/goals/${s.goal.id}`} className="hover:underline">
        {s.goal.title}
      </Link>
    ) : (
      <span className="text-muted">No goal</span>
    ),
    value: s.minutes,
    display: `${minutesLabel(s.minutes)} · ${percent(s.minutes / Math.max(data.total_minutes, 1))}`,
    barClassName: s.goal ? "bg-accent" : "bg-border",
  }));
  return (
    <Card>
      <CardHeader
        title="Where attention goes"
        description="Focused time by goal. Time per subject is on Learning insights."
        action={
          <Link href="/learning/insights" className="text-xs text-accent hover:underline">
            Learning insights
          </Link>
        }
      />
      <CardBody>
        {rows.length ? <HBars rows={rows} /> : <p className="text-xs text-muted">No focused time in this range.</p>}
      </CardBody>
    </Card>
  );
}
