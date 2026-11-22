"use client";

import { Bell, ChartColumn, Coffee, Pause, Play, Square, Timer, Trash2 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState, useSyncExternalStore, type ReactNode } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import { ProgressBar } from "@/components/ui/progress";
import { TopicSelect } from "@/features/learning/topic-select";
import { useSettings, useTimezone } from "@/features/me/api";
import { useTasks } from "@/features/tasks/api";
import { errorMessage } from "@/lib/api/client";
import { fmtDate, fmtTime } from "@/lib/time";
import { cn, minutesLabel } from "@/lib/utils";

import { askForNotifications, notificationsAllowed, notificationsSupported } from "./alerts";
import { useCurrentFocus, useFocusHistory, useFocusMutations, useFocusSummary } from "./api";
import { ReflectionDialog } from "./reflection";
import { clock, pomodoroConfig, timerView, type FocusMode, type FocusSession } from "./timer";
import { useNow } from "./use-now";

const MODES: { value: FocusMode; label: string; hint: string }[] = [
  { value: "pomodoro", label: "Pomodoro", hint: "Rounds with breaks" },
  { value: "countdown", label: "Countdown", hint: "A fixed length" },
  { value: "stopwatch", label: "Stopwatch", hint: "Open-ended" },
];

export function FocusView() {
  const current = useCurrentFocus();
  return (
    <div className="space-y-6">
      <PageHeader
        title="Deep Work"
        description="Focus on one thing at a time. Breaks and pauses never count as focused time."
        actions={
          <>
            <NotificationsButton />
            <Link
              href="/focus/insights"
              className="inline-flex h-8 items-center gap-2 rounded-md border border-border bg-surface px-3 text-sm hover:bg-surface-2"
            >
              <ChartColumn className="size-4" aria-hidden /> Insights
            </Link>
          </>
        }
      />
      {current.error ? <ErrorNote message={errorMessage(current.error)} /> : null}
      {current.isLoading ? (
        <Skeleton className="h-72" />
      ) : current.data ? (
        <RunningTimer session={current.data} />
      ) : (
        <StartTimer />
      )}
      <div className="grid gap-6 lg:grid-cols-[1fr_2fr]">
        <Today running={current.data ?? null} />
        <History />
      </div>
    </div>
  );
}

const noSubscribe = () => () => undefined;

function NotificationsButton() {
  // Browser-only state; the server snapshot hides the button so hydration matches.
  const askable = useSyncExternalStore(
    noSubscribe,
    () => notificationsSupported() && !notificationsAllowed(),
    () => false,
  );
  const [asked, setAsked] = useState(false);
  if (!askable || asked) return null;
  return (
    <Button
      variant="secondary"
      size="sm"
      onClick={async () => {
        await askForNotifications();
        setAsked(true);
      }}
      title="Get a notification when a round or break ends, even in another tab"
    >
      <Bell className="size-4" aria-hidden />
      Enable alerts
    </Button>
  );
}

