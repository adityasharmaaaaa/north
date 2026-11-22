"use client";

import { FlaskConical } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/input";
import { useTimezone } from "@/features/me/api";
import { errorMessage } from "@/lib/api/client";
import { fmtDate } from "@/lib/time";
import { cn, minutesLabel } from "@/lib/utils";

import { useWhatIf, type WhatIf } from "./api";
import { compareGoals, nextDays, shiftLabel } from "./whatif";

const HORIZON = 14;

/** A small form for hypotheticals, so what-if works without an AI key too. */
export function WhatIfPanel() {
  const tz = useTimezone();
  const run = useWhatIf();
  const [daysOff, setDaysOff] = useState<string[]>([]);
  const [label, setLabel] = useState("");
  const [hours, setHours] = useState("");
  const [earlier, setEarlier] = useState("");
  const [result, setResult] = useState<WhatIf | null>(null);
  const days = nextDays(tz, HORIZON);

  const toggle = (iso: string) =>
    setDaysOff((cur) => (cur.includes(iso) ? cur.filter((d) => d !== iso) : [...cur, iso].sort()));

  const submit = () => {
    const h = Number(hours);
    run.mutate(
      {
        days: HORIZON,
        days_off: daysOff,
        extra_work: h > 0 ? [{ label: label.trim() || "Extra work", minutes_per_week: Math.round(h * 60) }] : [],
        finish_earlier_days: Math.max(0, Math.round(Number(earlier) || 0)),
      },
      { onSuccess: setResult, onError: (e) => toast.error(errorMessage(e)) },
    );
  };

  return (
    <Card id="what-if" className="scroll-mt-20">
      <CardHeader
        title="What if…"
        description="Try a hypothetical against the next two weeks. Nothing on your calendar changes."
      />
      <CardBody className="space-y-4">
        <fieldset>
          <legend className="mb-1.5 text-xs font-medium text-muted">Days off</legend>
          <div className="flex flex-wrap gap-1.5">
            {days.map((d) => {
              const on = daysOff.includes(d.iso);
              return (
                <button
                  key={d.iso}
                  type="button"
                  aria-pressed={on}
                  onClick={() => toggle(d.iso)}
                  className={cn(
                    "rounded-md border px-2 py-1 text-xs tabular-nums transition-colors",
                    on
                      ? "border-accent bg-accent-soft text-accent"
                      : "border-border text-muted hover:bg-surface-2 hover:text-text",
                  )}
                >
                  {d.label}
                </button>
              );
            })}
          </div>
        </fieldset>
        <div className="grid gap-3 sm:grid-cols-[1fr_8rem_8rem]">
          <Field id="wi-label" label="New weekly commitment">
            <Input
              id="wi-label"
              placeholder="e.g. C++ practice"
              value={label}
              onChange={(e) => setLabel(e.target.value)}
            />
          </Field>
          <Field id="wi-hours" label="Hours / week">
            <Input
              id="wi-hours"
              type="number"
              min={0}
              max={60}
              step={0.5}
              value={hours}
              onChange={(e) => setHours(e.target.value)}
            />
          </Field>
          <Field id="wi-earlier" label="Finish days earlier">
            <Input
              id="wi-earlier"
              type="number"
              min={0}
              max={90}
              value={earlier}
              onChange={(e) => setEarlier(e.target.value)}
            />
          </Field>
        </div>
        <div className="flex justify-end">
          <Button variant="secondary" onClick={submit} loading={run.isPending}>
            <FlaskConical className="size-4" aria-hidden />
            Simulate
          </Button>
        </div>
        {result ? <WhatIfResult result={result} tz={tz} /> : null}
      </CardBody>
    </Card>
  );
}

