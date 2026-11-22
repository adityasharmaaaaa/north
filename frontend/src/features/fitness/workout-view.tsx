"use client";

import { ArrowLeft, Check, Copy, Flag, History, Plus, Trash2, Trophy } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Skeleton } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { useTimezone } from "@/features/me/api";
import { api, errorMessage, unwrap } from "@/lib/api/client";
import { fmtDate, fmtTime } from "@/lib/time";

import {
  useExercises,
  useFitnessMutations,
  useWorkout,
  type WorkoutDetail,
  type WorkoutExercise,
  type WorkoutSet,
} from "./api";
import {
  draftToSet,
  fmtDuration,
  MUSCLE_LABELS,
  nextSetDraft,
  RECORD_LABELS,
  remainingFromLastTime,
  setLabel,
  trim,
  type SetDraft,
} from "./format";

export function WorkoutView({ id }: { id: string }) {
  const workout = useWorkout(id);
  if (workout.error) return <ErrorNote message={errorMessage(workout.error)} />;
  if (!workout.data) return <Skeleton className="h-96" />;
  return <Workout w={workout.data} />;
}

function announceRecords(s: WorkoutSet, exerciseName: string) {
  if (s.records.length)
    toast.success(`New record on ${exerciseName}: ${s.records.map((r) => RECORD_LABELS[r]).join(", ")}`);
}

