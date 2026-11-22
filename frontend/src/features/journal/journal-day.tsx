"use client";

import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, Mic, MicOff, Star, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Skeleton } from "@/components/ui/feedback";
import { Select, Textarea } from "@/components/ui/input";
import { useTimezone } from "@/features/me/api";
import { useCompleteTask } from "@/features/tasks/complete";
import { useTasks } from "@/features/tasks/api";
import { TaskCheckbox } from "@/features/tasks/task-row";
import { errorMessage, type S } from "@/lib/api/client";
import { localDate } from "@/lib/time";
import { cn, minutesLabel } from "@/lib/utils";

import { useJournalDay, useSaveJournal } from "./api";
import { useDictation } from "./dictation";
import { addDays, dayLabel, draftFrom, ENERGY_LABELS, MOOD_LABELS, PROMPTS, sameDraft, type Draft } from "./text";

const MAX_PRIORITIES = 3;

export function JournalDayView({ day }: { day: string }) {
  const tz = useTimezone();
  const today = localDate(tz);
  const { data, isLoading, error } = useJournalDay(day);

  const nav = (
    <div className="flex flex-wrap items-center gap-2">
      <Link href="/journal" className="text-xs text-muted hover:text-text">
        Journal
      </Link>
      <span className="text-xs text-muted" aria-hidden>
        /
      </span>
      <h1 className="font-display text-2xl font-medium tracking-tight">{day === today ? "Today" : dayLabel(day)}</h1>
      {day === today ? <span className="text-sm text-muted">{dayLabel(day)}</span> : null}
      <div className="ml-auto flex items-center gap-1">
        <Link
          href={`/journal/${addDays(day, -1)}`}
          aria-label="Previous day"
          className="rounded-md p-2 text-muted hover:bg-surface-2 hover:text-text"
        >
          <ChevronLeft className="size-4" />
        </Link>
        {day < today ? (
          <>
            <Link
              href={`/journal/${addDays(day, 1)}`}
              aria-label="Next day"
              className="rounded-md p-2 text-muted hover:bg-surface-2 hover:text-text"
            >
              <ChevronRight className="size-4" />
            </Link>
            <Link href={`/journal/${today}`} className="rounded-md px-2 py-1 text-xs text-accent hover:bg-surface-2">
              Today
            </Link>
          </>
        ) : null}
      </div>
    </div>
  );

  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return <ErrorNote message="That isn't a date." />;
  if (error) return <ErrorNote message={errorMessage(error)} />;
  if (isLoading || !data) {
    return (
      <div className="space-y-4">
        {nav}
        <Skeleton className="h-96" />
      </div>
    );
  }
  return (
    <div className="space-y-6">
      {nav}
      {day > today ? (
        <ErrorNote message="This day hasn't happened yet. You can write it once it comes." />
      ) : (
        <JournalForm key={`${day}:${data.entry.updated_at ?? "new"}`} data={data} isToday={day === today} />
      )}
    </div>
  );
}

function JournalForm({ data, isToday }: { data: S["JournalDay"]; isToday: boolean }) {
  const day = data.entry.day;
  const initial = draftFrom(data.entry);
  const [draft, setDraft] = useState<Draft>(initial);
  const [chosen, setChosen] = useState<S["TaskOut"][]>(data.entry.priorities);
  const save = useSaveJournal();
  const dirty = !sameDraft(draft, initial);
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => setDraft((d) => ({ ...d, [key]: value }));

  const submit = () =>
    save.mutate(
      { day, ...draft },
      {
        onSuccess: () => toast.success("Journal saved"),
        onError: (e) => toast.error(errorMessage(e)),
      },
    );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "s") {
        e.preventDefault();
        if (dirty) submit();
      }
    };
    const onUnload = (e: BeforeUnloadEvent) => {
      if (dirty) e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("beforeunload", onUnload);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("beforeunload", onUnload);
    };
  });

  const setPriorities = (tasks: S["TaskOut"][]) => {
    setChosen(tasks);
    set(
      "priority_task_ids",
      tasks.map((t) => t.id),
    );
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_19rem]">
      <div className="min-w-0 space-y-5">
        <div className="grid gap-4 sm:grid-cols-2">
          <Scale legend="Mood" labels={MOOD_LABELS} value={draft.mood ?? null} onChange={(v) => set("mood", v)} />
          <Scale
            legend="Energy"
            labels={ENERGY_LABELS}
            value={draft.energy ?? null}
            onChange={(v) => set("energy", v)}
          />
        </div>
        {PROMPTS.map((p) => (
          <PromptField
            key={p.key}
            id={`journal-${p.key}`}
            label={p.label}
            hint={p.hint}
            value={draft[p.key] ?? ""}
            onChange={(v) => set(p.key, v)}
          />
        ))}
        <PriorityPicker chosen={chosen} onChange={setPriorities} isToday={isToday} />
        <div className="sticky bottom-0 flex items-center justify-end gap-3 border-t border-border bg-bg/95 py-3 backdrop-blur">
          <span className="text-xs text-muted" role="status" aria-live="polite">
            {dirty ? "Unsaved changes" : data.entry.exists ? "Saved" : "Nothing saved yet"}
          </span>
          <Button onClick={submit} loading={save.isPending} disabled={!dirty}>
            Save entry
          </Button>
        </div>
      </div>
      <aside className="space-y-4" aria-label="The day at a glance">
        <TodaysPriorities tasks={data.todays_priorities} isToday={isToday} />
        <DaySummary summary={data.summary} isToday={isToday} />
      </aside>
    </div>
  );
}

