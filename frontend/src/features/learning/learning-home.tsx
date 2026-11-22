"use client";

import { ArrowRight, ChartColumn, GraduationCap, Layers, ListPlus, Play, Plus, Sparkles } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState, ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { ProgressBar } from "@/components/ui/progress";
import { errorMessage } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";
import { cn, minutesLabel, percent } from "@/lib/utils";

import { useLearningMutations, useNextUp, useReviewSummary, useSubjects, type Subject } from "./api";
import { SUGGESTED_SUBJECTS, SWATCH } from "./options";
import { useStudyActions } from "./study";
import { SubjectFormDialog } from "./subject-form";

export function LearningHome() {
  const [archived, setArchived] = useState(false);
  const subjects = useSubjects(archived);
  const [creating, setCreating] = useState(false);
  const [suggesting, setSuggesting] = useState(false);
  const review = useReviewSummary();
  const dueCount = (review.data?.cards_due ?? 0) + (review.data?.revisions_due.length ?? 0);

  const list = subjects.data ?? [];
  const active = list.filter((s) => !s.archived_at);
  const old = list.filter((s) => s.archived_at);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Learning OS"
        description="Subjects, topics and what to study next. Progress counts topics you finish, not hours."
        actions={
          <>
            <Link
              href="/learning/review"
              className="inline-flex h-9 items-center gap-2 rounded-md border border-border bg-surface px-3.5 text-sm hover:bg-surface-2"
            >
              <Layers className="size-4" aria-hidden /> Review
              {dueCount ? (
                <span className="rounded-full bg-accent px-1.5 text-xs text-accent-fg tabular-nums">
                  {dueCount}
                  <span className="sr-only"> due</span>
                </span>
              ) : null}
            </Link>
            <Link
              href="/learning/insights"
              className="inline-flex h-9 items-center gap-2 rounded-md border border-border bg-surface px-3.5 text-sm hover:bg-surface-2"
            >
              <ChartColumn className="size-4" aria-hidden /> Insights
            </Link>
            <Button variant="secondary" onClick={() => setSuggesting(true)}>
              <ListPlus className="size-4" aria-hidden /> Add from list
            </Button>
            <Button onClick={() => setCreating(true)}>
              <Plus className="size-4" aria-hidden /> New subject
            </Button>
          </>
        }
      />
      {subjects.error ? <ErrorNote message={errorMessage(subjects.error)} /> : null}
      {subjects.isLoading ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <Skeleton className="h-36" />
          <Skeleton className="h-36" />
          <Skeleton className="h-36" />
        </div>
      ) : !active.length && !old.length ? (
        <EmptyState
          icon={<GraduationCap className="size-6" />}
          title="No subjects yet"
          description="Add the subjects you're learning, then break each one into topics with prerequisites."
          action={
            <div className="flex gap-2">
              <Link
                href="/learning/insights"
                className="inline-flex h-9 items-center gap-2 rounded-md border border-border bg-surface px-3.5 text-sm hover:bg-surface-2"
              >
                <ChartColumn className="size-4" aria-hidden /> Insights
              </Link>
              <Button variant="secondary" onClick={() => setSuggesting(true)}>
                Pick from a list
              </Button>
              <Button onClick={() => setCreating(true)}>Create a subject</Button>
            </div>
          }
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
          <section aria-labelledby="subjects-h" className="space-y-3">
            <h2 id="subjects-h" className="sr-only">
              Subjects
            </h2>
            <div className="grid gap-3 sm:grid-cols-2">
              {active.map((s) => (
                <SubjectCard key={s.id} subject={s} />
              ))}
            </div>
            {old.length ? (
              <>
                <h3 className="pt-2 text-xs font-semibold tracking-wide text-muted uppercase">Archived</h3>
                <div className="grid gap-3 opacity-75 sm:grid-cols-2">
                  {old.map((s) => (
                    <SubjectCard key={s.id} subject={s} />
                  ))}
                </div>
              </>
            ) : null}
            <button
              type="button"
              onClick={() => setArchived((v) => !v)}
              className="text-xs text-muted underline-offset-2 hover:text-text hover:underline"
            >
              {archived ? "Hide archived subjects" : "Show archived subjects"}
            </button>
          </section>
          <NextUp />
        </div>
      )}
      <SubjectFormDialog open={creating} onOpenChange={setCreating} />
      <SuggestDialog open={suggesting} onOpenChange={setSuggesting} existing={list} />
    </div>
  );
}

