"use client";

import { Copy, Plus, Trash2 } from "lucide-react";
import { useTheme } from "next-themes";
import { useState, type FormEvent, type ReactNode } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import {
  useAreaMutations,
  useAreas,
  useAvailability,
  useMe,
  useSaveAvailability,
  useSettings,
  useTagMutations,
  useTags,
  useUpdateProfile,
  useUpdateSettings,
} from "@/features/me/api";
import { errorMessage, type S } from "@/lib/api/client";
import { WEEKDAYS } from "@/lib/time";
import { minutesLabel, titleCase } from "@/lib/utils";

import { parseIntervals } from "@/features/learning/review-session";
import { IntegrationsSettings } from "@/features/integrations/integrations-settings";
import { NotificationSettings } from "@/features/notifications/settings";
import { SystemStatus } from "@/features/system/system-status";

import { copyDay, findOverlap, totalMinutes, type Window } from "./availability";

export function SettingsView() {
  return (
    <>
      <PageHeader
        title="Settings"
        description="Profile, planning preferences and the building blocks you organise with."
      />
      <div className="grid gap-6 lg:grid-cols-2">
        <Profile />
        <Preferences />
        <FocusPreferences />
        <ReviewPreferences />
        <div className="lg:col-span-2">
          <Availability />
        </div>
        <div className="lg:col-span-2">
          <NotificationSettings />
        </div>
        <div className="lg:col-span-2">
          <IntegrationsSettings />
        </div>
        <div className="lg:col-span-2">
          <SystemStatus />
        </div>
        <Areas />
        <Tags />
      </div>
    </>
  );
}

function Section({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <Card>
      <CardHeader title={title} description={description} />
      <CardBody>{children}</CardBody>
    </Card>
  );
}

function timezones(): string[] {
  try {
    return (Intl as unknown as { supportedValuesOf: (k: string) => string[] }).supportedValuesOf("timeZone");
  } catch {
    return ["Asia/Kolkata", "UTC"];
  }
}

function Profile() {
  const { data: me } = useMe();
  const update = useUpdateProfile();
  if (!me) return <Skeleton className="h-48" />;
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    await update.mutateAsync({ display_name: String(f.get("name")), timezone: String(f.get("tz")) });
    toast.success("Profile saved");
  }
  const zones = timezones();
  return (
    <Section title="Profile" description="Every day boundary (today, due today, availability) uses this timezone.">
      <form onSubmit={submit} className="grid gap-4">
        <Field id="p-name" label="Display name">
          <Input id="p-name" name="name" defaultValue={me.display_name} maxLength={120} />
        </Field>
        <Field id="p-email" label="Email">
          <Input id="p-email" value={me.email} disabled />
        </Field>
        <Field id="p-tz" label="Timezone">
          <Select id="p-tz" name="tz" defaultValue={me.timezone}>
            {(zones.includes(me.timezone) ? zones : [me.timezone, ...zones]).map((z) => (
              <option key={z} value={z}>
                {z}
              </option>
            ))}
          </Select>
        </Field>
        <div className="flex justify-end">
          <Button type="submit" loading={update.isPending}>
            Save profile
          </Button>
        </div>
      </form>
    </Section>
  );
}