export function WhatIfResult({ result, tz }: { result: WhatIf; tz: string }) {
  const base = result.baseline;
  const scen = result.scenario ?? null;
  const rows = compareGoals(base.goals, scen?.goals ?? null);
  const shown = scen ?? base;
  const top = result.time_by_goal.slice(0, 5);
  const maxTime = Math.max(1, ...top.map((t) => t.logged_minutes + t.planned_minutes));

  return (
    <div className="space-y-4 border-t border-border pt-4 text-sm">
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Stat label="Fits in the window" value={minutesLabel(shown.placed_minutes)} />
        <Stat
          label="Doesn't fit"
          value={minutesLabel(shown.unplaced_minutes)}
          tone={shown.unplaced_minutes > 0 ? "warning" : undefined}
        />
        <Stat
          label="Extra time needed / week"
          value={result.additional_minutes_needed ? minutesLabel(result.additional_minutes_needed) : "None"}
          tone={result.additional_minutes_needed ? "warning" : undefined}
        />
      </dl>

      {scen?.extra.length ? (
        <p className="text-muted">
          {scen.extra
            .map((e) => `${e.label}: ${minutesLabel(e.placed_minutes)} of ${minutesLabel(e.requested_minutes)} fits`)
            .join(" · ")}
        </p>
      ) : null}

      {rows.length > 0 ? (
        <table className="w-full text-left">
          <caption className="sr-only">Goal outlook</caption>
          <thead className="text-xs text-muted">
            <tr className="border-b border-border">
              <th scope="col" className="py-1.5 font-medium">
                Goal
              </th>
              <th scope="col" className="py-1.5 font-medium">
                Finishes
              </th>
              <th scope="col" className="py-1.5 text-right font-medium">
                Status
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const now = r.after ?? r.before;
              return (
                <tr key={r.id} className="border-b border-border last:border-0">
                  <td className="py-2 pr-2">{r.title}</td>
                  <td className="py-2 pr-2 text-muted tabular-nums">
                    {now?.finish_at ? fmtDate(now.finish_at, tz, "EEE d MMM") : "—"}
                    {scen && r.shiftMinutes !== null && shiftLabel(r.shiftMinutes) !== "same" ? (
                      <span className="ml-1.5 text-xs">({shiftLabel(r.shiftMinutes)})</span>
                    ) : null}
                  </td>
                  <td className="py-2 text-right">
                    {now?.on_track === true ? (
                      <Badge tone="success">On track</Badge>
                    ) : now?.on_track === false ? (
                      <Badge tone={r.slips ? "danger" : "warning"}>{r.slips ? "Would slip" : "At risk"}</Badge>
                    ) : now && now.unplaced_minutes > 0 ? (
                      <Badge tone="warning">{minutesLabel(now.unplaced_minutes)} short</Badge>
                    ) : (
                      <Badge>No deadline</Badge>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : (
        <p className="text-muted">No goals with open work in this window.</p>
      )}

      {top.length > 0 ? (
        <section>
          <h3 className="mb-2 text-xs font-medium tracking-wide text-muted uppercase">Where your time goes</h3>
          <ul className="space-y-1.5">
            {top.map((t) => {
              const total = t.logged_minutes + t.planned_minutes;
              return (
                <li key={t.goal.id} className="grid grid-cols-[minmax(0,10rem)_1fr_auto] items-center gap-3">
                  <span className="truncate">{t.goal.title}</span>
                  <span className="h-1.5 overflow-hidden rounded-full bg-surface-2" aria-hidden>
                    <span
                      className="block h-full rounded-full bg-accent"
                      style={{ width: `${(total / maxTime) * 100}%` }}
                    />
                  </span>
                  <span className="text-xs text-muted tabular-nums">
                    {minutesLabel(t.logged_minutes)} done · {minutesLabel(t.planned_minutes)} planned
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: "warning" }) {
  return (
    <div className="rounded-md bg-surface-2 px-3 py-2">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={cn("font-display text-lg tabular-nums", tone === "warning" && "text-warning")}>{value}</dd>
    </div>
  );
}
