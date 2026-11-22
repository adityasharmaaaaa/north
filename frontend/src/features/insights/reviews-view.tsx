"use client";

import { format, parseISO } from "date-fns";
import { ChevronLeft, ChevronRight, ChartColumn, Sparkles } from "lucide-react";
import { useState, type ReactNode } from "react";

import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { ProgressBar } from "@/components/ui/progress";
import { TabList, TabPanel, Tabs } from "@/components/ui/tabs";
import { fmtINR } from "@/features/finance/format";
import { errorMessage, type S } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";
import { minutesLabel, percent, titleCase } from "@/lib/utils";

import { useReview, useReviewList, useWriteReview, type ReviewKind } from "./api";
import { NarrativeView } from "./narrative";

/** "16 – 22 Nov 2026", "28 Dec 2026 – 3 Jan 2027", or "November 2026" for a month. */
export function periodLabel(kind: ReviewKind, start: string, end: string): string {
  const a = parseISO(start);
  const b = parseISO(end);
  if (kind === "monthly") return format(a, "MMMM yyyy");
  if (a.getFullYear() !== b.getFullYear()) return `${format(a, "d MMM yyyy")} – ${format(b, "d MMM yyyy")}`;
  if (a.getMonth() !== b.getMonth()) return `${format(a, "d MMM")} – ${format(b, "d MMM yyyy")}`;
  return `${format(a, "d")} – ${format(b, "d MMM yyyy")}`;
}

/** "+40m vs last week", "−1h 10m vs last month", "same as last week". */
export function deltaLabel(current: number, previous: number, kind: ReviewKind): string {
  const unit = kind === "weekly" ? "week" : "month";
  const d = current - previous;
  if (d === 0) return `same as last ${unit}`;
  return `${d > 0 ? "+" : "−"}${minutesLabel(Math.abs(d))} vs last ${unit}`;
}

const HEALTH: Record<string, { label: string; tone: Tone }> = {
  on_track: { label: "On track", tone: "success" },
  at_risk: { label: "At risk", tone: "warning" },
  off_track: { label: "Off track", tone: "danger" },
};

function adherenceTone(a: number): "success" | "warning" | "danger" {
  return a >= 0.8 ? "success" : a >= 0.5 ? "warning" : "danger";
}

