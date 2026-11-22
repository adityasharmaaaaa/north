"use client";

import { useQueryClient } from "@tanstack/react-query";
import { differenceInCalendarDays, format, parseISO } from "date-fns";
import { ArrowLeft, Brain, CircleCheck, Layers, RotateCcw, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { ProgressBar } from "@/components/ui/progress";
import { errorMessage, type S } from "@/lib/api/client";

import { invalidateLearning, useReviewMutations, useReviewQueue, useReviewSummary, type Revision } from "./api";
import { Markdown } from "@/components/ui/markdown";
import { RecallButtons } from "./recall";
import { afterRating, intervalLabel, RATINGS, reveal, startSession, type Session } from "./review-session";

/** "today", "tomorrow", "in 3 days", "2 days overdue" for a yyyy-MM-dd against today. */
export function dueLabel(dueOn: string, today: string): string {
  const days = differenceInCalendarDays(parseISO(dueOn), parseISO(today));
  if (days === 0) return "today";
  if (days === 1) return "tomorrow";
  if (days > 1) return `in ${days} days`;
  return days === -1 ? "1 day overdue" : `${-days} days overdue`;
}

export function ReviewView() {
  const params = useSearchParams();
  const router = useRouter();
  const topicId = params.get("topic");
  const mode = params.get("mode");
  const summary = useReviewSummary();

  if (mode === "cards") {
    return <ReviewSession topicId={topicId} onExit={() => router.replace("/learning/review")} />;
  }

  const s = summary.data;
  const start = (topic?: string) =>
    router.push(topic ? `/learning/review?mode=cards&topic=${topic}` : "/learning/review?mode=cards");

  return (
    <div className="space-y-6">
      <PageHeader
        title="Review"
        description="Cards scheduled by spaced repetition and topic revisions, so what you learned stays learned."
        actions={
          <Button variant="secondary" onClick={() => router.push("/learning")}>
            <ArrowLeft className="size-4" aria-hidden /> Learning
          </Button>
        }
      />
      {summary.error ? <ErrorNote message={errorMessage(summary.error)} /> : null}
      {summary.isLoading || !s ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Skeleton className="h-40" />
          <Skeleton className="h-40" />
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader title="Cards" description="Due today, oldest first" />
            <CardBody className="space-y-3">
              <p className="text-3xl font-semibold tabular-nums">
                {s.cards_due}
                <span className="ml-2 text-sm font-normal text-muted">
                  {s.cards_due === 1 ? "card due" : "cards due"}
                </span>
              </p>
              {s.cards_due ? (
                <Button onClick={() => start()}>
                  <Layers className="size-4" aria-hidden /> Start review
                </Button>
              ) : (
                <p className="text-sm text-muted">
                  All caught up. Add cards to a topic from its page in{" "}
                  <Link href="/learning" className="text-accent hover:underline">
                    Learning
                  </Link>
                  .
                </p>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Weak concepts"
              description="Topics you keep forgetting: low revision recall or many forgotten cards"
            />
            <CardBody>
              {s.weak_topics.length ? (
                <ul className="space-y-2 text-sm">
                  {s.weak_topics.map((w) => (
                    <li key={w.topic.id} className="flex items-start gap-2">
                      <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
                      <div className="min-w-0">
                        <Link
                          href={`/learning/${w.topic.subject_id}?topic=${w.topic.id}`}
                          className="font-medium hover:text-accent hover:underline"
                        >
                          {w.topic.title}
                        </Link>
                        <span className="text-muted"> · {w.topic.subject_name}</span>
                        <p className="text-xs text-muted">{w.reason}</p>
                      </div>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted">None right now.</p>
              )}
            </CardBody>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader
              title="Topic revisions"
              description="Completed topics come back on a widening schedule. Each one is also a task the planner can schedule."
            />
            <CardBody className="space-y-5">
              {s.revisions_due.length ? (
                <ul className="divide-y divide-border">
                  {s.revisions_due.map((r) => (
                    <RevisionRow key={r.id} revision={r} today={s.today} onCards={() => start(r.topic.id)} />
                  ))}
                </ul>
              ) : (
                <EmptyState
                  icon={<CircleCheck className="size-5" />}
                  title="No revisions due today"
                  description="Completing a topic schedules its first revision for the next day."
                />
              )}
              {s.revisions_upcoming.length ? (
                <div>
                  <h3 className="mb-2 text-xs font-medium text-muted">Coming up this week</h3>
                  <ul className="space-y-1.5 text-sm">
                    {s.revisions_upcoming.map((r) => (
                      <li key={r.id} className="flex items-center gap-2">
                        <Link
                          href={`/learning/${r.topic.subject_id}?topic=${r.topic.id}`}
                          className="truncate hover:text-accent hover:underline"
                        >
                          {r.topic.title}
                        </Link>
                        <span className="ml-auto shrink-0 text-xs text-muted">
                          {format(parseISO(r.due_on), "EEE d MMM")} · {dueLabel(r.due_on, s.today)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </CardBody>
          </Card>
        </div>
      )}
    </div>
  );
}

function RevisionRow({ revision: r, today, onCards }: { revision: Revision; today: string; onCards: () => void }) {
  const { completeRevision } = useReviewMutations();
  return (
    <li className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center">
      <div className="min-w-0 flex-1">
        <Link
          href={`/learning/${r.topic.subject_id}?topic=${r.topic.id}`}
          className="font-medium hover:text-accent hover:underline"
        >
          {r.topic.title}
        </Link>
        <p className="text-xs text-muted">
          {r.topic.subject_name} · revision {r.step + 1} · {dueLabel(r.due_on, today)}
          {" · "}
          <button type="button" className="underline-offset-2 hover:text-text hover:underline" onClick={onCards}>
            review its cards
          </button>
        </p>
      </div>
      <RecallButtons
        topic={r.topic.title}
        disabled={completeRevision.isPending}
        onPick={(recall) =>
          completeRevision.mutate(
            { id: r.id, recall },
            {
              onSuccess: (next) => toast.success(`Next revision of ${r.topic.title} in ${next.interval_days} days.`),
              onError: (e) => toast.error(errorMessage(e)),
            },
          )
        }
      />
    </li>
  );
}

function ReviewSession({ topicId, onExit }: { topicId: string | null; onExit: () => void }) {
  const qc = useQueryClient();
  const queue = useReviewQueue(topicId);

  // Refresh counts elsewhere (summary, dashboard, topic cards) once the session ends.
  useEffect(
    () => () => {
      void invalidateLearning(qc);
    },
    [qc],
  );

  if (queue.error) return <ErrorNote message={errorMessage(queue.error)} />;
  if (!queue.data) {
    return (
      <div>
        <SessionHeader onExit={onExit} />
        <Skeleton className="mx-auto h-64 max-w-2xl" />
      </div>
    );
  }
  return <SessionRunner initial={queue.data} onExit={onExit} />;
}

function SessionHeader({ subtitle, onExit }: { subtitle?: string; onExit: () => void }) {
  return (
    <PageHeader
      title="Review cards"
      description={subtitle}
      actions={
        <Button variant="secondary" onClick={onExit}>
          <ArrowLeft className="size-4" aria-hidden /> Done
        </Button>
      }
    />
  );
}

export function SessionRunner({ initial, onExit }: { initial: S["ReviewQueue"]; onExit: () => void }) {
  const { rateCard } = useReviewMutations();
  const [session, setSession] = useState<Session>(() => startSession(initial));
  const total = initial.cards.length;
  const card = session?.queue[0];

  function rate(rating: number) {
    if (!card || rateCard.isPending) return;
    rateCard.mutate(
      { id: card.id, rating },
      {
        onSuccess: (rated) => setSession((s) => afterRating(s, rated, rating)),
        onError: (e) => toast.error(errorMessage(e)),
      },
    );
  }

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const el = e.target as HTMLElement | null;
      if (el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName))) return;
      if (!session.queue.length) return;
      if (!session.revealed && (e.key === " " || e.key === "Enter")) {
        if (el?.tagName === "BUTTON" && e.key === "Enter") return; // let the focused button act
        e.preventDefault();
        setSession(reveal(session));
      } else if (session.revealed && ["1", "2", "3", "4"].includes(e.key)) {
        e.preventDefault();
        rate(Number(e.key));
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const header = (
    <SessionHeader subtitle={card ? `${card.topic.subject_name} · ${card.topic.title}` : undefined} onExit={onExit} />
  );

  if (!card) {
    return (
      <div>
        {header}
        <EmptyState
          icon={<Brain className="size-6" />}
          title={session.reviewed ? "Session complete" : "Nothing due"}
          description={
            session.reviewed
              ? `${session.reviewed} review${session.reviewed === 1 ? "" : "s"}, ${session.forgotten} forgotten. See you at the next one.`
              : "No cards are due today."
          }
          action={<Button onClick={onExit}>Back to review</Button>}
        />
      </div>
    );
  }

  const done = Math.max(0, total - session.queue.length);
  const now = new Date().toISOString();
  return (
    <div>
      {header}
      <div className="mx-auto max-w-2xl space-y-4">
        <div className="flex items-center gap-3 text-xs text-muted">
          <ProgressBar value={total ? done / total : 0} label="Cards finished this session" className="flex-1" />
          <span className="tabular-nums">
            {session.queue.length} left · {session.reviewed} reviewed
          </span>
        </div>
        <Card>
          <section aria-label="Card" className="space-y-4 p-6">
            <div>
              <h2 className="mb-2 text-xs font-medium text-muted">Prompt</h2>
              <div className="text-lg">
                <Markdown source={card.prompt} />
              </div>
            </div>
            {session.revealed ? (
              <div className="border-t border-border pt-4" aria-live="polite">
                <h2 className="mb-2 text-xs font-medium text-muted">Answer</h2>
                <Markdown source={card.answer} />
              </div>
            ) : null}
          </section>
        </Card>
        {session.revealed ? (
          <div role="group" aria-label="How well did you remember?" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {RATINGS.map((r) => (
              <Button
                key={r.value}
                variant={r.value === 3 ? "primary" : "secondary"}
                className="h-auto flex-col py-2"
                disabled={rateCard.isPending}
                onClick={() => rate(r.value)}
              >
                <span className="font-medium">{r.label}</span>{" "}
                <span className="text-xs opacity-80">
                  <kbd className="font-sans">{r.value}</kbd> · <span className="sr-only">back in</span>{" "}
                  {intervalLabel(now, card.next_due[r.key])}
                </span>
              </Button>
            ))}
          </div>
        ) : (
          <div className="flex flex-col items-center gap-2">
            <Button onClick={() => setSession(reveal(session))} className="min-w-48">
              <RotateCcw className="size-4" aria-hidden /> Show answer
            </Button>
            <p className="text-xs text-muted">
              Recall it first, then press <kbd>Space</kbd>. Rate with <kbd>1</kbd>–<kbd>4</kbd>.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