function Preferences() {
  const { data } = useSettings();
  const update = useUpdateSettings();
  const { setTheme } = useTheme();
  if (!data) return <Skeleton className="h-48" />;
  const num = (v: FormDataEntryValue | null) => (v === null || v === "" ? null : Number(v));
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const theme = f.get("theme") as S["Theme"];
    await update.mutateAsync({
      theme,
      week_starts_on: Number(f.get("week")),
      default_task_minutes: num(f.get("default")) ?? 30,
      daily_work_limit_minutes: num(f.get("daily")),
      weekly_work_limit_minutes: num(f.get("weekly")),
      min_break_minutes: num(f.get("break")) ?? 0,
      buffer_minutes: num(f.get("buffer")) ?? 0,
    });
    setTheme(theme);
    toast.success("Preferences saved");
  }
  return (
    <Section title="Planning preferences" description="Limits are stored now and used by the scheduler in Phase 2.">
      <form onSubmit={submit} className="grid grid-cols-2 gap-4">
        <Field id="s-theme" label="Theme">
          <Select id="s-theme" name="theme" defaultValue={data.theme}>
            <option value="system">System</option>
            <option value="light">Light</option>
            <option value="dark">Dark</option>
          </Select>
        </Field>
        <Field id="s-week" label="Week starts on">
          <Select id="s-week" name="week" defaultValue={data.week_starts_on}>
            {WEEKDAYS.map((d, i) => (
              <option key={d} value={i}>
                {d}
              </option>
            ))}
          </Select>
        </Field>
        <Field id="s-default" label="Default task size (min)" hint="Weight for tasks with no estimate">
          <Input
            id="s-default"
            name="default"
            type="number"
            min={1}
            max={1440}
            defaultValue={data.default_task_minutes}
          />
        </Field>
        <Field id="s-daily" label="Daily work limit (min)">
          <Input
            id="s-daily"
            name="daily"
            type="number"
            min={1}
            max={1440}
            defaultValue={data.daily_work_limit_minutes ?? ""}
          />
        </Field>
        <Field id="s-weekly" label="Weekly work limit (min)">
          <Input
            id="s-weekly"
            name="weekly"
            type="number"
            min={1}
            max={10080}
            defaultValue={data.weekly_work_limit_minutes ?? ""}
          />
        </Field>
        <Field id="s-break" label="Minimum break (min)">
          <Input id="s-break" name="break" type="number" min={0} max={240} defaultValue={data.min_break_minutes} />
        </Field>
        <Field id="s-buffer" label="Buffer between blocks (min)">
          <Input id="s-buffer" name="buffer" type="number" min={0} max={240} defaultValue={data.buffer_minutes} />
        </Field>
        <div className="col-span-2 flex justify-end">
          <Button type="submit" loading={update.isPending}>
            Save preferences
          </Button>
        </div>
      </form>
    </Section>
  );
}

function FocusPreferences() {
  const { data } = useSettings();
  const update = useUpdateSettings();
  if (!data) return <Skeleton className="h-48" />;
  const num = (v: FormDataEntryValue | null) => (v === null || v === "" ? null : Number(v));
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    await update.mutateAsync({
      daily_focus_target_minutes: num(f.get("focus-daily")),
      weekly_focus_target_minutes: num(f.get("focus-weekly")),
      pomodoro_work_minutes: num(f.get("pomo-work")) ?? 25,
      pomodoro_short_break_minutes: num(f.get("pomo-short")) ?? 5,
      pomodoro_long_break_minutes: num(f.get("pomo-long")) ?? 15,
      pomodoro_long_break_every: num(f.get("pomo-every")) ?? 4,
    });
    toast.success("Focus settings saved");
  }
  const fields: [string, string, number | null, number, number][] = [
    ["focus-daily", "Daily focus target (min)", data.daily_focus_target_minutes, 1, 1440],
    ["focus-weekly", "Weekly focus target (min)", data.weekly_focus_target_minutes, 1, 10080],
    ["pomo-work", "Pomodoro round (min)", data.pomodoro_work_minutes, 5, 180],
    ["pomo-short", "Short break (min)", data.pomodoro_short_break_minutes, 1, 60],
    ["pomo-long", "Long break (min)", data.pomodoro_long_break_minutes, 1, 120],
    ["pomo-every", "Long break every (rounds)", data.pomodoro_long_break_every, 2, 12],
  ];
  return (
    <Section title="Deep work" description="Focus targets and the Pomodoro rhythm.">
      <form onSubmit={submit} className="grid grid-cols-2 gap-4">
        {fields.map(([name, label, value, min, max]) => (
          <Field key={name} id={`s-${name}`} label={label}>
            <Input id={`s-${name}`} name={name} type="number" min={min} max={max} defaultValue={value ?? ""} />
          </Field>
        ))}
        <div className="col-span-2 flex justify-end">
          <Button type="submit" loading={update.isPending}>
            Save focus settings
          </Button>
        </div>
      </form>
    </Section>
  );
}

const RETENTION = [0.8, 0.85, 0.9, 0.95];

