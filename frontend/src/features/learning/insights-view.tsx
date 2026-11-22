"use client";

import { format, parseISO } from "date-fns";
import { ArrowLeft, ChartColumn } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ChartFigure, HBars, heatStyle, Metric, RANGES, Segmented, StackedBars } from "@/components/ui/chart";
import { EmptyState, ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { labelEvery, weekLabel } from "@/features/focus/insights";
import { errorMessage } from "@/lib/api/client";
import { minutesLabel, percent } from "@/lib/utils";

import { useLearningAnalytics } from "./api";
import {
  adherence,
  confidenceLabel,
  cumulativeCompleted,
  dayColumns,
  studyLevel,
  subjectColumns,
  subjectTotals,
  type LearningAnalytics,
} from "./insights";
import { SWATCH } from "./options";

export function LearningInsights() {
  const [weeks, setWeeks] = useState(12);
  const { data, isLoading, error } = useLearningAnalytics(weeks);
  const empty =
    data && !data.total_minutes && !data.topics_total && !data.card_reviews && !data.topics_completed_before;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Learning insights"
        description="Real progress over time spent: topics finished, what you remember, and how steadily you study."
        actions={
          <>
            <Link
              href="/learning"
              className="inline-flex h-9 items-center gap-2 rounded-md px-3 text-sm text-muted hover:bg-surface-2 hover:text-text"
            >
              <ArrowLeft className="size-4" aria-hidden /> Learning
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
      ) : empty ? (
        <EmptyState
          icon={<ChartColumn className="size-5" />}
          title="Nothing to chart yet"
          description="Add a subject, study a topic or review a few cards, and your progress will show up here."
        />
      ) : data ? (
        <Insights data={data} />
      ) : null}
    </div>
  );
}

function Insights({ data }: { data: LearningAnalytics }) {
  const onTime = adherence(data);
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Metric
          label="Studied"
          value={minutesLabel(data.total_minutes)}
          hint={`${minutesLabel(data.week_minutes)} this week`}
        />
        <Metric
          label="Topics completed"
          value={String(data.topics_completed)}
          hint={`${data.topics_completed_before + data.topics_completed} of ${data.topics_total} in all`}
        />
        <Metric
          label="Card retention"
          value={data.retention != null ? percent(data.retention) : "—"}
          hint={data.card_reviews ? `${data.card_reviews} reviews` : "No card reviews yet"}
        />
        <Metric
          label="Reviews on time"
          value={onTime.rate != null ? percent(onTime.rate) : "—"}
          hint={
            data.overdue_cards + data.overdue_revisions
              ? `${data.overdue_cards + data.overdue_revisions} overdue now`
              : "Nothing overdue"
          }
        />
      </div>
      <SubjectHours data={data} />
      <div className="grid gap-6 lg:grid-cols-2">
        <TopicsCompleted data={data} />
        <Confidence data={data} />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Consistency data={data} />
        <ReviewHealth data={data} />
      </div>
    </>
  );
}

function SubjectHours({ data }: { data: LearningAnalytics }) {
  const totals = subjectTotals(data);
  const names = new Map(data.subjects.map((s) => [s.id, s.name]));
  return (
    <Card>
      <CardHeader title="Hours per subject" description="Study sessions on a topic, per week" />
      <CardBody className="grid gap-6 lg:grid-cols-[2fr_1fr]">
        <div>
          <ChartFigure
            label="Study minutes per week by subject"
            table={{
              columns: ["Week of", "Total", "By subject"],
              rows: data.weekly.map((w) => [
                weekLabel(w.week_start),
                minutesLabel(w.minutes),
                w.by_subject.map((x) => `${names.get(x.subject_id)}: ${minutesLabel(x.minutes)}`).join(", ") || "—",
              ]),
            }}
          >
            <StackedBars columns={subjectColumns(data)} labelEvery={labelEvery(data.weeks)} />
          </ChartFigure>
        </div>
        {totals.length ? (
          <HBars
            rows={totals.map((t) => ({
              key: t.subject.id,
              label: (
                <Link href={`/learning/${t.subject.id}`} className="inline-flex items-center gap-2 hover:underline">
                  <span className={`size-2.5 shrink-0 rounded-sm ${SWATCH[t.subject.color]}`} aria-hidden />
                  {t.subject.name}
                </Link>
              ),
              value: t.minutes,
              display: minutesLabel(t.minutes),
              barClassName: SWATCH[t.subject.color],
            }))}
          />
        ) : (
          <p className="text-xs text-muted">No study sessions in this range.</p>
        )}
      </CardBody>
    </Card>
  );
}

