"use client";

import { RefreshCw, Sparkles } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef } from "react";

import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote, Skeleton } from "@/components/ui/feedback";
import { errorMessage, type S } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";
import { minutesLabel } from "@/lib/utils";

import { useDailyBriefing, useWriteDaily } from "./api";
import { NarrativeView } from "./narrative";

export const REASON: Record<S["FactTask"]["reason"], { label: string; tone: Tone }> = {
  picked: { label: "Picked", tone: "accent" },
  overdue: { label: "Overdue", tone: "danger" },
  due_today: { label: "Due today", tone: "warning" },
  scheduled: { label: "Scheduled", tone: "neutral" },
  goal_at_risk: { label: "Goal behind", tone: "warning" },
  due_soon: { label: "Due soon", tone: "neutral" },
};

/** One line under the narrative: the numbers it was written from. */
export function dayLine(f: S["DailyFacts"]): string {
  const parts = [`${minutesLabel(f.free_minutes_left)} free`];
  if (f.overdue_count) parts.push(`${f.overdue_count} overdue`);
  if (f.goals_attention.length)
    parts.push(`${f.goals_attention.length} goal${f.goals_attention.length === 1 ? "" : "s"} behind`);
  if (f.cards_due) parts.push(`${f.cards_due} card${f.cards_due === 1 ? "" : "s"} to review`);
  if (f.habits_left.length) parts.push(`${f.habits_left.length} habit${f.habits_left.length === 1 ? "" : "s"} left`);
  return parts.join(" · ");
}

/** "Today's briefing" (SPEC §3): the deterministic priorities, and the AI's short read of
 * the day when a key is set. The narrative is written once a day, on first open. */
export function BriefingCard() {
  const { data, isLoading, error } = useDailyBriefing();
  const write = useWriteDaily();
  const asked = useRef(false);

  const shouldWrite = !!data && data.ai_available && !data.narrative;
  useEffect(() => {
    if (shouldWrite && !asked.current) {
      asked.current = true;
      write.mutate();
    }
  }, [shouldWrite, write]);

  if (error) return <ErrorNote message={errorMessage(error)} />;
  if (isLoading || !data) return <Skeleton className="h-40" />;

  const f = data.facts;
  return (
    <Card className="p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-medium text-muted">
          <Sparkles className="size-4 text-accent" aria-hidden />
          <h2>Today&apos;s briefing</h2>
          {data.narrative ? <span>· written {fmtRelative(data.narrative.generated_at)}</span> : null}
        </div>
        <div className="flex items-center gap-1">
          <Link href="/reviews" className="px-2 text-xs text-accent hover:underline">
            Weekly review
          </Link>
          {data.ai_available && data.narrative ? (
            <Button
              variant="ghost"
              size="sm"
              loading={write.isPending}
              onClick={() => write.mutate()}
              aria-label="Rewrite today's briefing"
            >
              <RefreshCw className="size-3.5" aria-hidden />
            </Button>
          ) : null}
        </div>
      </div>

      <div className="mt-3 grid gap-5 lg:grid-cols-[3fr_2fr]">
        <div className="min-w-0">
          {data.narrative ? (
            <NarrativeView narrative={data.narrative} today={f.date} />
          ) : write.isPending ? (
            <div className="space-y-2" aria-live="polite">
              <p className="text-sm text-muted">Writing your briefing…</p>
              <Skeleton className="h-5 w-3/4" />
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-4 w-5/6" />
            </div>
          ) : write.error ? (
            <div className="space-y-2">
              <ErrorNote message={errorMessage(write.error)} />
              <Button variant="secondary" size="sm" onClick={() => write.mutate()}>
                Try again
              </Button>
            </div>
          ) : (
            <p className="text-sm text-muted">
              {f.priorities.length
                ? "Here is what deserves your attention first."
                : "Nothing pressing today. Plan some focused work, or rest."}
              {data.ai_available ? null : (
                <span className="block pt-1 text-xs">Set ANTHROPIC_API_KEY on the server for a written briefing.</span>
              )}
            </p>
          )}
          <p className="mt-3 text-xs text-muted">{dayLine(f)}</p>
        </div>

        <div className="min-w-0">
          <h3 className="mb-1.5 text-xs font-medium text-muted">Top priorities</h3>
          {f.priorities.length ? (
            <ol className="space-y-1.5">
              {f.priorities.map((p, i) => (
                <li key={p.id} className="flex items-start gap-2 text-sm">
                  <span className="w-4 shrink-0 text-right text-xs text-muted tabular-nums">{i + 1}.</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate">{p.title}</span>
                    {p.goal ? <span className="block truncate text-xs text-muted">{p.goal}</span> : null}
                  </span>
                  <Badge tone={REASON[p.reason].tone}>{REASON[p.reason].label}</Badge>
                </li>
              ))}
            </ol>
          ) : (
            <p className="text-sm text-muted">No tasks are due or scheduled.</p>
          )}
        </div>
      </div>
    </Card>
  );
}
