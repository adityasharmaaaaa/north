"use client";

import { Archive, ArrowDown, ArrowUp, Pencil, Plus, Trash2, X } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState, ErrorNote, Skeleton } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { errorMessage, type S } from "@/lib/api/client";

import { useExercises, useFitnessMutations, useRoutines, type Exercise, type Routine } from "./api";
import { KIND_LABELS, MUSCLE_LABELS, trim } from "./format";

export function Library() {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Routines />
      <Exercises />
    </div>
  );
}

function Routines() {
  const routines = useRoutines();
  const { deleteRoutine } = useFitnessMutations();
  const [editing, setEditing] = useState<Routine | "new" | null>(null);
  return (
    <Card>
      <CardHeader
        title="Routines"
        description="A list of exercises with target sets, reps and weight"
        action={
          <Button size="sm" onClick={() => setEditing("new")}>
            <Plus className="size-3.5" aria-hidden /> New routine
          </Button>
        }
      />
      <CardBody>
        {routines.error ? <ErrorNote message={errorMessage(routines.error)} /> : null}
        {routines.isLoading ? (
          <Skeleton className="h-32" />
        ) : routines.data?.length ? (
          <ul className="divide-y divide-border">
            {routines.data.map((r) => (
              <li key={r.id} className="flex items-start gap-3 py-2.5">
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">{r.name}</p>
                  <p className="truncate text-xs text-muted">
                    {r.exercises
                      .map((i) => `${i.exercise.name} ${i.target_sets}×${i.target_reps ?? "?"}`)
                      .join(" · ") || "No exercises"}
                  </p>
                  {r.last_done ? <p className="text-xs text-muted">Last done {r.last_done}</p> : null}
                </div>
                <Button
                  size="icon"
                  variant="ghost"
                  className="size-8"
                  aria-label={`Edit ${r.name}`}
                  onClick={() => setEditing(r)}
                >
                  <Pencil className="size-3.5" aria-hidden />
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  className="size-8"
                  aria-label={`Delete ${r.name}`}
                  onClick={() => {
                    if (window.confirm(`Delete the routine “${r.name}”? Workouts done from it are kept.`))
                      deleteRoutine.mutate(r.id);
                  }}
                >
                  <Trash2 className="size-3.5" aria-hidden />
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState title="No routines yet" description="Save your usual sessions, like Push, Pull and Legs." />
        )}
      </CardBody>
      <Dialog
        open={editing != null}
        onOpenChange={(o) => !o && setEditing(null)}
        title={editing === "new" ? "New routine" : "Edit routine"}
        className="max-w-2xl"
      >
        {editing ? (
          <RoutineForm routine={editing === "new" ? undefined : editing} onDone={() => setEditing(null)} />
        ) : null}
      </Dialog>
    </Card>
  );
}

type Item = { exercise_id: string; target_sets: string; target_reps: string; target_weight_kg: string };

function RoutineForm({ routine, onDone }: { routine?: Routine; onDone: () => void }) {
  const exercises = useExercises();
  const { createRoutine, updateRoutine } = useFitnessMutations();
  const m = routine ? updateRoutine : createRoutine;
  const [name, setName] = useState(routine?.name ?? "");
  const [notes, setNotes] = useState(routine?.notes ?? "");
  const [items, setItems] = useState<Item[]>(
    routine?.exercises.map((i) => ({
      exercise_id: i.exercise.id,
      target_sets: String(i.target_sets),
      target_reps: i.target_reps != null ? String(i.target_reps) : "",
      target_weight_kg: i.target_weight_kg != null ? trim(i.target_weight_kg, 2) : "",
    })) ?? [],
  );
  const [pick, setPick] = useState("");
  const byId = new Map((exercises.data ?? []).map((e) => [e.id, e]));

  const patch = (i: number, p: Partial<Item>) => setItems(items.map((x, j) => (j === i ? { ...x, ...p } : x)));
  const move = (i: number, d: -1 | 1) => {
    const to = i + d;
    if (to < 0 || to >= items.length) return;
    const next = [...items];
    [next[i], next[to]] = [next[to]!, next[i]!];
    setItems(next);
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = {
      name: name.trim(),
      notes: notes.trim() || null,
      exercises: items.map((i) => ({
        exercise_id: i.exercise_id,
        target_sets: Number(i.target_sets) || 3,
        target_reps: i.target_reps ? Number(i.target_reps) : null,
        target_weight_kg: i.target_weight_kg ? Number(i.target_weight_kg) : null,
      })),
    };
    try {
      if (routine) await updateRoutine.mutateAsync({ id: routine.id, ...body });
      else await createRoutine.mutateAsync(body);
      onDone();
    } catch {
      // shown below
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {m.error ? <ErrorNote message={errorMessage(m.error)} /> : null}
      <Field id="r-name" label="Name">
        <Input id="r-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Push day" required />
      </Field>
      {items.length ? (
        <ol className="space-y-2">
          {items.map((it, i) => {
            const ex = byId.get(it.exercise_id);
            const pre = `r-item-${i}`;
            return (
              <li
                key={`${it.exercise_id}-${i}`}
                className="flex flex-wrap items-end gap-2 rounded-md border border-border p-2"
              >
                <span className="mb-2 min-w-32 flex-1 truncate text-sm">{ex?.name ?? "Exercise"}</span>
                <Field id={`${pre}-sets`} label="Sets" className="w-16">
                  <Input
                    id={`${pre}-sets`}
                    inputMode="numeric"
                    value={it.target_sets}
                    onChange={(e) => patch(i, { target_sets: e.target.value })}
                  />
                </Field>
                <Field id={`${pre}-reps`} label="Reps" className="w-16">
                  <Input
                    id={`${pre}-reps`}
                    inputMode="numeric"
                    value={it.target_reps}
                    onChange={(e) => patch(i, { target_reps: e.target.value })}
                  />
                </Field>
                <Field id={`${pre}-kg`} label="kg" className="w-20">
                  <Input
                    id={`${pre}-kg`}
                    inputMode="decimal"
                    value={it.target_weight_kg}
                    onChange={(e) => patch(i, { target_weight_kg: e.target.value })}
                  />
                </Field>
                <div className="flex">
                  <Button
                    size="icon"
                    variant="ghost"
                    className="size-8"
                    aria-label={`Move ${ex?.name} up`}
                    onClick={() => move(i, -1)}
                  >
                    <ArrowUp className="size-3.5" aria-hidden />
                  </Button>
                  <Button
                    size="icon"
                    variant="ghost"
                    className="size-8"
                    aria-label={`Move ${ex?.name} down`}
                    onClick={() => move(i, 1)}
                  >
                    <ArrowDown className="size-3.5" aria-hidden />
                  </Button>
                  <Button
                    size="icon"
                    variant="ghost"
                    className="size-8"
                    aria-label={`Remove ${ex?.name}`}
                    onClick={() => setItems(items.filter((_, j) => j !== i))}
                  >
                    <X className="size-3.5" aria-hidden />
                  </Button>
                </div>
              </li>
            );
          })}
        </ol>
      ) : null}
      <div className="flex items-end gap-2">
        <Field id="r-add" label="Add exercise" className="flex-1">
          <Select id="r-add" value={pick} onChange={(e) => setPick(e.target.value)}>
            <option value="">Choose…</option>
            {(exercises.data ?? []).map((e) => (
              <option key={e.id} value={e.id}>
                {e.name} ({MUSCLE_LABELS[e.muscle_group]})
              </option>
            ))}
          </Select>
        </Field>
        <Button
          variant="secondary"
          disabled={!pick}
          onClick={() => {
            setItems([...items, { exercise_id: pick, target_sets: "3", target_reps: "", target_weight_kg: "" }]);
            setPick("");
          }}
        >
          <Plus className="size-4" aria-hidden /> Add
        </Button>
      </div>
      <Field id="r-notes" label="Notes">
        <Textarea id="r-notes" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </Field>
      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onDone}>
          Cancel
        </Button>
        <Button type="submit" loading={m.isPending} disabled={!name.trim()}>
          Save routine
        </Button>
      </div>
    </form>
  );
}

function Exercises() {
  const exercises = useExercises();
  const { createExercise, updateExercise } = useFitnessMutations();
  const [name, setName] = useState("");
  const [group, setGroup] = useState<S["MuscleGroup"]>("chest");
  const [kind, setKind] = useState<S["ExerciseKind"]>("strength");

  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await createExercise.mutateAsync({ name: name.trim(), muscle_group: group, kind });
      toast.success(`Added ${name.trim()}`);
      setName("");
    } catch {
      // shown below
    }
  }

  const groups = Object.entries(MUSCLE_LABELS)
    .map(([g, label]) => ({ label, items: (exercises.data ?? []).filter((e) => e.muscle_group === g) }))
    .filter((g) => g.items.length);

  return (
    <Card>
      <CardHeader title="Exercises" description="Your library; archive the ones you no longer do" />
      <CardBody className="space-y-4">
        <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
          <Field id="ex-name" label="New exercise" className="min-w-40 flex-1">
            <Input id="ex-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Face pull" />
          </Field>
          <Field id="ex-group" label="Muscle group">
            <Select id="ex-group" value={group} onChange={(e) => setGroup(e.target.value as S["MuscleGroup"])}>
              {Object.entries(MUSCLE_LABELS).map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </Select>
          </Field>
          <Field id="ex-kind" label="Type">
            <Select id="ex-kind" value={kind} onChange={(e) => setKind(e.target.value as S["ExerciseKind"])}>
              {Object.entries(KIND_LABELS).map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </Select>
          </Field>
          <Button type="submit" loading={createExercise.isPending} disabled={!name.trim()}>
            Add
          </Button>
        </form>
        {createExercise.error ? <ErrorNote message={errorMessage(createExercise.error)} /> : null}
        {exercises.isLoading ? (
          <Skeleton className="h-40" />
        ) : (
          <div className="space-y-3">
            {groups.map((g) => (
              <section key={g.label} aria-label={g.label}>
                <h3 className="mb-1 text-xs font-semibold text-muted">{g.label}</h3>
                <ul className="flex flex-wrap gap-1.5">
                  {g.items.map((e) => (
                    <ExerciseChip
                      key={e.id}
                      exercise={e}
                      onArchive={() => updateExercise.mutate({ id: e.id, archived: true })}
                    />
                  ))}
                </ul>
              </section>
            ))}
          </div>
        )}
      </CardBody>
    </Card>
  );
}

function ExerciseChip({ exercise: e, onArchive }: { exercise: Exercise; onArchive: () => void }) {
  return (
    <li className="inline-flex items-center gap-1 rounded-full border border-border bg-surface py-0.5 pr-0.5 pl-2.5 text-xs">
      <span>{e.name}</span>
      {e.set_count ? <span className="text-muted tabular-nums">· {e.set_count}</span> : null}
      <button
        type="button"
        onClick={onArchive}
        aria-label={`Archive ${e.name}`}
        className="rounded-full p-1 text-muted hover:bg-surface-2 hover:text-text"
      >
        <Archive className="size-3" aria-hidden />
      </button>
    </li>
  );
}
