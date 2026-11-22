"use client";

import { ArrowRight, Check, GraduationCap, HelpCircle, Info, Plus, Sparkles, Trash2, Wand2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { useSubject, useSubjects } from "@/features/learning/api";
import { HORIZONS, PRIORITIES } from "@/features/shared/options";
import { ApiError, errorMessage } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";
import { cn, minutesLabel, titleCase } from "@/lib/utils";

import { useAiStatus, useDraft, useDraftMutations, useDrafts, type Draft, type Plan } from "./api";
import {
  addMilestone,
  addTask,
  milestoneMinutes,
  planMinutes,
  planProblems,
  removeMilestone,
  removeTask,
  taskCount,
  updateMilestone,
  updateTask,
} from "./plan-edit";

const STATUS_TONE = { pending: "accent", approved: "success", discarded: "neutral" } as const;

const EXAMPLES = [
  "I want to master PostgreSQL in 30 days.",
  "I want to complete modern C++ before my internship in March.",
  "I want to build a production-ready Kafka project in six weeks.",
];

export function PilotView() {
  const status = useAiStatus();
  const drafts = useDrafts();
  const m = useDraftMutations();
  const [prompt, setPrompt] = useState("");
  const [details, setDetails] = useState("");
  const subjects = useSubjects();
  const params = useSearchParams();
  const [subjectId, setSubjectId] = useState(params.get("subject") ?? "");
  // ?draft= opens a draft directly (the assistant hands approved goal drafts over here).
  const [selected, setSelected] = useState<string | null>(params.get("draft"));
  const detailsRef = useRef<HTMLTextAreaElement>(null);
  const pendingId = drafts.data?.find((d) => d.status === "pending")?.id;
  const currentId = selected ?? pendingId ?? null;
  const current = useDraft(currentId);
  const notConfigured = status.data?.configured === false;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (prompt.trim().length < 3) return;
    m.decompose.mutate(
      { prompt: prompt.trim(), details: details.trim() || undefined, subject_id: subjectId || undefined },
      {
        onSuccess: (d) => setSelected(d.id),
        onError: (err) => toast.error(errorMessage(err)),
      },
    );
  };

  const redraft = (d: Draft) => {
    setPrompt(d.prompt);
    detailsRef.current?.focus();
    detailsRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Plan a goal with AI"
        description="Describe the outcome you want. GoalPilot drafts milestones and estimated tasks for you to edit. Nothing is created until you approve."
        actions={
          <Link href="/goals" className="text-sm text-muted hover:text-text">
            All goals
          </Link>
        }
      />

      {notConfigured ? (
        <div role="note" className="flex gap-2 rounded-md border border-border bg-surface-2 px-3 py-2.5 text-sm">
          <Info className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
          <span>
            AI drafting is off. Add <code className="font-mono text-xs">ANTHROPIC_API_KEY</code> to{" "}
            <code className="font-mono text-xs">backend/.env</code> and restart the API. Goals, tasks and the planner
            work without it.
          </span>
        </div>
      ) : null}

      <Card>
        <form onSubmit={submit}>
          <CardBody className="space-y-4">
            <Field id="pilot-prompt" label="Your goal">
              <Textarea
                id="pilot-prompt"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder={EXAMPLES[0]}
                maxLength={2000}
                className="min-h-16 text-base"
              />
            </Field>
            <div className="flex flex-wrap gap-2">
              {EXAMPLES.map((ex) => (
                <button
                  key={ex}
                  type="button"
                  onClick={() => setPrompt(ex)}
                  className="rounded-full border border-border px-2.5 py-1 text-xs text-muted transition-colors hover:bg-surface-2 hover:text-text"
                >
                  {ex}
                </button>
              ))}
            </div>
            <Field
              id="pilot-details"
              label="Anything else it should know (optional)"
              hint="Your current level, how much time you can give it, hard deadlines, answers to its questions."
            >
              <Textarea
                id="pilot-details"
                ref={detailsRef}
                value={details}
                onChange={(e) => setDetails(e.target.value)}
                maxLength={2000}
              />
            </Field>
            {subjects.data?.length ? (
              <Field
                id="pilot-subject"
                label="Plan around a subject (optional)"
                hint="GoalPilot reads its topics, prerequisites and confidence, and links each study task to its topic."
              >
                <Select id="pilot-subject" value={subjectId} onChange={(e) => setSubjectId(e.target.value)}>
                  <option value="">No subject</option>
                  {subjects.data.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} ({s.topics.completed}/{s.topics.total} topics done)
                    </option>
                  ))}
                </Select>
              </Field>
            ) : null}
            <div className="flex flex-wrap items-center justify-end gap-3">
              {m.decompose.isPending ? (
                <span className="mr-auto text-xs text-muted" role="status">
                  Thinking it through. This can take up to a minute.
                </span>
              ) : null}
              <Button
                type="submit"
                loading={m.decompose.isPending}
                disabled={notConfigured || prompt.trim().length < 3}
              >
                <Wand2 className="size-4" aria-hidden />
                Draft plan
              </Button>
            </div>
          </CardBody>
        </form>
      </Card>

      {current.error ? <ErrorNote message={errorMessage(current.error)} /> : null}
      {currentId && current.isLoading ? <Skeleton className="h-96" /> : null}
      {current.data ? (
        <DraftEditor key={`${current.data.id}:${current.data.updated_at}`} draft={current.data} onRedraft={redraft} />
      ) : !currentId && !drafts.isLoading ? (
        <EmptyState
          icon={<Sparkles className="size-6" />}
          title="No draft yet"
          description="Write a goal above. You'll get milestones and tasks with time estimates to review."
        />
      ) : null}

      {drafts.data && drafts.data.length > 0 ? (
        <Card>
          <CardHeader title="Recent drafts" />
          <CardBody className="pt-2">
            <ul className="divide-y divide-border">
              {drafts.data.map((d) => (
                <li key={d.id}>
                  <button
                    onClick={() => setSelected(d.id)}
                    className={cn(
                      "flex w-full items-center gap-3 rounded-md px-2 py-2 text-left text-sm hover:bg-surface-2",
                      d.id === currentId && "bg-surface-2",
                    )}
                  >
                    <span className="min-w-0 flex-1 truncate">{d.title}</span>
                    <span className="text-xs text-muted">
                      {d.task_count} tasks · {minutesLabel(d.total_minutes)}
                    </span>
                    <Badge tone={STATUS_TONE[d.status]}>{titleCase(d.status)}</Badge>
                    <span className="hidden w-24 text-right text-xs text-muted sm:inline">
                      {fmtRelative(d.created_at)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : null}
    </div>
  );
}

function DraftEditor({ draft, onRedraft }: { draft: Draft; onRedraft: (d: Draft) => void }) {
  const router = useRouter();
  const m = useDraftMutations();
  const [plan, setPlan] = useState<Plan>(draft.plan);
  const [dirty, setDirty] = useState(false);
  const [schedule, setSchedule] = useState(true);
  const [days, setDays] = useState(14);
  const [serverError, setServerError] = useState<string | null>(null);
  const pending = draft.status === "pending";
  const problems = planProblems(plan);
  const titleOf = new Map(plan.milestones.flatMap((ms) => ms.tasks.map((t) => [t.key, t.title] as const)));
  const subject = useSubject(plan.subject_id ?? "");
  const topicTitle = new Map((subject.data?.topic_list ?? []).map((t) => [t.id, t.title] as const));

  const edit = (next: Plan) => {
    setPlan(next);
    setDirty(true);
    setServerError(null);
  };

  const onError = (err: unknown) => {
    if (err instanceof ApiError && err.status === 422) setServerError(err.message);
    else toast.error(errorMessage(err));
  };

  const save = () => m.save.mutate({ id: draft.id, plan }, { onSuccess: () => setDirty(false), onError });

  const approve = async () => {
    try {
      if (dirty) await m.save.mutateAsync({ id: draft.id, plan });
      const d = await m.approve.mutateAsync({ id: draft.id, schedule, days });
      if (d.proposal_id) {
        toast.success("Goal created. Review the proposed schedule.");
        router.push("/planner");
      } else {
        if (d.schedule_error) toast.warning(`Goal created, but not scheduled: ${d.schedule_error}`);
        else toast.success("Goal created");
        router.push(`/goals/${d.goal_id}`);
      }
    } catch (err) {
      onError(err);
    }
  };

  return (
    <Card>
      <CardHeader
        title={<span className="text-xs font-medium tracking-wide text-muted uppercase">Draft</span>}
        description={`From “${draft.prompt}”${draft.model ? ` · ${draft.model}` : ""}`}
        action={<Badge tone={STATUS_TONE[draft.status]}>{titleCase(draft.status)}</Badge>}
      />
      <CardBody className="space-y-6">
        <fieldset disabled={!pending} className="space-y-4">
          <legend className="sr-only">Goal</legend>
          <Input
            aria-label="Goal title"
            value={plan.title}
            onChange={(e) => edit({ ...plan, title: e.target.value })}
            className="h-11 font-display text-xl"
            maxLength={300}
          />
          <div className="grid gap-3 sm:grid-cols-4">
            <Field id="draft-horizon" label="Horizon">
              <Select
                id="draft-horizon"
                value={plan.horizon}
                onChange={(e) => edit({ ...plan, horizon: e.target.value as Plan["horizon"] })}
              >
                {HORIZONS.map((h) => (
                  <option key={h} value={h}>
                    {titleCase(h)}
                  </option>
                ))}
              </Select>
            </Field>
            <Field id="draft-priority" label="Priority">
              <Select
                id="draft-priority"
                value={plan.priority}
                onChange={(e) => edit({ ...plan, priority: e.target.value as Plan["priority"] })}
              >
                {PRIORITIES.map((p) => (
                  <option key={p} value={p}>
                    {titleCase(p)}
                  </option>
                ))}
              </Select>
            </Field>
            <Field id="draft-target" label="Target date">
              <Input
                id="draft-target"
                type="date"
                value={plan.target_date ?? ""}
                onChange={(e) => edit({ ...plan, target_date: e.target.value || null })}
              />
            </Field>
            <div className="flex flex-col justify-end gap-1 pb-1.5 text-sm">
              <span className="text-xs text-muted">Total estimate</span>
              <span className="font-medium tabular-nums">
                {minutesLabel(planMinutes(plan))} · {taskCount(plan)} tasks
              </span>
            </div>
          </div>
          <Field id="draft-done" label="Done when">
            <Textarea
              id="draft-done"
              value={plan.completion_criteria ?? ""}
              onChange={(e) => edit({ ...plan, completion_criteria: e.target.value || null })}
              className="min-h-12"
            />
          </Field>
        </fieldset>

        {plan.questions.length > 0 || plan.assumptions.length > 0 ? (
          <div className="grid gap-3 md:grid-cols-2">
            {plan.questions.length > 0 ? (
              <div className="rounded-md border border-warning/30 bg-warning-soft px-3 py-2.5 text-sm">
                <p className="mb-1.5 flex items-center gap-1.5 font-medium">
                  <HelpCircle className="size-3.5 text-warning" aria-hidden /> It would help to know
                </p>
                <ul className="list-disc space-y-1 pl-5">
                  {plan.questions.map((q, i) => (
                    <li key={i}>{q}</li>
                  ))}
                </ul>
                {pending ? (
                  <button
                    type="button"
                    className="mt-2 text-xs font-medium text-accent hover:underline"
                    onClick={() => onRedraft(draft)}
                  >
                    Answer and redraft
                  </button>
                ) : null}
              </div>
            ) : null}
            {plan.assumptions.length > 0 ? (
              <div className="rounded-md border border-border bg-surface-2 px-3 py-2.5 text-sm">
                <p className="mb-1.5 font-medium">Assumed</p>
                <ul className="list-disc space-y-1 pl-5 text-muted">
                  {plan.assumptions.map((a, i) => (
                    <li key={i}>{a}</li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        ) : null}

        <fieldset disabled={!pending} className="space-y-5">
          <legend className="sr-only">Milestones and tasks</legend>
          {plan.milestones.map((ms, mi) => (
            <section key={mi} aria-label={`Milestone ${mi + 1}`} className="rounded-lg border border-border">
              <div className="flex flex-wrap items-center gap-2 border-b border-border bg-surface-2/60 px-3 py-2">
                <span className="w-6 text-xs text-muted tabular-nums">{mi + 1}.</span>
                <Input
                  aria-label={`Milestone ${mi + 1} title`}
                  value={ms.title}
                  onChange={(e) => edit(updateMilestone(plan, mi, { title: e.target.value }))}
                  className="h-8 min-w-48 flex-1 font-medium"
                />
                <Input
                  aria-label={`Milestone ${mi + 1} target date`}
                  type="date"
                  value={ms.target_date ?? ""}
                  onChange={(e) => edit(updateMilestone(plan, mi, { target_date: e.target.value || null }))}
                  className="h-8 w-40"
                />
                <span className="w-16 text-right text-xs text-muted tabular-nums">
                  {minutesLabel(milestoneMinutes(ms))}
                </span>
                {pending ? (
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Remove milestone ${mi + 1}`}
                    onClick={() => edit(removeMilestone(plan, mi))}
                  >
                    <Trash2 className="size-4" />
                  </Button>
                ) : null}
              </div>
              <ul className="divide-y divide-border">
                {ms.tasks.map((t, ti) => (
                  <li key={t.key} className="flex flex-wrap items-center gap-2 px-3 py-1.5">
                    <div className="min-w-48 flex-1">
                      <Input
                        aria-label={`Task title: ${t.title}`}
                        value={t.title}
                        onChange={(e) => edit(updateTask(plan, mi, ti, { title: e.target.value }))}
                        className="h-8 border-transparent bg-transparent hover:border-border focus:bg-surface"
                      />
                      {t.topic_id && topicTitle.get(t.topic_id) ? (
                        <p className="flex items-center gap-1 truncate px-3 text-xs text-accent">
                          <GraduationCap className="size-3" aria-hidden /> {topicTitle.get(t.topic_id)}
                        </p>
                      ) : null}
                      {t.depends_on.length > 0 ? (
                        <p className="truncate px-3 text-xs text-muted">
                          After: {t.depends_on.map((k) => titleOf.get(k) ?? k).join(", ")}
                        </p>
                      ) : null}
                    </div>
                    <Input
                      aria-label={`Minutes for ${t.title}`}
                      type="number"
                      min={5}
                      max={6000}
                      step={5}
                      value={t.estimated_minutes}
                      onChange={(e) => edit(updateTask(plan, mi, ti, { estimated_minutes: Number(e.target.value) }))}
                      className="h-8 w-20 tabular-nums"
                    />
                    <Select
                      aria-label={`Priority for ${t.title}`}
                      value={t.priority}
                      onChange={(e) =>
                        edit(updateTask(plan, mi, ti, { priority: e.target.value as typeof t.priority }))
                      }
                      className="h-8 w-28"
                    >
                      {PRIORITIES.map((p) => (
                        <option key={p} value={p}>
                          {titleCase(p)}
                        </option>
                      ))}
                    </Select>
                    {pending ? (
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={`Remove task ${t.title}`}
                        onClick={() => edit(removeTask(plan, mi, ti))}
                      >
                        <Trash2 className="size-4" />
                      </Button>
                    ) : null}
                  </li>
                ))}
              </ul>
              {pending ? (
                <div className="px-3 py-1.5">
                  <Button variant="ghost" size="sm" onClick={() => edit(addTask(plan, mi))}>
                    <Plus className="size-3.5" aria-hidden /> Add task
                  </Button>
                </div>
              ) : null}
            </section>
          ))}
          {pending ? (
            <Button variant="secondary" size="sm" onClick={() => edit(addMilestone(plan))}>
              <Plus className="size-3.5" aria-hidden /> Add milestone
            </Button>
          ) : null}
        </fieldset>

        {serverError ? <ErrorNote message={serverError} /> : null}
        {pending && problems.length > 0 ? (
          <ul className="space-y-1 text-sm text-danger" aria-live="polite">
            {problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        ) : null}

        {pending ? (
          <div className="flex flex-wrap items-center gap-3 border-t border-border pt-4">
            <div className="mr-auto flex items-center gap-2 text-sm">
              <input
                id="draft-schedule"
                type="checkbox"
                className="size-4 accent-[var(--accent)]"
                checked={schedule}
                onChange={(e) => setSchedule(e.target.checked)}
              />
              <label htmlFor="draft-schedule">Then propose sessions for the next</label>
              <Select
                aria-label="Days to schedule"
                value={days}
                disabled={!schedule}
                onChange={(e) => setDays(Number(e.target.value))}
                className="h-8 w-24"
              >
                {[7, 14, 21, 28].map((d) => (
                  <option key={d} value={d}>
                    {d} days
                  </option>
                ))}
              </Select>
            </div>
            <Button
              variant="secondary"
              onClick={() => m.discard.mutate(draft.id, { onError: (e) => toast.error(errorMessage(e)) })}
              loading={m.discard.isPending}
            >
              Discard
            </Button>
            {dirty ? (
              <Button variant="secondary" onClick={save} loading={m.save.isPending} disabled={problems.length > 0}>
                Save changes
              </Button>
            ) : null}
            <Button onClick={approve} loading={m.approve.isPending} disabled={problems.length > 0 || m.save.isPending}>
              <Check className="size-4" aria-hidden />
              Create goal
            </Button>
          </div>
        ) : draft.status === "approved" && draft.goal_id ? (
          <div className="flex flex-wrap items-center gap-4 border-t border-border pt-4 text-sm">
            <Link
              href={`/goals/${draft.goal_id}`}
              className="inline-flex items-center gap-1 text-accent hover:underline"
            >
              Open goal <ArrowRight className="size-3.5" aria-hidden />
            </Link>
            {draft.proposal_id ? (
              <Link href="/planner" className="inline-flex items-center gap-1 text-accent hover:underline">
                Review schedule <ArrowRight className="size-3.5" aria-hidden />
              </Link>
            ) : draft.schedule_error ? (
              <span className="text-muted">Not scheduled: {draft.schedule_error}</span>
            ) : null}
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}