function Workout({ w }: { w: WorkoutDetail }) {
  const tz = useTimezone();
  const router = useRouter();
  const { updateWorkout, deleteWorkout } = useFitnessMutations();
  const [extra, setExtra] = useState<string[]>([]);
  const exercises = useExercises();
  const shown = new Set(w.exercises.map((b) => b.exercise.id));
  // Exercises picked here but without a set yet (they come back from the server once logged).
  const pending = extra.filter((e) => !shown.has(e));

  async function finish() {
    try {
      await updateWorkout.mutateAsync({ id: w.id, ended_at: new Date().toISOString() });
      toast.success(`${w.name} done · ${w.set_count} sets`);
      router.push("/fitness");
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  async function remove() {
    if (!window.confirm(`Delete “${w.name}” and its ${w.set_count} sets?`)) return;
    await deleteWorkout.mutateAsync(w.id);
    router.push("/fitness");
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Link href="/fitness" className="mb-2 inline-flex items-center gap-1 text-xs text-muted hover:text-text">
            <ArrowLeft className="size-3.5" aria-hidden /> Fitness
          </Link>
          <h1 className="font-display text-2xl font-medium tracking-tight">{w.name}</h1>
          <p className="mt-1 text-sm text-muted tabular-nums">
            {fmtDate(w.started_at, tz)} · {fmtTime(w.started_at, tz)}
            {w.ended_at ? `–${fmtTime(w.ended_at, tz)}` : " · in progress"} · {w.set_count} sets ·{" "}
            {trim(w.volume_kg, 0)} kg
            {w.record_count ? ` · ${w.record_count} record${w.record_count === 1 ? "" : "s"}` : ""}
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="ghost" size="icon" aria-label="Delete workout" onClick={remove}>
            <Trash2 className="size-4" aria-hidden />
          </Button>
          {w.ended_at ? null : (
            <Button onClick={finish} loading={updateWorkout.isPending}>
              <Flag className="size-4" aria-hidden /> Finish workout
            </Button>
          )}
        </div>
      </div>

      {w.exercises.map((b) => (
        <ExerciseBlock key={b.exercise.id} workoutId={w.id} block={b} />
      ))}
      {pending.map((exId) => {
        const ex = exercises.data?.find((e) => e.id === exId);
        return ex ? (
          <ExerciseBlock
            key={exId}
            workoutId={w.id}
            block={{
              exercise: ex,
              sets: [],
              last_time: null,
              target_sets: null,
              target_reps: null,
              target_weight_kg: null,
            }}
            isNew
          />
        ) : null;
      })}

      <AddExercise exclude={new Set([...shown, ...pending])} onAdd={(exId) => setExtra((x) => [...x, exId])} />
      <WorkoutNotes w={w} />
    </div>
  );
}

function ExerciseBlock({ workoutId, block, isNew }: { workoutId: string; block: WorkoutExercise; isNew?: boolean }) {
  const { addSet, deleteSet } = useFitnessMutations();
  const [last, setLast] = useState(block.last_time ?? null);
  const remaining = useMemo(() => remainingFromLastTime({ ...block, last_time: last }), [block, last]);
  const target = block.target_sets;
  const ex = block.exercise;

  // A newly added exercise has no "last time" from the workout payload yet: fetch it.
  useEffect(() => {
    if (!isNew) return;
    let live = true;
    void unwrap(api.GET("/api/v1/fitness/exercises/{exercise_id}", { params: { path: { exercise_id: ex.id } } })).then(
      (d) => {
        if (live) setLast(d.last_time ?? null);
      },
    );
    return () => {
      live = false;
    };
  }, [isNew, ex.id]);

  async function copyLastTime() {
    for (const s of remaining) {
      const out = await addSet.mutateAsync({
        workoutId,
        exercise_id: ex.id,
        reps: s.reps,
        weight_kg: s.weight_kg,
        duration_s: s.duration_s,
        rpe: s.rpe,
      });
      announceRecords(out, ex.name);
    }
  }

  return (
    <Card>
      <CardHeader
        title={ex.name}
        description={[
          MUSCLE_LABELS[ex.muscle_group],
          target
            ? `Target ${target} × ${block.target_reps ?? "?"}${block.target_weight_kg ? ` @ ${trim(block.target_weight_kg, 2)} kg` : ""}`
            : null,
        ]
          .filter(Boolean)
          .join(" · ")}
        action={
          remaining.length ? (
            <Button size="sm" variant="secondary" onClick={copyLastTime} loading={addSet.isPending}>
              <Copy className="size-3.5" aria-hidden /> Same as last time
            </Button>
          ) : null
        }
      />
      <CardBody className="space-y-3">
        {last ? (
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
            <History className="size-3.5" aria-hidden />
            <span>Last time ({last.day}):</span>
            <span className="tabular-nums">{last.sets.map(setLabel).join(", ")}</span>
          </p>
        ) : null}
        {block.sets.length ? (
          <ol className="space-y-1">
            {block.sets.map((s, i) => (
              <li key={s.id} className="flex items-center gap-2 text-sm">
                <span className="w-12 shrink-0 text-xs text-muted">Set {i + 1}</span>
                <Check className="size-3.5 shrink-0 text-success" aria-hidden />
                <span className="tabular-nums">{setLabel(s)}</span>
                {s.records.map((r) => (
                  <Badge key={r} tone="success">
                    <Trophy className="size-3" aria-hidden /> {RECORD_LABELS[r]}
                  </Badge>
                ))}
                <Button
                  size="icon"
                  variant="ghost"
                  className="ml-auto size-7"
                  aria-label={`Delete set ${i + 1} of ${ex.name}`}
                  onClick={() => deleteSet.mutate(s.id)}
                >
                  <Trash2 className="size-3.5" aria-hidden />
                </Button>
              </li>
            ))}
          </ol>
        ) : null}
        {/* Remounted after each logged set (or when last time arrives) so the next set is prefilled. */}
        <SetEntry
          key={`${block.sets.length}-${last?.workout_id ?? ""}`}
          workoutId={workoutId}
          block={{ ...block, last_time: last }}
        />
      </CardBody>
    </Card>
  );
}

/** The next set, prefilled; one tap logs it. */
function SetEntry({ workoutId, block }: { workoutId: string; block: WorkoutExercise }) {
  const ex = block.exercise;
  const n = block.sets.length;
  const [draft, setDraft] = useState<SetDraft>(() => nextSetDraft(block));
  const [error, setError] = useState<string | null>(null);
  const { addSet } = useFitnessMutations();

  async function submit(e: FormEvent) {
    e.preventDefault();
    const parsed = draftToSet(draft, ex.kind);
    if (!parsed.ok) return setError(parsed.error);
    setError(null);
    try {
      const out = await addSet.mutateAsync({ workoutId, exercise_id: ex.id, ...parsed.body });
      announceRecords(out, ex.name);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  const pre = `set-${ex.id}`;
  const timed = ex.kind === "cardio";
  return (
    <form onSubmit={submit} className="flex flex-wrap items-end gap-2 border-t border-border pt-3">
      <span className="mb-2 w-12 shrink-0 text-xs text-muted">Set {n + 1}</span>
      {timed ? null : (
        <Field id={`${pre}-reps`} label="Reps" className="w-20">
          <Input
            id={`${pre}-reps`}
            inputMode="numeric"
            value={draft.reps}
            onChange={(e) => setDraft({ ...draft, reps: e.target.value })}
          />
        </Field>
      )}
      {timed ? null : (
        <Field id={`${pre}-kg`} label={ex.kind === "bodyweight" ? "Added kg" : "kg"} className="w-24">
          <Input
            id={`${pre}-kg`}
            inputMode="decimal"
            value={draft.weight}
            onChange={(e) => setDraft({ ...draft, weight: e.target.value })}
          />
        </Field>
      )}
      {timed || ex.muscle_group === "core" ? (
        <Field id={`${pre}-time`} label="Time" className="w-24">
          <Input
            id={`${pre}-time`}
            value={draft.duration}
            placeholder={timed ? "20:00" : "1:00"}
            onChange={(e) => setDraft({ ...draft, duration: e.target.value })}
          />
        </Field>
      ) : null}
      <Button type="submit" size="sm" className="mb-0.5" loading={addSet.isPending}>
        <Plus className="size-3.5" aria-hidden /> Log set
      </Button>
      {error ? (
        <p role="alert" className="w-full text-xs text-danger">
          {error}
        </p>
      ) : null}
    </form>
  );
}

function AddExercise({ exclude, onAdd }: { exclude: Set<string>; onAdd: (id: string) => void }) {
  const exercises = useExercises();
  const [pick, setPick] = useState("");
  const options = (exercises.data ?? []).filter((e) => !exclude.has(e.id));
  const groups = Object.entries(MUSCLE_LABELS)
    .map(([g, label]) => ({ label, items: options.filter((e) => e.muscle_group === g) }))
    .filter((g) => g.items.length);
  return (
    <form
      className="flex flex-wrap items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (pick) onAdd(pick);
        setPick("");
      }}
    >
      <Field id="add-exercise" label="Add an exercise" className="min-w-56 flex-1 sm:flex-none">
        <Select id="add-exercise" value={pick} onChange={(e) => setPick(e.target.value)}>
          <option value="">Choose…</option>
          {groups.map((g) => (
            <optgroup key={g.label} label={g.label}>
              {g.items.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.name}
                </option>
              ))}
            </optgroup>
          ))}
        </Select>
      </Field>
      <Button type="submit" variant="secondary" disabled={!pick}>
        <Plus className="size-4" aria-hidden /> Add
      </Button>
    </form>
  );
}

function WorkoutNotes({ w }: { w: WorkoutDetail }) {
  const [notes, setNotes] = useState(w.notes ?? "");
  const { updateWorkout } = useFitnessMutations();
  const dirty = notes !== (w.notes ?? "");
  return (
    <Card>
      <CardBody className="space-y-2">
        <Field id="workout-notes" label="Notes">
          <Textarea id="workout-notes" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
        {dirty ? (
          <div className="flex justify-end">
            <Button
              size="sm"
              loading={updateWorkout.isPending}
              onClick={() => updateWorkout.mutate({ id: w.id, notes: notes.trim() || null })}
            >
              Save notes
            </Button>
          </div>
        ) : null}
        {w.ended_at ? (
          <p className="text-xs text-muted">
            Took {fmtDuration((Date.parse(w.ended_at) - Date.parse(w.started_at)) / 1000)}
          </p>
        ) : null}
      </CardBody>
    </Card>
  );
}
