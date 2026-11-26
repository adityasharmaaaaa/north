"use client";

import { TZDate } from "@date-fns/tz";
import {
  ArrowDown,
  ArrowUp,
  Brain,
  CalendarClock,
  CircleCheck,
  Clock,
  GraduationCap,
  Hourglass,
  Layers,
  ListChecks,
  NotebookPen,
  SlidersHorizontal,
  Target,
} from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";

import { useQuickAdd } from "@/components/shell/quick-add";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState, ErrorNote, Skeleton } from "@/components/ui/feedback";
import { ProgressBar } from "@/components/ui/progress";
import { SpendingSummary } from "@/features/finance/finance-panel";
import { FitnessSummary } from "@/features/fitness/fitness-panel";
import { GoalCard } from "@/features/goals/goal-bits";
import { HabitLine } from "@/features/habits/habit-check";
import { BriefingCard } from "@/features/insights/briefing-card";
import { QuickCapture } from "@/features/notes/quick-capture";
import { ProjectDot } from "@/features/projects/project-bits";
import { PendingPlanBanner } from "@/features/planner/pending-plan";
import { useCompleteTask } from "@/features/tasks/complete";
import { SessionLine } from "@/features/tasks/session-list";
import { TaskRow } from "@/features/tasks/task-row";
import { TaskSheet } from "@/features/tasks/task-sheet";
import { errorMessage, type S } from "@/lib/api/client";
import { fmtTime, greeting } from "@/lib/time";
import { cn, minutesLabel } from "@/lib/utils";

import { useSaveLayout, useToday } from "./api";
import { moveWidget, visibleWidgets, WIDGET_META, type WidgetId } from "./widgets";

