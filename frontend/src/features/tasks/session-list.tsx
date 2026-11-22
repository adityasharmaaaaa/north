"use client";

import { Check, Clock, Hourglass, SkipForward, Trash2, X } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/input";
import { useTimezone } from "@/features/me/api";
import { SESSION_TONE } from "@/features/shared/options";
import type { S } from "@/lib/api/client";
import { fmtDate, fmtTime } from "@/lib/time";
import { minutesLabel, titleCase } from "@/lib/utils";

import { useSessionMutations } from "./api";

type SessionLike = S["TaskSessionOut"] | S["SessionOut"];

/** Quick outcome buttons for a session: done, partly done, missed, skipped, or delete while planned. */
export function SessionActions({ session }: { session: SessionLike }) {
  const { update, remove } = useSessionMutations();
  const [partial, setPartial] = useState(false);
  const planned = session.status === "planned" || session.status === "in_progress";
  if (!planned) return null;
  return (
    <div className="flex items-center gap-0.5">
      <Button
        size="sm"
        variant="ghost"
        aria-label="Mark completed"
        title="Completed"
        onClick={() => update.mutate({ id: session.id, status: "completed" })}
      >
        <Check className="size-3.5" />
      </Button>
      <Button size="sm" variant="ghost" aria-label="Mark partial" title="Partly done" onClick={() => setPartial(true)}>
        <Hourglass className="size-3.5" />
      </Button>
      <PartialDialog session={session} open={partial} onOpenChange={setPartial} />
      <Button
        size="sm"
        variant="ghost"
        aria-label="Mark missed"
        title="Missed"
        onClick={() => update.mutate({ id: session.id, status: "missed" })}
      >
        <X className="size-3.5" />
      </Button>
      <Button
        size="sm"
        variant="ghost"
        aria-label="Mark skipped"
        title="Skipped"
        onClick={() => update.mutate({ id: session.id, status: "skipped" })}
      >
        <SkipForward className="size-3.5" />
      </Button>
      {session.status === "planned" ? (
        <Button
          size="sm"
          variant="ghost"
          aria-label="Delete session"
          title="Delete"
          onClick={() => remove.mutate(session.id)}
        >
          <Trash2 className="size-3.5" />
        </Button>
      ) : null}
    </div>
  );
}

export function SessionLine({ session, title }: { session: SessionLike; title?: string }) {
  const tz = useTimezone();
  const start = session.planned_start_at ?? session.actual_start_at;
  const end = session.planned_end_at ?? session.actual_end_at;
  return (
    <li className="flex items-center gap-3 py-2">
      <Clock className="size-4 shrink-0 text-muted" aria-hidden />
      <div className="min-w-0 flex-1">
        {title ? <p className="truncate text-sm">{title}</p> : null}
        <p className="text-xs text-muted">
          {start ? `${fmtDate(start, tz)} · ${fmtTime(start, tz)}${end ? `–${fmtTime(end, tz)}` : ""}` : "Logged"}
          {session.actual_minutes != null ? ` · worked ${minutesLabel(session.actual_minutes)}` : ""}
          {session.calendar_event_id ? "" : " · no calendar block"}
        </p>
      </div>
      <Badge tone={session.needs_review ? "warning" : SESSION_TONE[session.status]}>
        {session.needs_review ? "Needs review" : titleCase(session.status)}
      </Badge>
      <SessionActions session={session} />
    </li>
  );
}

function PartialDialog({
  session,
  open,
  onOpenChange,
}: {
  session: SessionLike;
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const { update } = useSessionMutations();
  const planned =
    session.planned_start_at && session.planned_end_at
      ? Math.round((Date.parse(session.planned_end_at) - Date.parse(session.planned_start_at)) / 60_000)
      : 60;
  const [minutes, setMinutes] = useState(() => String(Math.max(5, Math.round(planned / 2))));
  async function submit(e: FormEvent) {
    e.preventDefault();
    await update.mutateAsync({ id: session.id, status: "partial", actual_minutes: Number(minutes) });
    onOpenChange(false);
  }
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Partly done"
      description={`Planned ${minutesLabel(planned)}. How long did you actually work?`}
    >
      <form onSubmit={submit} className="flex items-end gap-3">
        <Field id={`partial-${session.id}`} label="Minutes worked" className="flex-1">
          <Input
            id={`partial-${session.id}`}
            type="number"
            min={0}
            max={1440}
            required
            value={minutes}
            onChange={(e) => setMinutes(e.target.value)}
          />
        </Field>
        <Button type="submit" loading={update.isPending}>
          Save
        </Button>
      </form>
    </Dialog>
  );
}