function ReviewPreferences() {
  const { data } = useSettings();
  const update = useUpdateSettings();
  const [error, setError] = useState<string | undefined>();
  if (!data) return <Skeleton className="h-48" />;
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const ladder = parseIntervals(String(f.get("intervals") ?? ""));
    if (!ladder.ok) {
      setError(ladder.error);
      return;
    }
    setError(undefined);
    try {
      await update.mutateAsync({
        revision_intervals: ladder.value,
        desired_retention: Number(f.get("retention")),
      });
      toast.success("Review settings saved");
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }
  return (
    <Section title="Review" description="Spaced repetition for cards and completed topics.">
      <form onSubmit={submit} className="grid gap-4">
        <Field
          id="s-intervals"
          label="Topic revision intervals (days)"
          hint="Each revision moves along this ladder: low recall steps back, high recall skips ahead."
          error={error}
        >
          <Input
            id="s-intervals"
            name="intervals"
            defaultValue={data.revision_intervals.join(", ")}
            aria-invalid={!!error}
            aria-describedby={error ? "s-intervals-error" : undefined}
            inputMode="numeric"
          />
        </Field>
        <Field id="s-retention" label="Card recall target" hint="Higher means cards come back sooner and more often.">
          <Select id="s-retention" name="retention" defaultValue={String(data.desired_retention)}>
            {RETENTION.map((r) => (
              <option key={r} value={r}>
                {Math.round(r * 100)}%{r === 0.9 ? " (recommended)" : ""}
              </option>
            ))}
          </Select>
        </Field>
        <div className="flex justify-end">
          <Button type="submit" loading={update.isPending}>
            Save review settings
          </Button>
        </div>
      </form>
    </Section>
  );
}

function Availability() {
  const { data, isLoading } = useAvailability();
  const save = useSaveAvailability();
  const [draft, setDraft] = useState<{ base: unknown; windows: Window[] } | null>(null);
  const windows: Window[] =
    draft && draft.base === data
      ? draft.windows
      : (data ?? []).map((w) => ({
          weekday: w.weekday,
          start_time: w.start_time.slice(0, 5),
          end_time: w.end_time.slice(0, 5),
          purpose: w.purpose,
        }));
  const edit = (next: Window[]) => setDraft({ base: data, windows: next });
  const overlap = findOverlap(windows);
  const [error, setError] = useState<string | null>(null);

  if (isLoading) return <Skeleton className="h-64" />;

  return (
    <Section
      title="Weekly availability"
      description={`When you're available for focused work, in your timezone. Free time = these windows minus busy events. ${minutesLabel(totalMinutes(windows))} per week.`}
    >
      <div className="space-y-3">
        {WEEKDAYS.map((name, day) => {
          const rows = windows.map((w, i) => ({ w, i })).filter(({ w }) => w.weekday === day);
          return (
            <div
              key={name}
              className="flex flex-col gap-2 border-b border-border pb-3 last:border-0 sm:flex-row sm:items-start"
            >
              <div className="flex w-32 shrink-0 items-center gap-2 pt-1.5">
                <span className="text-sm font-medium">{name}</span>
                {!rows.length ? <Badge>Rest</Badge> : null}
              </div>
              <div className="flex flex-1 flex-col gap-2">
                {rows.map(({ w, i }) => (
                  <div key={i} className="flex flex-wrap items-center gap-2">
                    <Input
                      aria-label={`${name} window start`}
                      type="time"
                      className="w-28"
                      value={w.start_time}
                      onChange={(e) =>
                        edit(windows.map((x, j) => (j === i ? { ...x, start_time: e.target.value } : x)))
                      }
                    />
                    <span className="text-muted">–</span>
                    <Input
                      aria-label={`${name} window end`}
                      type="time"
                      className="w-28"
                      value={w.end_time}
                      onChange={(e) => edit(windows.map((x, j) => (j === i ? { ...x, end_time: e.target.value } : x)))}
                    />
                    <Select
                      aria-label={`${name} window purpose`}
                      className="w-36"
                      value={w.purpose ?? "general"}
                      onChange={(e) =>
                        edit(
                          windows.map((x, j) => (j === i ? { ...x, purpose: e.target.value as Window["purpose"] } : x)),
                        )
                      }
                    >
                      <option value="general">General</option>
                      <option value="deep_work">Deep work</option>
                      <option value="study">Study</option>
                    </Select>
                    <Button
                      size="icon"
                      variant="ghost"
                      aria-label={`Remove ${name} window`}
                      onClick={() => edit(windows.filter((_, j) => j !== i))}
                    >
                      <Trash2 className="size-4" />
                    </Button>
                  </div>
                ))}
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() =>
                      edit([...windows, { weekday: day, start_time: "09:00", end_time: "12:00", purpose: "general" }])
                    }
                  >
                    <Plus className="size-3.5" /> Add window
                  </Button>
                  {rows.length && day < 4 ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() =>
                        edit(
                          copyDay(
                            windows,
                            day,
                            [0, 1, 2, 3, 4].filter((d) => d !== day),
                          ),
                        )
                      }
                    >
                      <Copy className="size-3.5" /> Copy to weekdays
                    </Button>
                  ) : null}
                </div>
              </div>
            </div>
          );
        })}
        {overlap !== null ? <ErrorNote message={`Windows overlap on ${WEEKDAYS[overlap]}.`} /> : null}
        {error ? <ErrorNote message={error} /> : null}
        <div className="flex justify-end">
          <Button
            disabled={overlap !== null || windows.some((w) => w.end_time <= w.start_time)}
            loading={save.isPending}
            onClick={async () => {
              setError(null);
              try {
                await save.mutateAsync(windows);
                setDraft(null);
                toast.success("Availability saved");
              } catch (err) {
                setError(errorMessage(err));
              }
            }}
          >
            Save availability
          </Button>
        </div>
      </div>
    </Section>
  );
}