function Scale({
  legend,
  labels,
  value,
  onChange,
}: {
  legend: string;
  labels: string[];
  value: number | null;
  onChange: (v: number | null) => void;
}) {
  return (
    <fieldset className="rounded-lg border border-border bg-surface p-3">
      <legend className="px-1 text-xs font-medium text-muted">{legend}</legend>
      <div className="flex items-center gap-1.5">
        {labels.map((label, i) => {
          const n = i + 1;
          const on = value === n;
          return (
            <label
              key={n}
              title={label}
              className={cn(
                "flex size-9 cursor-pointer items-center justify-center rounded-full border text-sm tabular-nums transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring/40",
                on ? "border-accent bg-accent text-accent-fg" : "border-border hover:border-accent",
              )}
            >
              <input
                type="radio"
                name={legend}
                value={n}
                checked={on}
                onChange={() => onChange(n)}
                className="sr-only"
                aria-label={`${n}: ${label}`}
              />
              {n}
            </label>
          );
        })}
        <span className="ml-1 min-w-16 text-xs text-muted">{value ? labels[value - 1] : "Not set"}</span>
        {value ? (
          <button
            type="button"
            onClick={() => onChange(null)}
            className="ml-auto rounded p-1 text-muted hover:bg-surface-2 hover:text-text"
            aria-label={`Clear ${legend.toLowerCase()}`}
          >
            <X className="size-3.5" />
          </button>
        ) : null}
      </div>
    </fieldset>
  );
}

function PromptField({
  id,
  label,
  hint,
  value,
  onChange,
}: {
  id: string;
  label: string;
  hint: string;
  value: string;
  onChange: (v: string) => void;
}) {
  const dictation = useDictation((text) => onChange(value ? `${value.replace(/\s+$/, "")} ${text}` : text));
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-end justify-between gap-2">
        <label htmlFor={id} className="text-sm font-medium">
          {label}
        </label>
        {dictation.supported ? (
          <button
            type="button"
            onClick={dictation.listening ? dictation.stop : dictation.start}
            aria-pressed={dictation.listening}
            aria-label={
              dictation.listening ? `Stop dictating ${label.toLowerCase()}` : `Dictate ${label.toLowerCase()}`
            }
            className={cn(
              "inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-muted hover:bg-surface-2 hover:text-text",
              dictation.listening && "bg-danger-soft text-danger",
            )}
          >
            {dictation.listening ? <MicOff className="size-3.5" /> : <Mic className="size-3.5" />}
            {dictation.listening ? "Listening…" : "Dictate"}
          </button>
        ) : null}
      </div>
      <Textarea
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={hint}
        aria-describedby={dictation.error ? `${id}-error` : undefined}
        className="min-h-24"
        maxLength={id.endsWith("thoughts") ? 20000 : 10000}
      />
      {dictation.error ? (
        <p id={`${id}-error`} role="alert" className="text-xs text-danger">
          {dictation.error}
        </p>
      ) : null}
    </div>
  );
}

