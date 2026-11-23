"use client";

import { Lock, MapPin, Repeat, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { ActivityPanel } from "@/features/activity/activity-panel";
import { useTimezone } from "@/features/me/api";
import { recurrenceLabel } from "@/features/shared/options";
import { errorMessage, type S } from "@/lib/api/client";
import { fmtDate, fmtTime } from "@/lib/time";

import { useEvent, useEventMutations } from "./api";
import { askScope, ScopeDialog, type ScopeRequest } from "./scope-dialog";

export function EventSheet({ item, onClose }: { item: S["FeedItem"] | null; onClose: () => void }) {
  const tz = useTimezone();
  const { data: ev } = useEvent(item?.event_id ?? null);
  const { update, remove } = useEventMutations();
  const [scopeReq, setScopeReq] = useState<ScopeRequest | null>(null);
  const [error, setError] = useState<string | null>(null);
  const recurring = !!item?.is_recurring;

  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!item?.event_id) return;
    const f = new FormData(e.currentTarget);
    const choice = await askScope(setScopeReq, "edit", recurring, false);
    if (!choice) return;
    setError(null);
    try {
      await update.mutateAsync({
        id: item.event_id,
        scope: choice.scope,
        occurrenceStart: item.occurrence_start,
        title: String(f.get("title")),
        location: String(f.get("location")) || null,
        description: String(f.get("description")) || null,
        flexibility: f.get("flexibility") as S["Flexibility"],
        busy: f.get("busy") === "busy",
      });
      onClose();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function del() {
    if (!item?.event_id) return;
    const choice = await askScope(setScopeReq, "delete", recurring, false);
    if (!choice) return;
    await remove.mutateAsync({ id: item.event_id, scope: choice.scope, occurrenceStart: item.occurrence_start });
    onClose();
  }

  const when = item
    ? item.all_day
      ? `${item.start_date} (all day)`
      : `${fmtDate(item.start_at!, tz)} · ${fmtTime(item.start_at!, tz)}–${fmtTime(item.end_at!, tz)}`
    : "";

  return (
    <Sheet
      open={!!item}
      onOpenChange={(o) => !o && onClose()}
      title={item?.title ?? "Event"}
      headerAction={
        <Button variant="ghost" size="icon" aria-label="Delete event" onClick={() => void del()}>
          <Trash2 className="size-4" />
        </Button>
      }
    >
      {item ? (
        <div className="space-y-5 p-5">
          <div className="space-y-2">
            <p className="text-sm font-medium">{when}</p>
            <div className="flex flex-wrap gap-1.5">
              {item.flexibility === "fixed" ? (
                <Badge>
                  <Lock className="size-3" /> Fixed
                </Badge>
              ) : (
                <Badge tone="accent">Flexible</Badge>
              )}
              {ev?.recurrence_rule || item.is_recurring ? (
                <Badge tone="accent">
                  <Repeat className="size-3" /> {recurrenceLabel(ev?.recurrence_rule) ?? "Repeats"}
                </Badge>
              ) : null}
              {item.is_exception ? <Badge>Edited occurrence</Badge> : null}
              {!item.busy ? <Badge>Free</Badge> : null}
              {item.synced_with === "google" ? (
                <Badge tone="accent">{item.sync_pending ? "Syncing to Google…" : "Google Calendar"}</Badge>
              ) : null}
            </div>
            {item.location ? (
              <p className="flex items-center gap-1.5 text-sm text-muted">
                <MapPin className="size-3.5" /> {item.location}
              </p>
            ) : null}
          </div>
          <form key={item.id} onSubmit={save} className="grid gap-4">
            <Field id="ev-title" label="Title">
              <Input id="ev-title" name="title" required defaultValue={item.title} />
            </Field>
            <Field id="ev-loc" label="Location">
              <Input id="ev-loc" name="location" defaultValue={item.location ?? ""} />
            </Field>
            <div className="grid grid-cols-2 gap-4">
              <Field id="ev-flex" label="Can it move?">
                <Select id="ev-flex" name="flexibility" defaultValue={item.flexibility ?? "fixed"}>
                  <option value="fixed">Fixed</option>
                  <option value="flexible">Flexible</option>
                </Select>
              </Field>
              <Field id="ev-busy" label="Show as">
                <Select id="ev-busy" name="busy" defaultValue={item.busy ? "busy" : "free"}>
                  <option value="busy">Busy</option>
                  <option value="free">Free</option>
                </Select>
              </Field>
            </div>
            <Field id="ev-desc" label="Notes">
              <Textarea id="ev-desc" name="description" defaultValue={ev?.description ?? ""} />
            </Field>
            {error ? (
              <p role="alert" className="text-sm text-danger">
                {error}
              </p>
            ) : null}
            <div className="flex justify-end">
              <Button type="submit" loading={update.isPending}>
                Save
              </Button>
            </div>
          </form>
          <p className="text-xs text-muted">Drag the event on the calendar to change its time.</p>
          {item.event_id ? (
            <section>
              <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">History</h3>
              <ActivityPanel entityType="calendar_event" entityId={item.event_id} />
            </section>
          ) : null}
        </div>
      ) : null}
      <ScopeDialog request={scopeReq} />
    </Sheet>
  );
}