export function Dashboard() {
  const { data, isLoading, error } = useToday();
  const [taskId, setTaskId] = useState<string | null>(null);
  const [customizing, setCustomizing] = useState(false);
  const add = useQuickAdd();
  const { complete, dialog } = useCompleteTask();

  if (error) return <ErrorNote message={errorMessage(error)} />;
  if (isLoading || !data) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-72" />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Skeleton className="h-28" />
          <Skeleton className="h-28" />
          <Skeleton className="h-28" />
        </div>
        <Skeleton className="h-64" />
      </div>
    );
  }

  const hour = new TZDate(new Date(data.now), data.timezone).getHours();
  const onComplete = (id: string) => complete(id);
  const panels: Record<WidgetId, ReactNode> = {
    briefing: <BriefingCard />,
    progress: <ProgressStat today={data} />,
    free_time: (
      <Stat
        icon={<Hourglass className="size-4" />}
        label="Free time left today"
        value={minutesLabel(data.free_minutes_left)}
        hint="Availability minus busy time"
      />
    ),
    focus: (
      <Stat
        icon={<Clock className="size-4" />}
        label="Focused today"
        value={minutesLabel(data.focused_minutes)}
        hint={
          data.daily_focus_target_minutes
            ? `Target ${minutesLabel(data.daily_focus_target_minutes)} · ${minutesLabel(data.planned_minutes)} planned`
            : `${minutesLabel(data.planned_minutes)} planned in work blocks`
        }
      >
        {data.daily_focus_target_minutes ? (
          <ProgressBar
            value={data.focused_minutes / data.daily_focus_target_minutes}
            label="Focused today against target"
            className="mt-2"
            tone={data.focused_minutes >= data.daily_focus_target_minutes ? "success" : "accent"}
          />
        ) : null}
      </Stat>
    ),
    learning: (
      <Link
        href="/learning/insights"
        className="block h-full rounded-lg focus-visible:outline-2 focus-visible:outline-ring"
      >
        <Stat
          icon={<GraduationCap className="size-4" />}
          label="Learning this week"
          value={minutesLabel(data.learning_week_minutes ?? 0)}
          hint="Study sessions on a topic"
        />
      </Link>
    ),
    agenda: <Agenda today={data} onOpenTask={setTaskId} />,
    needs_review: data.needs_review.length ? (
      <Panel title="Sessions to review" description="These blocks have ended. How did they go?">
        <ul className="divide-y divide-border">
          {data.needs_review.map((s) => (
            <SessionLine key={s.id} session={s} title={s.task?.title} />
          ))}
        </ul>
      </Panel>
    ) : null,
    overdue: data.overdue.length ? (
      <Panel
        title="Overdue"
        description={`${data.overdue.length} task${data.overdue.length === 1 ? "" : "s"} past due`}
        flush
      >
        <ul className="divide-y divide-border">
          {data.overdue.map((t) => (
            <TaskRow key={t.id} task={t} onOpen={setTaskId} onComplete={onComplete} />
          ))}
        </ul>
      </Panel>
    ) : null,
    upcoming: (
      <Panel title="Upcoming deadlines" description="Next 7 days" flush>
        {data.upcoming.length ? (
          <ul className="divide-y divide-border">
            {data.upcoming.map((t) => (
              <TaskRow key={t.id} task={t} onOpen={setTaskId} onComplete={onComplete} />
            ))}
          </ul>
        ) : (
          <p className="px-4 pb-4 text-xs text-muted">Nothing due this week.</p>
        )}
      </Panel>
    ),
    habits: <HabitsPanel habits={data.habits} />,
    projects: <ProjectsPanel projects={data.projects ?? []} />,
    fitness: (
      <Panel
        title="Fitness today"
        action={
          <Link href="/fitness" className="text-xs text-accent hover:underline">
            Open fitness
          </Link>
        }
      >
        <FitnessSummary today={data.fitness} />
      </Panel>
    ),
    finance: (
      <Panel
        title="Spending this month"
        action={
          <Link href="/finance" className="text-xs text-accent hover:underline">
            Open finance
          </Link>
        }
      >
        <SpendingSummary today={data.finance} />
      </Panel>
    ),
    journal: <JournalPanel journal={data.journal} onOpenTask={setTaskId} onComplete={onComplete} />,
    notes: (
      <Panel
        title="Quick capture"
        action={
          <Link href="/notes" className="text-xs text-accent hover:underline">
            All notes
          </Link>
        }
      >
        <QuickCapture recent={data.recent_notes ?? []} />
      </Panel>
    ),
    review: <ReviewPanel review={data.review} />,
    goals: (
      <Panel
        title="Active goals"
        action={
          <Link href="/goals" className="text-xs text-accent hover:underline">
            All goals
          </Link>
        }
      >
        {data.active_goals.length ? (
          <div className="grid gap-2">
            {data.active_goals.slice(0, 6).map((g) => (
              <GoalCard key={g.id} goal={g} />
            ))}
          </div>
        ) : (
          <EmptyState
            icon={<Target className="size-5" />}
            title="No active goals"
            action={
              <Button size="sm" onClick={() => add.goal()}>
                Create a goal
              </Button>
            }
          />
        )}
      </Panel>
    ),
  };

  const heroes = visibleWidgets(data.layout, "hero");
  const stats = visibleWidgets(data.layout, "stat");
  const lists = visibleWidgets(data.layout, "panel").filter((id) => panels[id]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-border/60 pb-4">
        <div>
          <h1 className="font-display text-3xl font-medium tracking-tight sm:text-[2.1rem]">
            {greeting(hour)}
            {data.display_name ? `, ${data.display_name}` : ""}
          </h1>
          <p className="mt-1 text-sm text-muted">Here is what today looks like.</p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" size="sm" onClick={() => add.task()}>
            New task
          </Button>
          <Button variant="secondary" size="sm" onClick={() => add.event()}>
            New event
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setCustomizing(true)} aria-label="Customize dashboard">
            <SlidersHorizontal className="size-4" />
            <span className="hidden sm:inline">Customize</span>
          </Button>
        </div>
      </div>

      {data.pending_plan ? <PendingPlanBanner plan={data.pending_plan} /> : null}

      {heroes.map((id) => (
        <div key={id} className="min-w-0">
          {panels[id]}
        </div>
      ))}

      {stats.length ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {stats.map((id) => (
            <div key={id} className="min-w-0">
              {panels[id]}
            </div>
          ))}
        </div>
      ) : null}

      <div className="grid items-start gap-4 lg:grid-cols-2">
        {lists.map((id) => (
          <div key={id} className="min-w-0">
            {panels[id]}
          </div>
        ))}
      </div>

      <TaskSheet taskId={taskId} onClose={() => setTaskId(null)} onOpen={setTaskId} />
      <CustomizeDialog open={customizing} onOpenChange={setCustomizing} layout={data.layout} />
      {dialog}
    </div>
  );
}

