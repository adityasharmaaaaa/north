"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/input";
import type { S } from "@/lib/api/client";
import { cn, minutesLabel } from "@/lib/utils";

export type Reflection = S["FocusStop"];

/** Turn the form into the stop payload: blank answers are simply not recorded. */
export function reflectionFromForm(f: FormData): Reflection {
  const num = (k: string) => {
    const v = f.get(k);
    return v === null || v === "" ? null : Number(v);
  };
  const text = (k: string) => {
    const v = String(f.get(k) ?? "").trim();
    return v || null;
  };
  return {
    status: f.get("partial") === "on" ? "partial" : "completed",
    focus_rating: num("focus_rating"),
    distractions: num("distractions"),
    distraction_notes: text("distraction_notes"),
    difficulty: num("difficulty"),
    productivity: num("productivity"),
    work_done: text("work_done"),
  };
}

export function ReflectionDialog({
  open,
  onOpenChange,
  focusedMinutes,
  onSubmit,
  pending,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  focusedMinutes: number;
  onSubmit: (body: Reflection) => Promise<unknown>;
  pending: boolean;
}) {
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    void onSubmit(reflectionFromForm(new FormData(e.currentTarget))).catch(() => undefined);
  }
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="How did it go?"
      description={`${minutesLabel(focusedMinutes)} focused. Every answer is optional.`}
    >
      <form id="reflection" onSubmit={submit} className="space-y-5">
        <Scale name="focus_rating" label="Focus" max={10} low="Scattered" high="Locked in" />
        <div className="grid grid-cols-2 gap-4">
          <Scale name="difficulty" label="Difficulty" max={5} low="Easy" high="Hard" />
          <Scale name="productivity" label="Productivity" max={5} low="Low" high="High" />
        </div>
        <div className="grid grid-cols-[7rem_1fr] gap-4">
          <Field id="r-distractions" label="Distractions">
            <Input id="r-distractions" name="distractions" type="number" min={0} max={500} inputMode="numeric" />
          </Field>
          <Field id="r-distraction-notes" label="What pulled you away?">
            <Input id="r-distraction-notes" name="distraction_notes" maxLength={2000} />
          </Field>
        </div>
        <Field id="r-work" label="What did you get done?">
          <Textarea id="r-work" name="work_done" maxLength={4000} />
        </Field>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" name="partial" className="size-4 accent-[var(--accent)]" />
          Only partly done — I&apos;ll need more time on this
        </label>
        <div className="flex justify-end gap-2 border-t border-border pt-4">
          <Button type="button" variant="secondary" onClick={() => onOpenChange(false)}>
            Keep going
          </Button>
          <Button type="submit" loading={pending}>
            Save session
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/** A 1..max rating as a row of radio buttons (keyboard: arrow keys move within the group). */
function Scale({
  name,
  label,
  max,
  low,
  high,
}: {
  name: string;
  label: string;
  max: number;
  low: string;
  high: string;
}) {
  const [value, setValue] = useState<number | null>(null);
  return (
    <fieldset>
      <legend className="mb-1.5 text-sm font-medium">{label}</legend>
      <div className="flex flex-wrap gap-1">
        {Array.from({ length: max }, (_, i) => i + 1).map((n) => (
          <label
            key={n}
            className={cn(
              "flex size-8 cursor-pointer items-center justify-center rounded-md border text-sm tabular-nums transition-colors",
              "has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring/40",
              value === n ? "border-accent bg-accent text-accent-fg" : "border-border hover:bg-surface-2",
            )}
          >
            <input
              type="radio"
              name={name}
              value={n}
              checked={value === n}
              onChange={() => setValue(n)}
              className="sr-only"
              aria-label={`${label} ${n} of ${max}`}
            />
            {n}
          </label>
        ))}
      </div>
      <div className="mt-1 flex justify-between text-[11px] text-muted" style={{ maxWidth: `${max * 2.25}rem` }}>
        <span>{low}</span>
        <span>{high}</span>
      </div>
    </fieldset>
  );
}