function StartTimer() {
  const params = useSearchParams();
  const { data: settings } = useSettings();
  const tasks = useTasks({ status: ["todo", "in_progress"], order: "priority", limit: 100 });
  const m = useFocusMutations();
  const [mode, setMode] = useState<FocusMode>("pomodoro");
  const [minutes, setMinutes] = useState(45);
  const [taskId, setTaskId] = useState(params.get("task") ?? "");
  // Ad-hoc study of a topic, only without a task (a task carries its own topic).
  const [topicId, setTopicId] = useState(params.get("topic") ?? "");
  const work = pomodoroConfig(settings).work;

  const start = () =>
    m.start.mutate(
      {
        mode,
        task_id: taskId || null,
        topic_id: taskId ? null : topicId || null,
        target_minutes: mode === "countdown" ? minutes : null,
      },
      { onError: (e) => toast.error(errorMessage(e)) },
    );

  return (
    <Card>
      <CardBody className="space-y-5">
        <fieldset>
          <legend className="mb-2 text-sm font-medium">Mode</legend>
          <div className="grid gap-2 sm:grid-cols-3">
            {MODES.map((o) => (
              <label
                key={o.value}
                className={cn(
                  "flex cursor-pointer flex-col rounded-md border px-3 py-2.5 text-sm transition-colors",
                  "has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring/40",
                  mode === o.value ? "border-accent bg-accent-soft" : "border-border hover:bg-surface-2",
                )}
              >
                <input
                  type="radio"
                  name="focus-mode"
                  value={o.value}
                  checked={mode === o.value}
                  onChange={() => setMode(o.value)}
                  className="sr-only"
                />
                <span className="font-medium">{o.label}</span>
                <span className="text-xs text-muted">{o.value === "pomodoro" ? `${work}-minute rounds` : o.hint}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <div className="flex flex-wrap items-end gap-4">
          <Field id="focus-task" label="Working on" className="min-w-0 flex-1 sm:min-w-64">
            <Select id="focus-task" value={taskId} onChange={(e) => setTaskId(e.target.value)}>
              <option value="">Nothing specific</option>
              {tasks.data?.items.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.title}
                </option>
              ))}
            </Select>
          </Field>
          {!taskId ? (
            <Field id="focus-topic" label="Studying" className="min-w-0 flex-1 sm:min-w-56">
              <TopicSelect id="focus-topic" value={topicId} onChange={setTopicId} emptyLabel="No topic" />
            </Field>
          ) : null}
          {mode === "countdown" ? (
            <Field id="focus-minutes" label="Minutes" className="w-28">
              <Input
                id="focus-minutes"
                type="number"
                min={1}
                max={720}
                value={minutes}
                onChange={(e) => setMinutes(Math.max(1, Number(e.target.value) || 1))}
              />
            </Field>
          ) : null}
          <Button onClick={start} loading={m.start.isPending}>
            <Play className="size-4" aria-hidden />
            Start focusing
          </Button>
        </div>
        <p className="text-xs text-muted">
          If the task has a planned block on your calendar right now, the timer uses that session instead of making a
          new one.
        </p>
      </CardBody>
    </Card>
  );
}

function RunningTimer({ session }: { session: FocusSession }) {
  const { data: settings } = useSettings();
  const now = useNow(true);
  const m = useFocusMutations();
  const [reflecting, setReflecting] = useState(false);
  const view = timerView(session, now, pomodoroConfig(settings));
  const paused = !!session.paused_at;
  const pomodoro = session.mode === "pomodoro";
  const onError = (e: unknown) => toast.error(errorMessage(e));

  return (
    <Card>
      <CardBody className="flex flex-col items-center gap-5 py-8 text-center">
        <div className="flex flex-wrap items-center justify-center gap-2 text-sm text-muted">
          <Badge tone={paused ? "neutral" : "accent"}>{view.label}</Badge>
          <span>{session.task?.title ?? session.topic?.title ?? "Free focus"}</span>
          {session.topic && session.task ? <span>· {session.topic.title}</span> : null}
          {session.goal ? <span>· {session.goal.title}</span> : null}
        </div>
        <p
          className={cn(
            "font-display text-6xl font-medium tracking-tight tabular-nums sm:text-7xl",
            view.phase === "overtime" && "text-warning",
            (view.phase === "break" || view.phase === "paused") && "text-muted",
          )}
          role="timer"
          aria-live="off"
          aria-label={`${view.label}: ${clock(view.seconds)}`}
        >
          {view.phase === "overtime" ? "+" : ""}
          {clock(view.seconds)}
        </p>
        {view.progress !== null ? (
          <ProgressBar
            value={view.progress}
            label={`${view.label} progress`}
            className="max-w-md"
            tone={view.phase === "overtime" ? "warning" : "accent"}
          />
        ) : null}
        <p className="text-sm text-muted">
          {minutesLabel(Math.floor(view.focused / 60))} focused
          {pomodoro ? ` · ${session.cycles} round${session.cycles === 1 ? "" : "s"} done` : ""}
        </p>
        <div className="flex flex-wrap justify-center gap-2">
          {paused ? (
            <Button onClick={() => m.resume.mutate(session.id, { onError })} loading={m.resume.isPending}>
              <Play className="size-4" aria-hidden />
              {pomodoro ? "Start next round" : "Resume"}
            </Button>
          ) : (
            <Button
              variant="secondary"
              onClick={() => m.pause.mutate(session.id, { onError })}
              loading={m.pause.isPending}
            >
              {pomodoro ? <Coffee className="size-4" aria-hidden /> : <Pause className="size-4" aria-hidden />}
              {pomodoro ? "Take a break" : "Pause"}
            </Button>
          )}
          <Button variant={paused ? "secondary" : "primary"} onClick={() => setReflecting(true)}>
            <Square className="size-4" aria-hidden />
            Stop and reflect
          </Button>
          <Button
            variant="ghost"
            onClick={() => m.discard.mutate(session.id, { onError })}
            loading={m.discard.isPending}
            aria-label="Discard this session"
          >
            <Trash2 className="size-4" aria-hidden />
            Discard
          </Button>
        </div>
      </CardBody>
      <ReflectionDialog
        open={reflecting}
        onOpenChange={setReflecting}
        focusedMinutes={Math.round(view.focused / 60)}
        onSubmit={(body) =>
          m.stop.mutateAsync(
            { id: session.id, ...body },
            {
              onSuccess: (s) => {
                toast.success(`Logged ${minutesLabel(s.actual_minutes ?? 0)} of focus`);
                setReflecting(false);
              },
              onError,
            },
          )
        }
        pending={m.stop.isPending}
      />
    </Card>
  );
}