const MOODS = ["Awful", "Low", "Okay", "Good", "Great"];

/** "Journal": today's priorities (picked last night) and a nudge to write tonight's entry. */
function JournalPanel({
  journal: j,
  onOpenTask,
  onComplete,
}: {
  journal: S["JournalToday"];
  onOpenTask: (id: string) => void;
  onComplete: (id: string) => void;
}) {
  return (
    <Panel
      title="Journal"
      description={
        [j.streak ? `${j.streak}-day streak` : null, j.written && j.mood ? `Mood: ${MOODS[j.mood - 1]}` : null]
          .filter(Boolean)
          .join(" · ") || undefined
      }
      action={
        <Link href="/journal" className="text-xs text-accent hover:underline">
          All entries
        </Link>
      }
      flush
    >
      {j.priorities.length ? (
        <>
          <p className="px-4 pb-1 text-xs font-medium text-muted">Today&apos;s priorities</p>
          <ul className="divide-y divide-border">
            {j.priorities.map((t) => (
              <TaskRow key={t.id} task={t} onOpen={onOpenTask} onComplete={onComplete} />
            ))}
          </ul>
        </>
      ) : null}
      <div className="px-4 pt-2 pb-3">
        <Link
          href={`/journal/${j.date}`}
          className={cn(
            "inline-flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs",
            j.written
              ? "border border-border text-text hover:bg-surface-2"
              : "bg-accent text-accent-fg shadow-sm hover:opacity-90",
          )}
        >
          <NotebookPen className="size-3.5" aria-hidden />
          {j.written ? "Open today's entry" : "Write today's entry"}
        </Link>
      </div>
    </Panel>
  );
}

