"use client";

import { format, parseISO } from "date-fns";
import {
  Archive,
  ArchiveRestore,
  ArrowDown,
  ArrowUp,
  Flame,
  ListChecks,
  MoreHorizontal,
  Pencil,
  Plus,
  Target,
  Trash2,
} from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { ProgressBar } from "@/components/ui/progress";
import { useTimezone } from "@/features/me/api";
import { errorMessage } from "@/lib/api/client";
import { localDate } from "@/lib/time";
import { cn } from "@/lib/utils";

import { useHabitMutations, useHabits, useSetLog, type Habit } from "./api";
import {
  adherenceLabel,
  canEdit,
  cellState,
  countsOf,
  gridWeeks,
  nextCount,
  scheduleLabel,
  streakLabel,
  type CellState,
} from "./grid";
import { HabitCheck, HabitLine, HabitUndo } from "./habit-check";
import { HabitFormDialog } from "./habit-form";

const WEEKS = 12;

export function HabitsView() {
  const tz = useTimezone();
  const today = localDate(tz);
  const [showArchived, setShowArchived] = useState(false);
  const { data, isLoading, error } = useHabits({ days: WEEKS * 7, includeArchived: showArchived });
  const [editing, setEditing] = useState<Habit | "new" | null>(null);

  const active = data?.filter((h) => !h.archived_at) ?? [];
  const archived = data?.filter((h) => h.archived_at) ?? [];
  const todays = active.filter((h) => h.on_today_list);
  const done = todays.filter((h) => h.done_today).length;

  return (
    <div>
      <PageHeader
        title="Habits"
        description="Tick-boxes, not calendar blocks. Anything that needs time belongs on the calendar."
        actions={
          <>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setShowArchived(!showArchived)}
              aria-pressed={showArchived}
            >
              <Archive className="size-3.5" aria-hidden />
              {showArchived ? "Hide archived" : "Show archived"}
            </Button>
            <Button size="sm" onClick={() => setEditing("new")}>
              <Plus className="size-3.5" aria-hidden /> New habit
            </Button>
          </>
        }
      />
      {error ? <ErrorNote message={errorMessage(error)} /> : null}
      {isLoading ? (
        <div className="space-y-4">
          <Skeleton className="h-32" />
          <Skeleton className="h-48" />
        </div>
      ) : data && !data.length ? (
        <EmptyState
          icon={<ListChecks className="size-5" />}
          title="No habits yet"
          description="Daily, a few times a week, or on set weekdays. Tick them off here or on the dashboard."
          action={
            <Button size="sm" onClick={() => setEditing("new")}>
              Add a habit
            </Button>
          }
        />
      ) : (
        <div className="space-y-6">
          {todays.length ? (
            <Card>
              <CardHeader title="Today" description={`${done} of ${todays.length} done`} />
              <CardBody>
                <ProgressBar
                  value={done / todays.length}
                  label="Habits done today"
                  tone={done === todays.length ? "success" : "accent"}
                  className="mb-2"
                />
                <ul className="divide-y divide-border">
                  {todays.map((h) => (
                    <HabitLine key={h.id} habit={h} today={today} />
                  ))}
                </ul>
              </CardBody>
            </Card>
          ) : null}

          <section aria-labelledby="all-habits" className="space-y-3">
            <h2 id="all-habits" className="text-sm font-medium text-muted">
              Last {WEEKS} weeks
            </h2>
            {active.map((h, i) => (
              <HabitCard
                key={h.id}
                habit={h}
                today={today}
                prev={active[i - 1]}
                next={active[i + 1]}
                onEdit={() => setEditing(h)}
              />
            ))}
            <Legend />
          </section>

          {showArchived && archived.length ? (
            <section aria-labelledby="archived-habits" className="space-y-3">
              <h2 id="archived-habits" className="text-sm font-medium text-muted">
                Archived
              </h2>
              {archived.map((h) => (
                <HabitCard key={h.id} habit={h} today={today} onEdit={() => setEditing(h)} />
              ))}
            </section>
          ) : null}
        </div>
      )}
      <HabitFormDialog
        open={editing !== null}
        onOpenChange={(o) => !o && setEditing(null)}
        habit={editing && editing !== "new" ? editing : undefined}
      />
    </div>
  );
}