const COLORS = ["#8a6d3b", "#3f6b5c", "#4a5f7e", "#7a4a4a", "#6b5b7b", "#a0703f", "#5f7a52", "#6b6560"];

function Areas() {
  const { data } = useAreas();
  const { create, update, remove } = useAreaMutations();
  const [name, setName] = useState("");
  const [color, setColor] = useState(COLORS[0]!);
  async function add(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    await create.mutateAsync({ name: name.trim(), color });
    setName("");
  }
  return (
    <Section
      title="Life areas"
      description="Mathematics, Programming, Fitness… used to categorise goals, tasks and events."
    >
      <ul className="mb-3 space-y-1.5">
        {data?.map((a) => (
          <li key={a.id} className="flex items-center gap-2">
            <span className="size-3 rounded-full" style={{ background: a.color ?? "var(--muted)" }} aria-hidden />
            <span className={`flex-1 text-sm ${a.archived_at ? "text-muted line-through" : ""}`}>{a.name}</span>
            <Button size="sm" variant="ghost" onClick={() => update.mutate({ id: a.id, archived: !a.archived_at })}>
              {a.archived_at ? "Restore" : "Archive"}
            </Button>
            <Button size="icon" variant="ghost" aria-label={`Delete ${a.name}`} onClick={() => remove.mutate(a.id)}>
              <Trash2 className="size-4" />
            </Button>
          </li>
        ))}
      </ul>
      <form onSubmit={add} className="flex flex-wrap items-center gap-2">
        <Input
          aria-label="New area name"
          placeholder="New area"
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="min-w-40 flex-1"
        />
        <div className="flex gap-1" role="radiogroup" aria-label="Area colour">
          {COLORS.map((c) => (
            <button
              key={c}
              type="button"
              role="radio"
              aria-checked={color === c}
              aria-label={c}
              onClick={() => setColor(c)}
              className={`size-5 rounded-full ${color === c ? "ring-2 ring-ring ring-offset-2 ring-offset-surface" : ""}`}
              style={{ background: c }}
            />
          ))}
        </div>
        <Button type="submit" variant="secondary" loading={create.isPending}>
          Add
        </Button>
      </form>
    </Section>
  );
}

function Tags() {
  const { data } = useTags();
  const { create, remove } = useTagMutations();
  const [name, setName] = useState("");
  async function add(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    await create.mutateAsync({ name: name.trim() });
    setName("");
  }
  return (
    <Section title="Tags" description="Free-form labels for tasks.">
      <div className="mb-3 flex flex-wrap gap-1.5">
        {data?.length ? (
          data.map((t) => (
            <span
              key={t.id}
              className="inline-flex items-center gap-1 rounded-full border border-border px-2.5 py-0.5 text-xs"
            >
              {titleCase(t.name)}
              <button
                aria-label={`Delete tag ${t.name}`}
                className="text-muted hover:text-danger"
                onClick={() => remove.mutate(t.id)}
              >
                ×
              </button>
            </span>
          ))
        ) : (
          <p className="text-xs text-muted">No tags yet.</p>
        )}
      </div>
      <form onSubmit={add} className="flex gap-2">
        <Input aria-label="New tag" placeholder="New tag" value={name} onChange={(e) => setName(e.target.value)} />
        <Button type="submit" variant="secondary" loading={create.isPending}>
          Add
        </Button>
      </form>
    </Section>
  );
}