/** "Active projects": progress, open bugs and this week's hours; hidden when there are none. */
function ProjectsPanel({ projects }: { projects: S["ProjectOut"][] }) {
  if (!projects.length) return null;
  return (
    <Panel
      title="Active projects"
      action={
        <Link href="/projects" className="text-xs text-accent hover:underline">
          All projects
        </Link>
      }
    >
      <ul className="space-y-3">
        {projects.slice(0, 5).map((p) => (
          <li key={p.id}>
            <Link href={`/projects/${p.id}`} className="block rounded-md hover:bg-surface-2/60">
              <div className="mb-1 flex items-center justify-between gap-2 text-sm">
                <span className="flex min-w-0 items-center gap-2">
                  <ProjectDot color={p.color} />
                  <span className="truncate">{p.name}</span>
                </span>
                <span className="shrink-0 text-xs text-muted tabular-nums">
                  {p.open_bugs ? `${p.open_bugs} ${p.open_bugs === 1 ? "bug" : "bugs"} · ` : ""}
                  {minutesLabel(p.minutes_this_week)} this week
                </span>
              </div>
              <ProgressBar value={p.progress} label={`${p.name} progress`} />
            </Link>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

/** "Habits today": the habits on today's list, ticked off in place. */
function HabitsPanel({ habits: h }: { habits: S["HabitsToday"] }) {
  return (
    <Panel
      title="Habits today"
      description={h.total ? `${h.done} of ${h.total} done` : undefined}
      action={
        <Link href="/habits" className="text-xs text-accent hover:underline">
          All habits
        </Link>
      }
    >
      {h.total ? (
        <>
          <ProgressBar
            value={h.done / h.total}
            label="Habits done today"
            tone={h.done === h.total ? "success" : "accent"}
            className="mb-1"
          />
          <ul className="divide-y divide-border">
            {h.habits.map((habit) => (
              <HabitLine key={habit.id} habit={habit} today={h.date} />
            ))}
          </ul>
        </>
      ) : (
        <EmptyState
          icon={<ListChecks className="size-5" />}
          title="No habits for today"
          action={
            <Link href="/habits" className="text-xs text-accent hover:underline">
              Set up habits
            </Link>
          }
        />
      )}
    </Panel>
  );
}

/** Spaced repetition due today; hidden when there is nothing to review. */
function ReviewPanel({ review: r }: { review: S["ReviewSummary"] }) {
  if (!r.cards_due && !r.revisions_due.length && !r.weak_topics.length) return null;
  return (
    <Panel
      title="Review today"
      description={
        [
          r.cards_due ? `${r.cards_due} card${r.cards_due === 1 ? "" : "s"}` : null,
          r.revisions_due.length
            ? `${r.revisions_due.length} topic revision${r.revisions_due.length === 1 ? "" : "s"}`
            : null,
        ]
          .filter(Boolean)
          .join(" · ") || "Nothing due"
      }
      action={
        <Link href="/learning/review" className="text-xs text-accent hover:underline">
          Open review
        </Link>
      }
    >
      <div className="space-y-3">
        {r.cards_due ? (
          <Link
            href="/learning/review?mode=cards"
            className="inline-flex h-8 items-center gap-1.5 rounded-md bg-accent px-2.5 text-xs text-accent-fg shadow-sm hover:opacity-90"
          >
            <Layers className="size-3.5" aria-hidden /> Review {r.cards_due} card{r.cards_due === 1 ? "" : "s"}
          </Link>
        ) : null}
        {r.revisions_due.length ? (
          <ul className="space-y-1 text-sm">
            {r.revisions_due.slice(0, 5).map((v) => (
              <li key={v.id} className="flex items-center gap-2">
                <Brain className="size-3.5 shrink-0 text-muted" aria-hidden />
                <span className="truncate">{v.topic.title}</span>
                <span className="ml-auto shrink-0 text-xs text-muted">{v.topic.subject_name}</span>
              </li>
            ))}
          </ul>
        ) : null}
        {r.weak_topics.length ? (
          <p className="text-xs text-muted">
            Weak:{" "}
            {r.weak_topics
              .slice(0, 3)
              .map((w) => w.topic.title)
              .join(", ")}
          </p>
        ) : null}
      </div>
    </Panel>
  );
}

function Panel({
  title,
  description,
  action,
  children,
  flush,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  children: ReactNode;
  flush?: boolean;
}) {
  return (
    <Card>
      <CardHeader title={title} description={description} action={action} />
      <CardBody className={flush ? "px-0 pb-1" : undefined}>{children}</CardBody>
    </Card>
  );
}

function Stat({
  icon,
  label,
  value,
  hint,
  children,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  hint?: string;
  children?: ReactNode;
}) {
  return (
    <Card className="h-full p-4">
      <div className="flex items-center justify-between gap-2 text-xs font-medium text-muted">
        {label}
        <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-accent-soft/75 text-accent">
          {icon}
        </span>
      </div>
      <p className="mt-2 font-display text-2xl font-medium tracking-tight tabular-nums">{value}</p>
      {children}
      {hint ? <p className="mt-1 text-xs text-muted">{hint}</p> : null}
    </Card>
  );
}

function ProgressStat({ today }: { today: S["TodayOut"] }) {
  const { completed, total } = today.progress;
  return (
    <Stat
      icon={<CircleCheck className="size-4" />}
      label="Today's tasks"
      value={total ? `${completed} / ${total}` : "—"}
      hint={total ? "Due or scheduled today" : "Nothing due or scheduled today"}
    >
      {total ? (
        <ProgressBar className="mt-2" value={completed / total} label="Tasks completed today" tone="success" />
      ) : null}
    </Stat>
  );
}

function Agenda({ today, onOpenTask }: { today: S["TodayOut"]; onOpenTask: (id: string) => void }) {
  const tz = today.timezone;
  const now = Date.parse(today.now);
  return (
    <Panel
      title="Today's agenda"
      action={
        <Link href="/calendar" className="text-xs font-medium text-accent hover:underline">
          Calendar
        </Link>
      }
    >
      {today.agenda.length ? (
        <ol className="space-y-1">
          {today.agenda.map((item) => {
            const past = item.end_at ? new Date(item.end_at).getTime() < now : false;
            const color =
              item.type === "work_block"
                ? "bg-success"
                : item.type === "due"
                  ? item.overdue
                    ? "bg-danger"
                    : "bg-warning"
                  : "bg-accent";
            return (
              <li key={item.id}>
                <button
                  disabled={!item.task_id}
                  onClick={() => item.task_id && onOpenTask(item.task_id)}
                  className={cn(
                    "flex w-full items-center gap-3 rounded-md px-2.5 py-2 text-left transition-colors enabled:cursor-pointer enabled:hover:bg-surface-2/80",
                    past && "opacity-55",
                  )}
                >
                  <span className="w-20 shrink-0 font-mono text-[11px] text-muted tabular-nums">
                    {item.all_day
                      ? "All day"
                      : item.type === "due"
                        ? `Due ${fmtTime(item.start_at!, tz)}`
                        : `${fmtTime(item.start_at!, tz)}–${fmtTime(item.end_at!, tz)}`}
                  </span>
                  <span className={cn("h-8 w-1 shrink-0 rounded-full", color)} aria-hidden />
                  <span className="min-w-0 flex-1">
                    <span
                      className={cn(
                        "block truncate text-sm font-medium",
                        item.task_status === "completed" && "font-normal text-muted line-through",
                      )}
                    >
                      {item.title}
                    </span>
                    <span className="block truncate text-xs text-muted">
                      {item.type === "work_block"
                        ? `Work block${item.goal ? ` · ${item.goal.title}` : ""}`
                        : item.type === "due"
                          ? "Deadline"
                          : item.location || (item.flexibility === "fixed" ? "Fixed" : "Flexible")}
                      {item.needs_review ? " · needs review" : ""}
                    </span>
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      ) : (
        <EmptyState
          icon={<CalendarClock className="size-5" />}
          title="A clear day"
          description="Nothing on the calendar today. Drag a task onto the calendar to plan a work block."
        />
      )}
    </Panel>
  );
}

function CustomizeDialog({
  open,
  onOpenChange,
  layout,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  layout: S["Layout-Output"];
}) {
  const [widgets, setWidgets] = useState(layout.widgets);
  const save = useSaveLayout();
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        if (o) setWidgets(layout.widgets);
        onOpenChange(o);
      }}
      title="Customize dashboard"
      description="Choose which widgets appear, and in what order."
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button
            loading={save.isPending}
            onClick={async () => {
              await save.mutateAsync({ widgets });
              onOpenChange(false);
            }}
          >
            Save layout
          </Button>
        </>
      }
    >
      <ul className="divide-y divide-border">
        {widgets.map((w, i) => (
          <li key={w.id} className="flex items-center gap-3 py-2">
            <input
              id={`w-${w.id}`}
              type="checkbox"
              checked={w.visible}
              onChange={() => setWidgets(widgets.map((x) => (x.id === w.id ? { ...x, visible: !x.visible } : x)))}
            />
            <label htmlFor={`w-${w.id}`} className="flex-1 text-sm">
              {WIDGET_META[w.id].label}
            </label>
            <Button
              size="sm"
              variant="ghost"
              aria-label={`Move ${WIDGET_META[w.id].label} up`}
              disabled={i === 0}
              onClick={() => setWidgets(moveWidget(widgets, i, -1))}
            >
              <ArrowUp className="size-3.5" />
            </Button>
            <Button
              size="sm"
              variant="ghost"
              aria-label={`Move ${WIDGET_META[w.id].label} down`}
              disabled={i === widgets.length - 1}
              onClick={() => setWidgets(moveWidget(widgets, i, 1))}
            >
              <ArrowDown className="size-3.5" />
            </Button>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}
