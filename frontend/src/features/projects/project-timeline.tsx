"use client";

import { Bug, Circle, CircleCheck, Diamond } from "lucide-react";
import { useMemo } from "react";

import { ChartFigure } from "@/components/ui/chart";
import { EmptyState, Skeleton } from "@/components/ui/feedback";
import { useTimezone } from "@/features/me/api";
import { useTasks } from "@/features/tasks/api";
import { fmtDate, localDate } from "@/lib/time";
import { cn } from "@/lib/utils";

import type { ProjectDetail } from "./api";
import { buildTimeline, type PlacedItem, type TimelineItem } from "./timeline";

const dayLabel = (d: string, tz: string, pattern = "d MMM") => fmtDate(`${d}T12:00:00Z`, tz, pattern);

/** Milestones (from the project's goals) and dated tasks over whole weeks, with today marked.
 * The drawing is decorative; the list under it carries the same items and opens tasks. */
export function ProjectTimeline({ project, onOpen }: { project: ProjectDetail; onOpen: (id: string) => void }) {
  const tz = useTimezone();
  const today = localDate(tz);
  const { data, isLoading } = useTasks({ project_id: project.id, include_completed: true, limit: 500 });

  const items = useMemo<TimelineItem[]>(() => {
    const ms: TimelineItem[] = project.milestones
      .filter((m) => m.target_date && m.status !== "skipped")
      .map((m) => ({
        id: m.id,
        kind: "milestone",
        title: m.title,
        date: m.target_date!,
        done: m.status === "completed",
      }));
    const tasks: TimelineItem[] = (data?.items ?? [])
      .filter((t) => t.due_at && t.status !== "archived")
      .map((t) => ({
        id: t.id,
        kind: t.kind === "bug" ? "bug" : "task",
        title: t.title,
        date: localDate(tz, t.due_at!),
        done: t.status === "completed",
      }));
    return [...ms, ...tasks];
  }, [project.milestones, data, tz]);

  if (isLoading) return <Skeleton className="h-40" />;
  if (!items.length)
    return (
      <EmptyState
        title="Nothing dated yet"
        description="Give tasks a due date, or add milestones with target dates to this project's goals."
      />
    );

  const tl = buildTimeline(items, today);
  return (
    <div className="space-y-4">
      <ChartFigure
        label="Project timeline"
        table={{
          columns: ["Date", "Item", "Kind", "Done"],
          rows: [...tl.milestones, ...tl.tasks]
            .sort((a, b) => a.date.localeCompare(b.date))
            .map((i) => [dayLabel(i.date, tz), i.title, i.kind, i.done ? "yes" : "no"]),
        }}
      >
        <div className="overflow-x-auto">
          <div className="relative min-w-[36rem]">
            <div className="flex border-b border-border text-[10px] text-muted">
              {tl.weeks.map((w) => (
                <span key={w} className="flex-1 border-l border-border/60 px-1 pb-1 first:border-l-0">
                  {dayLabel(w, tz)}
                </span>
              ))}
            </div>
            <Lane label="Milestones" items={tl.milestones} />
            <Lane label="Tasks" items={tl.tasks} />
            <div
              className="pointer-events-none absolute inset-y-0 w-px bg-accent"
              style={{ left: `${tl.todayX * 100}%` }}
            >
              <span className="absolute -top-0.5 left-1 text-[10px] font-medium text-accent">Today</span>
            </div>
          </div>
        </div>
      </ChartFigure>

      <ol className="divide-y divide-border rounded-md border border-border">
        {[...tl.milestones, ...tl.tasks]
          .sort((a, b) => a.date.localeCompare(b.date) || (a.kind === "milestone" ? -1 : 1))
          .map((i) => {
            const late = !i.done && i.date < today;
            const body = (
              <>
                <ItemIcon item={i} />
                <span className={cn("min-w-0 flex-1 truncate", i.done && "text-muted line-through")}>{i.title}</span>
                <span className={cn("shrink-0 text-xs text-muted tabular-nums", late && "font-medium text-danger")}>
                  {dayLabel(i.date, tz, "EEE d MMM")}
                </span>
              </>
            );
            return (
              <li key={`${i.kind}-${i.id}`}>
                {i.kind === "milestone" ? (
                  <div className="flex items-center gap-2 px-3 py-2 text-sm font-medium">{body}</div>
                ) : (
                  <button
                    type="button"
                    onClick={() => onOpen(i.id)}
                    className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-surface-2/60"
                  >
                    {body}
                  </button>
                )}
              </li>
            );
          })}
      </ol>
    </div>
  );
}

function ItemIcon({ item }: { item: PlacedItem | TimelineItem }) {
  if (item.kind === "milestone") return <Diamond className="size-3.5 shrink-0 text-accent" aria-label="Milestone" />;
  if (item.kind === "bug") return <Bug className="size-3.5 shrink-0 text-danger" aria-label="Bug" />;
  return item.done ? (
    <CircleCheck className="size-3.5 shrink-0 text-success" aria-label="Done task" />
  ) : (
    <Circle className="size-3.5 shrink-0 text-muted" aria-label="Task" />
  );
}

function Lane({ label, items }: { label: string; items: PlacedItem[] }) {
  return (
    <div className="relative h-10 border-b border-border/60">
      <span className="absolute top-1 left-1 text-[10px] text-muted">{label}</span>
      {items.map((i) => (
        <span
          key={i.id}
          title={i.title}
          className={cn(
            "absolute top-1/2 -translate-x-1/2 -translate-y-1/2",
            i.kind === "milestone" ? "size-3 rotate-45 rounded-[2px]" : "size-2.5 rounded-full",
            i.kind === "milestone" ? "bg-accent" : i.kind === "bug" ? "bg-danger" : "bg-text/60",
            i.done && "opacity-40",
          )}
          style={{ left: `${i.x * 100}%` }}
        />
      ))}
    </div>
  );
}