function Today({ running }: { running: FocusSession | null }) {
  const { data, isLoading } = useFocusSummary();
  const now = useNow(!!running, 30_000);
  if (isLoading || !data) return <Skeleton className="h-56" />;
  // The running session isn't in the summary yet; add it so the numbers move.
  const live = running ? Math.floor(timerView(running, now, pomodoroConfig(null)).focused / 60) : 0;
  const today = data.today_minutes + live;
  const week = data.week_minutes + live;
  return (
    <Card>
      <CardHeader
        title="Today"
        description={`${data.sessions_today} finished session${data.sessions_today === 1 ? "" : "s"}`}
      />
      <CardBody className="space-y-5">
        <Target label="Focused today" minutes={today} target={data.daily_target_minutes} />
        <Target label="This week" minutes={week} target={data.weekly_target_minutes} />
        <div className="text-sm">
          <span className="text-muted">Average focus, last 7 days: </span>
          <span className="font-medium tabular-nums">
            {data.avg_focus_rating_7d !== null ? `${data.avg_focus_rating_7d} / 10` : "—"}
          </span>
        </div>
        {data.daily_target_minutes === null ? (
          <p className="text-xs text-muted">Set daily and weekly focus targets in Settings.</p>
        ) : null}
      </CardBody>
    </Card>
  );
}

function Target({ label, minutes, target }: { label: string; minutes: number; target: number | null }) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between text-sm">
        <span className="text-muted">{label}</span>
        <span className="font-medium tabular-nums">
          {minutesLabel(minutes)}
          {target ? <span className="text-muted"> / {minutesLabel(target)}</span> : null}
        </span>
      </div>
      {target ? (
        <ProgressBar
          value={minutes / target}
          label={`${label} against target`}
          tone={minutes >= target ? "success" : "accent"}
        />
      ) : null}
    </div>
  );
}

function History() {
  const tz = useTimezone();
  const { data, isLoading } = useFocusHistory();
  return (
    <Card>
      <CardHeader title="Recent sessions" description="Last 14 days" />
      <CardBody className="pt-2">
        {isLoading ? (
          <Skeleton className="h-40" />
        ) : !data?.length ? (
          <EmptyState
            icon={<Timer className="size-5" />}
            title="No sessions yet"
            description="Finished focus sessions and logged work show up here."
          />
        ) : (
          <ul className="divide-y divide-border">
            {data.map((s) => (
              <li key={s.id} className="flex items-start gap-3 py-2.5 text-sm">
                <div className="w-20 shrink-0 text-xs text-muted">
                  {s.actual_start_at ? (
                    <>
                      <div>{fmtDate(s.actual_start_at, tz)}</div>
                      <div>{fmtTime(s.actual_start_at, tz)}</div>
                    </>
                  ) : null}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">{s.task?.title ?? s.topic?.title ?? "Free focus"}</p>
                  {s.work_done ? <p className="line-clamp-2 text-xs text-muted">{s.work_done}</p> : null}
                  <Meta session={s} />
                </div>
                <span className="shrink-0 tabular-nums">{minutesLabel(s.actual_minutes ?? 0)}</span>
              </li>
            ))}
          </ul>
        )}
      </CardBody>
    </Card>
  );
}

function Meta({ session: s }: { session: FocusSession }) {
  const bits: ReactNode[] = [];
  if (s.topic && s.task) bits.push(s.topic.title);
  if (s.focus_rating !== null && s.focus_rating !== undefined) bits.push(`Focus ${s.focus_rating}/10`);
  if (s.distractions) bits.push(`${s.distractions} distraction${s.distractions === 1 ? "" : "s"}`);
  if (s.status === "partial") bits.push("Partial");
  if (!bits.length) return null;
  return <p className="mt-0.5 text-xs text-muted">{bits.join(" · ")}</p>;
}