export function ReviewsView() {
  const [kind, setKind] = useState<ReviewKind>("weekly");
  // Any day in the period to show; null is the default (the latest finished period).
  const [day, setDay] = useState<string | null>(null);
  const { data, isLoading, error } = useReview(kind, day);
  const list = useReviewList();

  return (
    <div>
      <PageHeader
        title="Reviews"
        description="What actually happened, from your tasks, focus, learning, habits, fitness, money and journal."
      />
      <Tabs
        value={kind}
        onValueChange={(v) => {
          setKind(v as ReviewKind);
          setDay(null);
        }}
      >
        <TabList
          items={[
            { value: "weekly", label: "Weekly" },
            { value: "monthly", label: "Monthly" },
          ]}
        />
        {(["weekly", "monthly"] as const).map((k) => (
          <TabPanel key={k} value={k} className="mt-4 grid gap-6 xl:grid-cols-[1fr_16rem]">
            <div className="min-w-0 space-y-4">
              {error ? (
                <ErrorNote message={errorMessage(error)} />
              ) : isLoading || !data ? (
                <div className="space-y-4">
                  <Skeleton className="h-10 w-64" />
                  <Skeleton className="h-40" />
                  <Skeleton className="h-64" />
                </div>
              ) : (
                <ReviewBody review={data} kind={kind} onGo={setDay} />
              )}
            </div>

            <aside aria-label="Past reviews">
              <h2 className="mb-2 text-xs font-medium text-muted">Written reviews</h2>
              {list.data?.length ? (
                <ul className="space-y-1">
                  {list.data.map((r) => (
                    <li key={`${r.kind}-${r.start}`}>
                      <button
                        type="button"
                        onClick={() => {
                          setKind(r.kind as ReviewKind);
                          setDay(r.start);
                        }}
                        className="w-full rounded-md px-2 py-1.5 text-left hover:bg-surface-2"
                      >
                        <span className="block text-xs text-muted">
                          {titleCase(r.kind)} · {periodLabel(r.kind as ReviewKind, r.start, r.end)}
                        </span>
                        <span className="line-clamp-2 text-sm">{r.headline}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-muted">None yet. Write one from a period&apos;s summary.</p>
              )}
            </aside>
          </TabPanel>
        ))}
      </Tabs>
    </div>
  );
}

function ReviewBody({
  review,
  kind,
  onGo,
}: {
  review: S["Review"];
  kind: ReviewKind;
  onGo: (day: string | null) => void;
}) {
  const f = review.facts;
  const write = useWriteReview();
  const unit = kind === "weekly" ? "week" : "month";
  const kept = f.blocks_kept + f.blocks_missed;

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="ghost" size="icon" aria-label={`Previous ${unit}`} onClick={() => onGo(review.previous_start)}>
          <ChevronLeft className="size-4" />
        </Button>
        <h2 className="font-display text-xl font-medium">{periodLabel(kind, f.start, f.end)}</h2>
        <Button
          variant="ghost"
          size="icon"
          aria-label={`Next ${unit}`}
          disabled={!review.next_start}
          onClick={() => onGo(review.next_start)}
        >
          <ChevronRight className="size-4" />
        </Button>
        {f.in_progress ? <Badge tone="accent">So far</Badge> : null}
      </div>

      <Card className="p-4 sm:p-5">
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-medium text-muted">
            <Sparkles className="size-4 text-accent" aria-hidden />
            <span>Summary</span>
            {review.narrative ? <span>· written {fmtRelative(review.narrative.generated_at)}</span> : null}
          </div>
          {review.ai_available ? (
            <Button
              variant={review.narrative ? "ghost" : "primary"}
              size="sm"
              loading={write.isPending}
              onClick={() => write.mutate({ kind, start: f.start })}
            >
              {review.narrative ? "Rewrite" : `Write this ${unit}'s review`}
            </Button>
          ) : null}
        </div>
        {write.error ? <ErrorNote message={errorMessage(write.error)} /> : null}
        {review.narrative ? (
          <NarrativeView narrative={review.narrative} today={f.end} />
        ) : (
          <p className="text-sm text-muted">
            {review.ai_available
              ? "The numbers are below. Ask for a written review to see patterns and adjustments."
              : "Set ANTHROPIC_API_KEY on the server for a written review. The numbers are below."}
          </p>
        )}
      </Card>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Tasks completed" value={String(f.tasks_completed)} />
        <Stat
          label="Deep work"
          value={minutesLabel(f.focus_minutes)}
          hint={deltaLabel(f.focus_minutes, f.focus_minutes_previous, kind)}
        />
        <Stat
          label="Planned blocks kept"
          value={kept ? `${f.blocks_kept} of ${kept}` : "—"}
          hint={f.planned_minutes ? `${minutesLabel(f.planned_minutes)} planned` : undefined}
        />
        <Stat
          label="Learning"
          value={minutesLabel(f.learning_minutes)}
          hint={f.card_reviews ? `${f.card_reviews} card reviews` : undefined}
        />
        <Stat
          label="Workouts"
          value={f.workout_target ? `${f.workouts} of ${f.workout_target}` : String(f.workouts)}
          hint={f.run_km ? `${f.run_km} km run${f.run_km_target ? ` of ${f.run_km_target}` : ""}` : undefined}
        />
        <Stat
          label="Spent"
          value={fmtINR(f.expense_paise, { compact: true })}
          hint={f.income_paise ? `${fmtINR(f.income_paise, { compact: true })} in` : undefined}
        />
        <Stat
          label="Focus rating"
          value={f.avg_focus_rating != null ? `${f.avg_focus_rating}/10` : "—"}
          hint={f.focus_sessions ? `${f.focus_sessions} sessions` : undefined}
        />
        <Stat
          label="Mood · energy"
          value={f.avg_mood != null ? `${f.avg_mood} · ${f.avg_energy ?? "—"}` : "—"}
          hint={f.journal_entries ? `${f.journal_entries} journal entries` : undefined}
        />
      </div>

      <div className="gap-4 lg:columns-2">
        <Section title="Achievements">
          <Items
            empty="Nothing completed in this period."
            groups={[
              ["Goals achieved", f.goals_completed],
              ["Milestones reached", f.milestones_completed],
              ["Topics completed", f.topics_completed],
              [f.tasks_completed > f.completed_highlights.length ? "Tasks (top)" : "Tasks", f.completed_highlights],
            ]}
          />
        </Section>

        <Section title="What slipped">
          <Items
            empty="Nothing missed. Well kept."
            groups={[
              ["Missed or skipped sessions", f.missed],
              [
                f.overdue_count > f.overdue.length ? `Overdue now (${f.overdue_count})` : "Overdue now",
                f.overdue.map((t) => t.title),
              ],
            ]}
          />
        </Section>

        {f.habits.length ? (
          <Section title="Habits">
            <ul className="space-y-2.5">
              {f.habits.map((h) => (
                <li key={h.name}>
                  <div className="mb-1 flex justify-between text-sm">
                    <span className="truncate">{h.name}</span>
                    <span className="text-muted tabular-nums">{percent(h.adherence)}</span>
                  </div>
                  <ProgressBar value={h.adherence} label={`${h.name} adherence`} tone={adherenceTone(h.adherence)} />
                </li>
              ))}
            </ul>
          </Section>
        ) : null}

        {f.goals.length ? (
          <Section title="Goals now">
            <ul className="space-y-2.5">
              {f.goals.map((g) => (
                <li key={g.id}>
                  <div className="mb-1 flex items-center justify-between gap-2 text-sm">
                    <span className="truncate">{g.title}</span>
                    {g.health && HEALTH[g.health] ? (
                      <Badge tone={HEALTH[g.health]!.tone}>{HEALTH[g.health]!.label}</Badge>
                    ) : null}
                  </div>
                  <ProgressBar value={g.progress} marker={g.expected_progress} label={`${g.title} progress`} />
                </li>
              ))}
            </ul>
          </Section>
        ) : null}

        {f.learning_by_subject.length ? (
          <Section title="Study time by subject">
            <Rows rows={f.learning_by_subject.map((s) => [s.name, minutesLabel(s.minutes)])} />
          </Section>
        ) : null}

        {f.top_spending.length ? (
          <Section title="Top spending">
            <Rows rows={f.top_spending.map((c) => [c.name, fmtINR(c.paise)])} />
          </Section>
        ) : null}

        {f.challenges.length ? (
          <Section title="From your journal">
            <ul className="space-y-2">
              {f.challenges.map((c, i) => (
                <li key={i} className="border-l-2 border-border pl-3 text-sm text-muted">
                  {c}
                </li>
              ))}
            </ul>
          </Section>
        ) : null}
      </div>

      {!f.tasks_completed && !f.focus_minutes && !f.journal_entries && !f.workouts ? (
        <EmptyState
          icon={<ChartColumn className="size-5" />}
          title="Not much recorded yet"
          description="Reviews fill in as you complete tasks, log focus, study, train and write in the journal."
        />
      ) : null}
    </>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card className="p-3.5">
      <p className="text-xs text-muted">{label}</p>
      <p className="mt-1 text-xl font-semibold tabular-nums">{value}</p>
      {hint ? <p className="mt-0.5 text-xs text-muted">{hint}</p> : null}
    </Card>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mb-4 break-inside-avoid">
      <Card>
        <CardHeader title={title} />
        <CardBody>{children}</CardBody>
      </Card>
    </div>
  );
}

function Items({ groups, empty }: { groups: [string, string[]][]; empty: string }) {
  const shown = groups.filter(([, items]) => items.length);
  if (!shown.length) return <p className="text-sm text-muted">{empty}</p>;
  return (
    <div className="space-y-3">
      {shown.map(([label, items]) => (
        <div key={label}>
          <h3 className="mb-1 text-xs font-medium text-muted">{label}</h3>
          <ul className="list-disc space-y-0.5 pl-5 text-sm">
            {items.map((t, i) => (
              <li key={i}>{t}</li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

function Rows({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="divide-y divide-border text-sm">
      {rows.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-3 py-1.5">
          <dt className="truncate">{k}</dt>
          <dd className="text-muted tabular-nums">{v}</dd>
        </div>
      ))}
    </dl>
  );
}