function PriorityPicker({
  chosen,
  onChange,
  isToday,
}: {
  chosen: S["TaskOut"][];
  onChange: (tasks: S["TaskOut"][]) => void;
  isToday: boolean;
}) {
  const open = useTasks({ status: ["todo", "in_progress", "blocked", "backlog"], order: "priority", limit: 200 });
  const options = (open.data?.items ?? []).filter((t) => !chosen.some((c) => c.id === t.id));
  const move = (i: number, d: -1 | 1) => {
    const next = [...chosen];
    [next[i], next[i + d]] = [next[i + d]!, next[i]!];
    onChange(next);
  };
  return (
    <Card>
      <CardHeader
        title={isToday ? "Tomorrow's priorities" : "Next day's priorities"}
        description="Up to three tasks. They show on tomorrow's dashboard."
      />
      <CardBody className="space-y-3">
        {chosen.length ? (
          <ol className="space-y-1.5">
            {chosen.map((t, i) => (
              <li key={t.id} className="flex items-center gap-2 rounded-md border border-border px-2 py-1.5 text-sm">
                <span className="w-4 text-xs text-muted tabular-nums">{i + 1}</span>
                <span className={cn("min-w-0 flex-1 truncate", t.status === "completed" && "text-muted line-through")}>
                  {t.title}
                </span>
                {t.kind === "bug" ? <Badge tone="danger">Bug</Badge> : null}
                <button
                  type="button"
                  aria-label={`Move ${t.title} up`}
                  disabled={i === 0}
                  onClick={() => move(i, -1)}
                  className="rounded p-1 text-muted hover:bg-surface-2 disabled:opacity-30"
                >
                  <ArrowUp className="size-3.5" />
                </button>
                <button
                  type="button"
                  aria-label={`Move ${t.title} down`}
                  disabled={i === chosen.length - 1}
                  onClick={() => move(i, 1)}
                  className="rounded p-1 text-muted hover:bg-surface-2 disabled:opacity-30"
                >
                  <ArrowDown className="size-3.5" />
                </button>
                <button
                  type="button"
                  aria-label={`Remove ${t.title}`}
                  onClick={() => onChange(chosen.filter((c) => c.id !== t.id))}
                  className="rounded p-1 text-muted hover:bg-surface-2 hover:text-danger"
                >
                  <X className="size-3.5" />
                </button>
              </li>
            ))}
          </ol>
        ) : null}
        {chosen.length < MAX_PRIORITIES ? (
          <Select
            aria-label="Add a priority"
            value=""
            onChange={(e) => {
              const t = options.find((o) => o.id === e.target.value);
              if (t) onChange([...chosen, t]);
            }}
          >
            <option value="">{open.isLoading ? "Loading tasks…" : "Add a priority from your tasks…"}</option>
            {options.map((t) => (
              <option key={t.id} value={t.id}>
                {t.title}
              </option>
            ))}
          </Select>
        ) : (
          <p className="text-xs text-muted">Three is plenty. Remove one to pick another.</p>
        )}
      </CardBody>
    </Card>
  );
}

function TodaysPriorities({ tasks, isToday }: { tasks: S["TaskOut"][]; isToday: boolean }) {
  const { complete, dialog } = useCompleteTask();
  if (!tasks.length) return null;
  return (
    <Card>
      <CardHeader
        title={isToday ? "Today's priorities" : "This day's priorities"}
        description="Picked the evening before"
      />
      <CardBody>
        <ul className="space-y-2">
          {tasks.map((t) => (
            <li key={t.id} className="flex items-center gap-2 text-sm">
              <TaskCheckbox task={t} onComplete={(id) => complete(id)} />
              <span className={cn("min-w-0 truncate", t.status === "completed" && "text-muted line-through")}>
                {t.title}
              </span>
            </li>
          ))}
        </ul>
        {dialog}
      </CardBody>
    </Card>
  );
}

function DaySummary({ summary: s, isToday }: { summary: S["DaySummary"]; isToday: boolean }) {
  return (
    <Card>
      <CardHeader
        title={isToday ? "Today so far" : "That day"}
        description="From your tasks, focus sessions, habits and training"
      />
      <CardBody className="space-y-3 text-sm">
        <SummaryRow label="Focus">{minutesLabel(s.focus_minutes)}</SummaryRow>
        {s.workouts.length || s.run_km ? (
          <SummaryRow label="Training">
            {[s.workouts.join(", "), s.run_km ? `${Number(s.run_km.toFixed(2))} km run` : null]
              .filter(Boolean)
              .join(" · ")}
          </SummaryRow>
        ) : null}
        <SummaryRow label="Habits">
          {s.habits_total != null ? `${s.habits_done.length} of ${s.habits_total}` : s.habits_done.length}
        </SummaryRow>
        {s.habits_done.length ? <p className="text-xs text-muted">{s.habits_done.join(", ")}</p> : null}
        <div>
          <SummaryRow label="Tasks done">{s.tasks_completed.length}</SummaryRow>
          {s.tasks_completed.length ? (
            <ul className="mt-1.5 space-y-1">
              {s.tasks_completed.map((t) => (
                <li key={t.id} className="flex items-center gap-1.5 text-xs text-muted">
                  <Star className="size-3 shrink-0" aria-hidden />
                  <span className="truncate">{t.title}</span>
                  {t.kind === "bug" ? <Badge tone="danger">Bug</Badge> : null}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      </CardBody>
    </Card>
  );
}

function SummaryRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <p className="flex items-center justify-between gap-2">
      <span className="text-muted">{label}</span>
      <span className="font-medium tabular-nums">{children}</span>
    </p>
  );
}