function TopicsCompleted({ data }: { data: LearningAnalytics }) {
  const running = cumulativeCompleted(data);
  return (
    <Card>
      <CardHeader
        title="Topics completed"
        description={`${running.at(-1) ?? 0} completed in all, ${data.topics_completed} in this range`}
      />
      <CardBody>
        <ChartFigure
          label="Topics completed per week"
          table={{
            columns: ["Week of", "Completed", "Running total"],
            rows: data.weekly.map((w, i) => [weekLabel(w.week_start), w.topics_completed, running[i]]),
          }}
        >
          <StackedBars
            height={110}
            labelEvery={labelEvery(data.weeks)}
            columns={data.weekly.map((w) => ({
              key: w.week_start,
              label: weekLabel(w.week_start),
              segments: [{ key: "done", value: w.topics_completed, className: "bg-success" }],
            }))}
          />
        </ChartFigure>
      </CardBody>
    </Card>
  );
}

function Confidence({ data }: { data: LearningAnalytics }) {
  return (
    <Card>
      <CardHeader title="Confidence" description={`Across ${data.topics_total} topics in active subjects`} />
      <CardBody>
        <HBars
          rows={[...data.confidence].reverse().map((b) => ({
            key: String(b.confidence),
            label: <span className={b.confidence ? undefined : "text-muted"}>{confidenceLabel(b.confidence)}</span>,
            value: b.topics,
            display: String(b.topics),
            barClassName: b.confidence == null ? "bg-border" : b.confidence <= 2 ? "bg-warning" : "bg-accent",
          }))}
        />
      </CardBody>
    </Card>
  );
}

function Consistency({ data }: { data: LearningAnalytics }) {
  const cols = dayColumns(data.days);
  return (
    <Card>
      <CardHeader
        title="Study days"
        description={`${data.study_days} of ${data.days.length} days · current streak ${data.current_streak} · longest ${data.longest_streak}`}
      />
      <CardBody>
        <ChartFigure
          label="Study minutes per day"
          table={{
            columns: ["Day", "Minutes"],
            rows: data.days.filter((d) => d.minutes > 0).map((d) => [d.day, minutesLabel(d.minutes)]),
          }}
        >
          <div className="flex gap-0.5 overflow-x-auto">
            {cols.map((week, i) => (
              <div key={i} className="grid shrink-0 grid-rows-7 gap-0.5">
                {week.map((d, j) =>
                  d ? (
                    <span
                      key={d.day}
                      title={`${format(parseISO(d.day), "EEE d MMM")}: ${minutesLabel(d.minutes)}`}
                      className="size-3 rounded-[3px]"
                      style={heatStyle(studyLevel(d.minutes))}
                    />
                  ) : (
                    <span key={`pad-${j}`} className="size-3" />
                  ),
                )}
              </div>
            ))}
          </div>
        </ChartFigure>
        <div className="mt-3 flex items-center gap-1.5 text-[10px] text-muted">
          None
          {[0.25, 0.5, 0.75, 1].map((l) => (
            <span key={l} className="size-2.5 rounded-[3px]" style={heatStyle(l)} aria-hidden />
          ))}
          2h+
        </div>
      </CardBody>
    </Card>
  );
}

function ReviewHealth({ data }: { data: LearningAnalytics }) {
  const reviewed = data.weekly.some((w) => w.card_reviews);
  return (
    <Card>
      <CardHeader
        title="Review"
        description={`Card reviews per week · retention ${data.retention != null ? percent(data.retention) : "—"}`}
        action={
          <Link href="/learning/review" className="text-xs text-accent hover:underline">
            Review now
          </Link>
        }
      />
      <CardBody className="space-y-4">
        {reviewed ? (
          <ChartFigure
            label="Card reviews and retention per week"
            table={{
              columns: ["Week of", "Reviews", "Retention"],
              rows: data.weekly.map((w) => [
                weekLabel(w.week_start),
                w.card_reviews,
                w.retention != null ? percent(w.retention) : "—",
              ]),
            }}
          >
            <StackedBars
              height={90}
              labelEvery={labelEvery(data.weeks)}
              columns={data.weekly.map((w) => ({
                key: w.week_start,
                label: weekLabel(w.week_start),
                segments: [{ key: "reviews", value: w.card_reviews, className: "bg-accent" }],
              }))}
            />
          </ChartFigure>
        ) : (
          <p className="text-xs text-muted">No card reviews in this range.</p>
        )}
        <dl className="grid grid-cols-2 gap-3 text-sm">
          <Fact
            label="Cards on time"
            value={data.card_adherence.total ? `${data.card_adherence.on_time} of ${data.card_adherence.total}` : "—"}
          />
          <Fact
            label="Revisions on time"
            value={
              data.revision_adherence.total
                ? `${data.revision_adherence.on_time} of ${data.revision_adherence.total}`
                : "—"
            }
          />
          <Fact label="Cards overdue" value={String(data.overdue_cards)} />
          <Fact label="Revisions overdue" value={String(data.overdue_revisions)} />
        </dl>
      </CardBody>
    </Card>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="tabular-nums">{value}</dd>
    </div>
  );
}
