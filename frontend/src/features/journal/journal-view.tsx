"use client";

import { NotebookPen, PenLine } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { ChartFigure, LegendItem, Metric, PairedBars, Segmented } from "@/components/ui/chart";
import { EmptyState, ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { useTimezone } from "@/features/me/api";
import { errorMessage } from "@/lib/api/client";
import { localDate } from "@/lib/time";

import { useJournalInsights, useJournalList } from "./api";
import { dayLabel, ENERGY_LABELS, fillSeries, MOOD_LABELS } from "./text";

const RANGES = [
  { value: 14, label: "2 weeks" },
  { value: 30, label: "30 days" },
  { value: 90, label: "90 days" },
];

export function JournalView() {
  const tz = useTimezone();
  const today = localDate(tz);
  const [days, setDays] = useState(30);
  const insights = useJournalInsights(days);
  const list = useJournalList(60);
  const writtenToday = list.data?.[0]?.day === today;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Journal"
        description="A few minutes each evening: what happened, how you felt, and tomorrow's three priorities."
        actions={
          <Link
            href={`/journal/${today}`}
            className="inline-flex h-9 items-center gap-2 rounded-md bg-accent px-3.5 text-sm text-accent-fg shadow-sm hover:opacity-90"
          >
            <PenLine className="size-4" aria-hidden /> {writtenToday ? "Open today's entry" : "Write today's entry"}
          </Link>
        }
      />
      {insights.error ? <ErrorNote message={errorMessage(insights.error)} /> : null}
      {insights.data ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Metric
            label="Streak"
            value={`${insights.data.streak} day${insights.data.streak === 1 ? "" : "s"}`}
            hint={`Longest ${insights.data.longest_streak}`}
          />
          <Metric label="Entries" value={String(insights.data.entries)} hint={`In the last ${days} days`} />
          <Metric
            label="Mood, last 7 days"
            value={insights.data.avg_mood_7d != null ? insights.data.avg_mood_7d.toFixed(1) : "—"}
            hint={
              insights.data.avg_mood_7d != null ? MOOD_LABELS[Math.round(insights.data.avg_mood_7d) - 1] : "Not rated"
            }
          />
          <Metric
            label="Energy, last 7 days"
            value={insights.data.avg_energy_7d != null ? insights.data.avg_energy_7d.toFixed(1) : "—"}
            hint={
              insights.data.avg_energy_7d != null
                ? ENERGY_LABELS[Math.round(insights.data.avg_energy_7d) - 1]
                : "Not rated"
            }
          />
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-24" />
          ))}
        </div>
      )}

      <Card>
        <CardHeader
          title="Mood and energy"
          description="1 (low) to 5 (high), per day"
          action={<Segmented label="Range" value={days} onChange={setDays} options={RANGES} />}
        />
        <CardBody>
          {insights.data ? (
            <MoodChart series={insights.data.series} today={today} days={days} />
          ) : (
            <Skeleton className="h-36" />
          )}
        </CardBody>
      </Card>

      <section aria-labelledby="journal-entries">
        <h2 id="journal-entries" className="mb-2 text-sm font-semibold">
          Entries
        </h2>
        {list.error ? <ErrorNote message={errorMessage(list.error)} /> : null}
        {list.isLoading ? (
          <Skeleton className="h-40" />
        ) : list.data?.length ? (
          <ul className="divide-y divide-border rounded-lg border border-border bg-surface">
            {list.data.map((e) => (
              <li key={e.day}>
                <Link href={`/journal/${e.day}`} className="flex items-start gap-4 px-4 py-3 hover:bg-surface-2/60">
                  <span className="w-28 shrink-0 text-sm font-medium">{dayLabel(e.day, "short")}</span>
                  <span className="min-w-0 flex-1 truncate text-sm text-muted">{e.preview || "—"}</span>
                  <span className="shrink-0 text-xs text-muted tabular-nums">
                    {[
                      e.mood ? `Mood ${e.mood}` : null,
                      e.energy ? `Energy ${e.energy}` : null,
                      e.priority_count ? `${e.priority_count} priorit${e.priority_count === 1 ? "y" : "ies"}` : null,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState
            icon={<NotebookPen className="size-6" />}
            title="No entries yet"
            description="Write tonight's entry: it takes five minutes and sets up tomorrow."
          />
        )}
      </section>
    </div>
  );
}

function MoodChart({ series, today, days }: { series: Parameters<typeof fillSeries>[0]; today: string; days: number }) {
  const points = fillSeries(series, today, days);
  if (!series.some((p) => p.mood || p.energy)) {
    return <p className="text-sm text-muted">Rate your mood and energy in an entry to see the trend here.</p>;
  }
  return (
    <ChartFigure
      label="Mood and energy per day"
      table={{
        columns: ["Day", "Mood", "Energy"],
        rows: points.filter((p) => p.mood || p.energy).map((p) => [p.day, p.mood ?? "—", p.energy ?? "—"]),
      }}
    >
      <PairedBars
        height={140}
        max={5}
        labelEvery={days > 30 ? 14 : 7}
        columns={points.map((p) => ({
          key: p.day,
          label: p.day.slice(8),
          values: [
            { value: p.mood ?? 0, className: "bg-accent" },
            { value: p.energy ?? 0, className: "bg-subject-sage" },
          ],
        }))}
      />
      <div className="mt-3 flex gap-4">
        <LegendItem className="bg-accent">Mood</LegendItem>
        <LegendItem className="bg-subject-sage">Energy</LegendItem>
      </div>
    </ChartFigure>
  );
}
