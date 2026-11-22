"use client";

import { addHours } from "date-fns";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { useAreas, useTimezone } from "@/features/me/api";
import { RecurrenceField } from "@/features/shared/recurrence-field";
import { errorMessage, type S } from "@/lib/api/client";
import { isoToLocalInput, localInputToIso } from "@/lib/time";

import { useEventMutations } from "./api";

export interface EventDefaults {
  start?: string;
  end?: string;
  allDay?: boolean;
}

export function EventFormDialog({
  open,
  onOpenChange,
  defaults,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  defaults?: EventDefaults;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="New event" className="max-w-xl">
      {open ? <EventForm defaults={defaults ?? {}} onDone={() => onOpenChange(false)} /> : null}
    </Dialog>
  );
}

function EventForm({ defaults, onDone }: { defaults: EventDefaults; onDone: () => void }) {
  const tz = useTimezone();
  const areas = useAreas();
  const { create } = useEventMutations();
  const [d, setD] = useState(() => {
    // Default to the next half hour.
    const start = defaults.start ?? new Date(Math.ceil(Date.now() / 1_800_000) * 1_800_000).toISOString();
    const end = defaults.end ?? addHours(new Date(start), 1).toISOString();
    return {
      title: "",
      description: "",
      location: "",
      all_day: defaults.allDay ?? false,
      start: isoToLocalInput(start, tz),
      end: isoToLocalInput(end, tz),
      flexibility: "fixed" as S["Flexibility"],
      busy: true,
      recurrence_rule: "",
      area_id: "",
    };
  });
  const [error, setError] = useState<string | null>(null);
  const set = <K extends keyof typeof d>(k: K, v: (typeof d)[K]) => setD((p) => ({ ...p, [k]: v }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const startDate = d.start.slice(0, 10);
    let endDate = d.end.slice(0, 10);
    if (d.all_day && endDate <= startDate) endDate = "";
    try {
      await create.mutateAsync({
        title: d.title.trim(),
        description: d.description || null,
        location: d.location || null,
        all_day: d.all_day,
        ...(d.all_day
          ? {
              start_date: startDate,
              // The form shows an inclusive end day; the API stores an exclusive one.
              end_date: endDate ? nextDay(endDate) : null,
            }
          : { start_at: localInputToIso(d.start, tz), end_at: localInputToIso(d.end, tz) }),
        flexibility: d.flexibility,
        busy: d.busy,
        recurrence_rule: d.recurrence_rule || null,
        area_id: d.area_id || null,
        timezone: tz,
      });
      onDone();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <form onSubmit={submit} className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      <Field id="e-title" label="Title" className="sm:col-span-2">
        <Input id="e-title" autoFocus required value={d.title} onChange={(e) => set("title", e.target.value)} />
      </Field>
      <label className="flex items-center gap-2 text-sm sm:col-span-2">
        <input type="checkbox" checked={d.all_day} onChange={(e) => set("all_day", e.target.checked)} />
        All day
      </label>
      <Field id="e-start" label={d.all_day ? "First day" : "Starts"}>
        <Input
          id="e-start"
          type={d.all_day ? "date" : "datetime-local"}
          required
          value={d.all_day ? d.start.slice(0, 10) : d.start}
          onChange={(e) => set("start", d.all_day ? `${e.target.value}T00:00` : e.target.value)}
        />
      </Field>
      <Field id="e-end" label={d.all_day ? "Last day" : "Ends"}>
        <Input
          id="e-end"
          type={d.all_day ? "date" : "datetime-local"}
          required={!d.all_day}
          value={d.all_day ? d.end.slice(0, 10) : d.end}
          onChange={(e) => set("end", d.all_day ? `${e.target.value}T00:00` : e.target.value)}
        />
      </Field>
      <Field id="e-flex" label="Can it move?" hint="Fixed events are never moved by the planner">
        <Select
          id="e-flex"
          value={d.flexibility}
          onChange={(e) => set("flexibility", e.target.value as S["Flexibility"])}
        >
          <option value="fixed">Fixed (class, meeting…)</option>
          <option value="flexible">Flexible</option>
        </Select>
      </Field>
      <Field id="e-busy" label="Show as">
        <Select id="e-busy" value={d.busy ? "busy" : "free"} onChange={(e) => set("busy", e.target.value === "busy")}>
          <option value="busy">Busy</option>
          <option value="free">Free</option>
        </Select>
      </Field>
      <Field id="e-loc" label="Location">
        <Input id="e-loc" value={d.location} onChange={(e) => set("location", e.target.value)} />
      </Field>
      <Field id="e-area" label="Area">
        <Select id="e-area" value={d.area_id} onChange={(e) => set("area_id", e.target.value)}>
          <option value="">No area</option>
          {areas.data?.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </Select>
      </Field>
      <div className="sm:col-span-2">
        <RecurrenceField id="e-rrule" value={d.recurrence_rule} onChange={(v) => set("recurrence_rule", v)} />
      </div>
      <Field id="e-desc" label="Notes" className="sm:col-span-2">
        <Textarea id="e-desc" value={d.description} onChange={(e) => set("description", e.target.value)} />
      </Field>
      {error ? (
        <p role="alert" className="text-sm text-danger sm:col-span-2">
          {error}
        </p>
      ) : null}
      <div className="flex justify-end sm:col-span-2">
        <Button type="submit" loading={create.isPending}>
          Create event
        </Button>
      </div>
    </form>
  );
}

function nextDay(day: string): string {
  const [y, m, d] = day.split("-").map(Number);
  const dt = new Date(Date.UTC(y!, m! - 1, d! + 1));
  return dt.toISOString().slice(0, 10);
}
