"use client";

import { Bug, CalendarClock, Repeat } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { useTimezone } from "@/features/me/api";
import { PRIORITY_TONE } from "@/features/shared/options";
import type { S } from "@/lib/api/client";
import { fmtDue } from "@/lib/time";
import { cn, minutesLabel, titleCase } from "@/lib/utils";

import { useTaskMutations } from "./api";

type OnComplete = (id: string) => Promise<unknown> | void;

export function TaskCheckbox({ task, onComplete }: { task: S["TaskOut"]; onComplete: OnComplete }) {
  const { update } = useTaskMutations();
  // Flip immediately; settle once the write (and the refetch it triggers) has finished.
  const [pending, setPending] = useState(false);
  const done = task.status === "completed";
  const checked = pending ? !done : done;
  return (
    <input
      type="checkbox"
      className="size-4 shrink-0 cursor-pointer rounded accent-[var(--accent)] transition-transform active:scale-90"
      checked={checked}
      disabled={pending}
      aria-label={checked ? `Reopen ${task.title}` : `Complete ${task.title}`}
      onChange={async () => {
        setPending(true);
        try {
          await (done ? update.mutateAsync({ id: task.id, status: "todo" }) : onComplete(task.id));
        } catch {
          /* the mutation cache shows the error */
        } finally {
          setPending(false);
        }
      }}
      onClick={(e) => e.stopPropagation()}
    />
  );
}

export function TaskMeta({ task, compact }: { task: S["TaskOut"]; compact?: boolean }) {
  const tz = useTimezone();
  return (
    <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-muted">
      {task.kind === "bug" ? (
        <Badge tone="danger">
          <Bug className="size-3" aria-hidden /> Bug
        </Badge>
      ) : null}
      {task.priority !== "medium" ? (
        <Badge tone={PRIORITY_TONE[task.priority]}>{titleCase(task.priority)}</Badge>
      ) : null}
      {task.status === "blocked" ? <Badge tone="danger">Blocked</Badge> : null}
      {task.due_at ? (
        <span className={cn("inline-flex items-center gap-1", task.overdue && "font-medium text-danger")}>
          <CalendarClock className="size-3" aria-hidden />
          {fmtDue(task.due_at, tz, task.due_all_day)}
        </span>
      ) : null}
      {task.recurrence_rule ? <Repeat className="size-3" aria-label="Repeats" /> : null}
      {!compact && task.project ? <span className="truncate">▦ {task.project.name}</span> : null}
      {!compact && task.goal ? <span className="truncate">◎ {task.goal.title}</span> : null}
      {!compact && task.milestone_title ? <span className="truncate">› {task.milestone_title}</span> : null}
      {task.subtask_count ? (
        <span className="tabular-nums">
          {task.subtasks_completed}/{task.subtask_count} subtasks
        </span>
      ) : null}
      {task.estimated_minutes ? <span className="tabular-nums">{minutesLabel(task.estimated_minutes)}</span> : null}
      {!compact && task.tags.map((t) => <Badge key={t.id}>{t.name}</Badge>)}
    </div>
  );
}

export function TaskRow({
  task,
  onOpen,
  onComplete,
}: {
  task: S["TaskOut"];
  onOpen: (id: string) => void;
  onComplete: OnComplete;
}) {
  return (
    <li className="group flex items-start gap-3 px-4 py-2.5 transition-colors hover:bg-surface-2/65">
      <span className="pt-0.5">
        <TaskCheckbox task={task} onComplete={onComplete} />
      </span>
      <button type="button" onClick={() => onOpen(task.id)} className="min-w-0 flex-1 cursor-pointer text-left">
        <span
          className={cn(
            "block truncate text-sm font-medium transition-colors group-hover:text-accent",
            task.status === "completed" && "font-normal text-muted line-through group-hover:text-muted",
          )}
        >
          {task.title}
        </span>
        <TaskMeta task={task} />
      </button>
    </li>
  );
}