function HabitCard({
  habit: h,
  today,
  prev,
  next,
  onEdit,
}: {
  habit: Habit;
  today: string;
  prev?: Habit;
  next?: Habit;
  onEdit: () => void;
}) {
  const { update, move, remove } = useHabitMutations();
  const isArchived = !!h.archived_at;
  return (
    <Card className={cn("p-4", isArchived && "opacity-70")}>
      <div className="flex flex-wrap items-start gap-3">
        {!isArchived ? <HabitCheck habit={h} today={today} /> : null}
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-sm font-medium">{h.name}</h3>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
            {scheduleLabel(h)}
            {h.goal ? (
              <Badge tone="accent" title="Counts toward this goal's health">
                <Target className="size-3" aria-hidden />
                {h.goal.title}
              </Badge>
            ) : null}
          </p>
        </div>
        <dl className="flex shrink-0 gap-4 text-right text-xs">
          <Stat label="Streak">
            <span className="inline-flex items-center gap-1">
              {h.streak ? <Flame className="size-3.5 text-warning" aria-hidden /> : null}
              {streakLabel(h)}
            </span>
          </Stat>
          <Stat label="30 days">{adherenceLabel(h.adherence_30)}</Stat>
          <Stat label="90 days">{adherenceLabel(h.adherence_90)}</Stat>
        </dl>
        {!isArchived ? <HabitUndo habit={h} today={today} /> : null}
        <Menu>
          <MenuTrigger asChild>
            <Button variant="ghost" size="icon" aria-label={`More for ${h.name}`} className="-mt-1 -mr-2">
              <MoreHorizontal className="size-4" />
            </Button>
          </MenuTrigger>
          <MenuContent>
            <MenuItem icon={<Pencil className="size-3.5" />} onSelect={onEdit}>
              Edit
            </MenuItem>
            {prev ? (
              <MenuItem
                icon={<ArrowUp className="size-3.5" />}
                onSelect={() => move.mutate({ id: h.id, before_id: prev.id })}
              >
                Move up
              </MenuItem>
            ) : null}
            {next ? (
              <MenuItem
                icon={<ArrowDown className="size-3.5" />}
                onSelect={() => move.mutate({ id: h.id, after_id: next.id })}
              >
                Move down
              </MenuItem>
            ) : null}
            <MenuItem
              icon={isArchived ? <ArchiveRestore className="size-3.5" /> : <Archive className="size-3.5" />}
              onSelect={() => update.mutate({ id: h.id, archived: !isArchived })}
            >
              {isArchived ? "Unarchive" : "Archive"}
            </MenuItem>
            <MenuSeparator />
            <MenuItem
              danger
              icon={<Trash2 className="size-3.5" />}
              onSelect={() => {
                if (window.confirm(`Delete “${h.name}” and its history? Archive it to keep the history.`))
                  remove.mutate(h.id);
              }}
            >
              Delete
            </MenuItem>
          </MenuContent>
        </Menu>
      </div>
      <HabitGrid habit={h} today={today} />
    </Card>
  );
}

function Stat({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-muted">{label}</dt>
      <dd className="mt-0.5 font-medium tabular-nums">{children}</dd>
    </div>
  );
}

const CELL: Record<CellState, string> = {
  done: "bg-success",
  partial: "bg-success-soft ring-1 ring-success/50 ring-inset",
  missed: "bg-danger-soft",
  rest: "bg-surface-2",
  before: "bg-surface-2 opacity-40",
};

const STATE_LABEL: Record<CellState, string> = {
  done: "done",
  partial: "partly done",
  missed: "missed",
  rest: "not done",
  before: "before the habit started",
};

/** Mon–Sun rows × week columns. The last 7 days are buttons that cycle the count. */
export function HabitGrid({ habit: h, today, weeks = WEEKS }: { habit: Habit; today: string; weeks?: number }) {
  const setLog = useSetLog();
  const counts = countsOf(h);
  const editable = !h.archived_at;
  return (
    <div className="mt-3 overflow-x-auto">
      <div className="flex w-max gap-[3px]" role="group" aria-label={`${h.name}, last ${weeks} weeks`}>
        {gridWeeks(today, weeks).map((week) => (
          <div key={week[0] ?? "w"} className="flex flex-col gap-[3px]">
            {week.map((day, i) => {
              if (!day) return <span key={i} className="size-3.5" aria-hidden />;
              const state = cellState(h, counts, day, today);
              const count = counts.get(day) ?? 0;
              const label = `${format(parseISO(day), "EEE d MMM")}: ${STATE_LABEL[state]}${
                h.target_count > 1 ? ` (${count} of ${h.target_count})` : ""
              }`;
              const cls = cn(
                "size-3.5 rounded-[3px]",
                CELL[state],
                day === today && "ring-2 ring-accent ring-offset-1 ring-offset-surface",
              );
              return editable && canEdit(day, today) ? (
                <button
                  key={day}
                  type="button"
                  title={label}
                  aria-label={label}
                  onClick={() => setLog.mutate({ id: h.id, day, count: nextCount(count, h.target_count), today })}
                  className={cn(
                    cls,
                    "hover:opacity-80 focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:outline-none",
                  )}
                />
              ) : (
                <span key={day} title={label} className={cls} />
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}

function Legend() {
  const items: [CellState, string][] = [
    ["done", "Done"],
    ["partial", "Partly"],
    ["missed", "Missed"],
    ["rest", "Off / open"],
  ];
  return (
    <p className="flex flex-wrap items-center gap-3 text-xs text-muted">
      {items.map(([s, label]) => (
        <span key={s} className="inline-flex items-center gap-1.5">
          <span className={cn("size-3 rounded-[3px]", CELL[s])} aria-hidden />
          {label}
        </span>
      ))}
      <span>· The last 7 days can be ticked from the grid.</span>
    </p>
  );
}