function SubjectCard({ subject: s }: { subject: Subject }) {
  const t = s.topics;
  return (
    <Link
      href={`/learning/${s.id}`}
      className="group block rounded-lg border border-border bg-surface p-4 shadow-xs transition-colors hover:border-accent/40"
    >
      <div className="mb-3 flex items-start justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <span className={cn("size-2.5 shrink-0 rounded-full", SWATCH[s.color])} aria-hidden />
          <h3 className="truncate text-sm font-medium">{s.name}</h3>
        </div>
        <span className="text-sm font-semibold tabular-nums">{percent(s.progress)}</span>
      </div>
      <ProgressBar value={s.progress} label={`${s.name}: topics completed`} tone="success" />
      <dl className="mt-3 grid grid-cols-3 gap-2 text-xs">
        <div>
          <dt className="text-muted">Topics</dt>
          <dd className="font-medium tabular-nums">
            {t.completed}/{t.total}
          </dd>
        </div>
        <div>
          <dt className="text-muted">Studied</dt>
          <dd className="font-medium tabular-nums">{minutesLabel(s.study_minutes)}</dd>
        </div>
        <div>
          <dt className="text-muted">Confidence</dt>
          <dd className="font-medium tabular-nums">{s.avg_confidence != null ? `${s.avg_confidence}/5` : "—"}</dd>
        </div>
      </dl>
      <p className="mt-3 truncate text-xs text-muted">
        {s.goal ? <>◎ {s.goal.title} · </> : null}
        {s.last_studied_at ? `Last studied ${fmtRelative(s.last_studied_at)}` : "Not studied yet"}
      </p>
    </Link>
  );
}

function NextUp() {
  const next = useNextUp(6);
  const study = useStudyActions();
  return (
    <Card className="h-fit">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-1.5">
            <Sparkles className="size-4 text-accent" aria-hidden /> Next up
          </span>
        }
        description="Topics whose prerequisites are done, weakest and longest-untouched first."
      />
      <CardBody>
        {next.isLoading ? (
          <Skeleton className="h-40" />
        ) : !next.data?.length ? (
          <p className="text-sm text-muted">
            Nothing ready yet. Add topics to a subject, or mark prerequisites as completed.
          </p>
        ) : (
          <ul className="divide-y divide-border">
            {next.data.map((n) => (
              <li key={n.topic.id} className="flex items-start gap-3 py-2.5 first:pt-0 last:pb-0">
                <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", SWATCH[n.subject.color])} aria-hidden />
                <div className="min-w-0 flex-1">
                  <Link
                    href={`/learning/${n.subject.id}?topic=${n.topic.id}`}
                    className="block truncate text-sm font-medium hover:text-accent"
                  >
                    {n.topic.title}
                  </Link>
                  <p className="truncate text-xs text-muted">
                    {n.subject.name} · {n.reason}
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Focus on ${n.topic.title} now`}
                  title="Start a focus session on this topic"
                  loading={study.busy === `focus:${n.topic.id}`}
                  onClick={() => study.startFocus(n.topic)}
                >
                  <Play className="size-3.5" aria-hidden />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </CardBody>
    </Card>
  );
}

function SuggestDialog({
  open,
  onOpenChange,
  existing,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  existing: Subject[];
}) {
  const have = new Set(existing.map((s) => s.name.toLowerCase()));
  const options = SUGGESTED_SUBJECTS.filter((s) => !have.has(s.name.toLowerCase()));
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const { createSubject } = useLearningMutations();

  async function add() {
    setBusy(true);
    let added = 0;
    for (const s of options.filter((o) => picked.has(o.name))) {
      try {
        await createSubject.mutateAsync({ name: s.name, color: s.color });
        added++;
      } catch (e) {
        toast.error(`${s.name}: ${errorMessage(e)}`);
      }
    }
    setBusy(false);
    setPicked(new Set());
    if (added) toast.success(`Added ${added} subject${added === 1 ? "" : "s"}`);
    onOpenChange(false);
  }

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Add subjects"
      description="Pick the ones you're learning. You can rename or archive them later."
      footer={
        <Button onClick={add} loading={busy} disabled={!picked.size}>
          Add {picked.size || ""} <ArrowRight className="size-4" aria-hidden />
        </Button>
      }
    >
      {options.length ? (
        <fieldset>
          <legend className="sr-only">Suggested subjects</legend>
          <div className="grid gap-1.5 sm:grid-cols-2">
            {options.map((s) => {
              const on = picked.has(s.name);
              return (
                <label
                  key={s.name}
                  className={cn(
                    "flex cursor-pointer items-center gap-2 rounded-md border px-3 py-2 text-sm has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring/40",
                    on ? "border-accent bg-accent-soft" : "border-border hover:bg-surface-2",
                  )}
                >
                  <input
                    type="checkbox"
                    className="sr-only"
                    checked={on}
                    onChange={() =>
                      setPicked((prev) => {
                        const next = new Set(prev);
                        if (on) next.delete(s.name);
                        else next.add(s.name);
                        return next;
                      })
                    }
                  />
                  <span className={cn("size-2.5 rounded-full", SWATCH[s.color])} aria-hidden />
                  {s.name}
                </label>
              );
            })}
          </div>
        </fieldset>
      ) : (
        <p className="text-sm text-muted">You already have every suggested subject.</p>
      )}
    </Dialog>
  );
}
