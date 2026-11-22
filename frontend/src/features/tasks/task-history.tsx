"use client";

import { CircleCheck } from "lucide-react";
import { useState } from "react";

import { Card } from "@/components/ui/card";
import { EmptyState, Skeleton } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/input";
import { useTimezone } from "@/features/me/api";
import type { S } from "@/lib/api/client";
import { fmtDate, fmtTime, localDate } from "@/lib/time";

import { useTaskHistory } from "./api";

function daysAgo(tz: string, n: number) {
  const today = localDate(tz);
  const d = new Date(`${today}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() - n);
  return d.toISOString().slice(0, 10);
}

export function TaskHistory({ onOpen }: { onOpen: (id: string) => void }) {
  const tz = useTimezone();
  const [from, setFrom] = useState(() => daysAgo(tz, 13));
  const [to, setTo] = useState(() => localDate(tz));
  const { data, isLoading } = useTaskHistory(from, to);
  const groups = new Map<string, S["TaskOut"][]>();
  for (const t of data ?? []) {
    const day = localDate(tz, t.completed_at!);
    groups.set(day, [...(groups.get(day) ?? []), t]);
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <Field id="h-from" label="From">
          <Input id="h-from" type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} />
        </Field>
        <Field id="h-to" label="To">
          <Input id="h-to" type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} />
        </Field>
        <p className="pb-2 text-sm text-muted">{data ? `${data.length} completed` : ""}</p>
      </div>
      {isLoading ? (
        <Skeleton className="h-40" />
      ) : groups.size ? (
        [...groups.entries()].map(([day, tasks]) => (
          <Card key={day}>
            <h3 className="border-b border-border px-4 py-2 text-xs font-semibold text-muted">
              {fmtDate(`${day}T12:00:00Z`, "UTC", "EEEE d MMMM")}
            </h3>
            <ul className="divide-y divide-border">
              {tasks.map((t) => (
                <li key={t.id}>
                  <button
                    className="flex w-full items-center gap-3 px-4 py-2 text-left hover:bg-surface-2/60"
                    onClick={() => onOpen(t.id)}
                  >
                    <CircleCheck className="size-4 text-success" aria-hidden />
                    <span className="flex-1 truncate text-sm">{t.title}</span>
                    {t.goal ? (
                      <span className="hidden truncate text-xs text-muted sm:inline">{t.goal.title}</span>
                    ) : null}
                    <span className="text-xs text-muted">{fmtTime(t.completed_at!, tz)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        ))
      ) : (
        <EmptyState icon={<CircleCheck className="size-6" />} title="Nothing completed in this range" />
      )}
    </div>
  );
}
