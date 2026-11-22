"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { useTimezone } from "@/features/me/api";
import { errorMessage } from "@/lib/api/client";
import { localDate, localInputToIso } from "@/lib/time";

import { useTaskMutations } from "./api";

export function ScheduleDialog({
  taskId,
  defaultMinutes,
  open,
  onOpenChange,
}: {
  taskId: string;
  defaultMinutes?: number | null;
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const tz = useTimezone();
  const { schedule } = useTaskMutations();
  const [date, setDate] = useState(() => localDate(tz));
  const [time, setTime] = useState("09:00");
  const [minutes, setMinutes] = useState(String(Math.min(defaultMinutes ?? 60, 240)));
  const [flex, setFlex] = useState<"flexible" | "fixed">("flexible");
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const start = localInputToIso(`${date}T${time}`, tz);
    const end = new Date(new Date(start).getTime() + Number(minutes) * 60_000).toISOString();
    try {
      await schedule.mutateAsync({ id: taskId, start_at: start, end_at: end, flexibility: flex });
      onOpenChange(false);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Schedule a work session"
      description="Adds a work block to your calendar."
    >
      <form onSubmit={submit} className="grid grid-cols-2 gap-4">
        <Field id="s-date" label="Day">
          <Input id="s-date" type="date" required value={date} onChange={(e) => setDate(e.target.value)} />
        </Field>
        <Field id="s-time" label="Start">
          <Input id="s-time" type="time" required value={time} onChange={(e) => setTime(e.target.value)} />
        </Field>
        <Field id="s-min" label="Minutes">
          <Input
            id="s-min"
            type="number"
            min={5}
            max={720}
            step={5}
            required
            value={minutes}
            onChange={(e) => setMinutes(e.target.value)}
          />
        </Field>
        <Field id="s-flex" label="Can it move?">
          <Select id="s-flex" value={flex} onChange={(e) => setFlex(e.target.value as "flexible" | "fixed")}>
            <option value="flexible">Flexible</option>
            <option value="fixed">Fixed</option>
          </Select>
        </Field>
        {error ? (
          <p role="alert" className="col-span-2 text-sm text-danger">
            {error}
          </p>
        ) : null}
        <div className="col-span-2 flex justify-end">
          <Button type="submit" loading={schedule.isPending}>
            Add to calendar
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function LogTimeDialog({
  taskId,
  open,
  onOpenChange,
}: {
  taskId: string;
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const { logTime } = useTaskMutations();
  const [minutes, setMinutes] = useState("30");
  const [status, setStatus] = useState<"completed" | "partial">("completed");
  const [notes, setNotes] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    await logTime.mutateAsync({ id: taskId, actual_minutes: Number(minutes), status, notes: notes || null });
    onOpenChange(false);
  }

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Log time"
      description="Record work you already did. Nothing is added to the calendar."
    >
      <form onSubmit={submit} className="grid grid-cols-2 gap-4">
        <Field id="l-min" label="Minutes worked">
          <Input
            id="l-min"
            type="number"
            min={1}
            max={1440}
            required
            value={minutes}
            onChange={(e) => setMinutes(e.target.value)}
          />
        </Field>
        <Field id="l-status" label="Outcome">
          <Select id="l-status" value={status} onChange={(e) => setStatus(e.target.value as "completed" | "partial")}>
            <option value="completed">Completed</option>
            <option value="partial">Partial</option>
          </Select>
        </Field>
        <Field id="l-notes" label="Notes" className="col-span-2">
          <Textarea id="l-notes" value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
        <div className="col-span-2 flex justify-end">
          <Button type="submit" loading={logTime.isPending}>
            Log time
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
