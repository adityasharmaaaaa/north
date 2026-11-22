import type { S } from "@/lib/api/client";

/** "4:58" (m:ss) or "1:02:03" (h:mm:ss). */
export function fmtDuration(seconds: number): string {
  const s = Math.round(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

/** Parse "25" (minutes), "25:30" (m:ss) or "1:02:03" (h:mm:ss) into seconds. */
export function parseDuration(text: string): number | null {
  const t = text.trim();
  if (!/^\d+(:\d{1,2}){0,2}$/.test(t)) return null;
  const parts = t.split(":").map(Number);
  if (parts.slice(1).some((p) => p >= 60)) return null;
  const s = parts.length === 1 ? parts[0]! * 60 : parts.reduce((acc, p) => acc * 60 + p, 0);
  return s > 0 ? s : null;
}

export function fmtPace(secondsPerKm: number): string {
  return `${fmtDuration(secondsPerKm)} /km`;
}

export function fmtKm(metres: number): string {
  return `${trim(metres / 1000, 2)} km`;
}

export function fmtKg(kg: number | null | undefined): string {
  return kg == null ? "—" : `${trim(kg, 2)} kg`;
}

/** A number without trailing zeros: 82.50 -> "82.5", 80 -> "80". */
export function trim(n: number, digits = 1): string {
  return String(Number(n.toFixed(digits)));
}

export const RECORD_LABELS: Record<string, string> = {
  weight: "Heaviest",
  e1rm: "Best 1RM",
  reps: "Most reps",
  "1k": "Fastest 1 km",
  "5k": "Fastest 5 km",
  "10k": "Fastest 10 km",
};

export const MUSCLE_LABELS: Record<S["MuscleGroup"], string> = {
  chest: "Chest",
  back: "Back",
  shoulders: "Shoulders",
  arms: "Arms",
  legs: "Legs",
  core: "Core",
  full_body: "Full body",
  cardio: "Cardio",
};

export const KIND_LABELS: Record<S["ExerciseKind"], string> = {
  strength: "Weights",
  bodyweight: "Bodyweight",
  cardio: "Cardio",
};

/** A set as typed: reps, kg and (for cardio or holds) a duration. */
export interface SetDraft {
  reps: string;
  weight: string;
  duration: string;
}

const toDraft = (s: { reps?: number | null; weight_kg?: number | null; duration_s?: number | null }): SetDraft => ({
  reps: s.reps != null ? String(s.reps) : "",
  weight: s.weight_kg != null ? trim(s.weight_kg, 2) : "",
  duration: s.duration_s != null ? fmtDuration(s.duration_s) : "",
});

/** The next set, prefilled: the same set from last time, else the set just logged, else the
 * routine's target, else last time's final set. Each set is typed once. */
export function nextSetDraft(block: S["WorkoutExercise"]): SetDraft {
  const i = block.sets.length;
  const last = block.last_time?.sets ?? [];
  if (last[i]) return toDraft(last[i]);
  const prev = block.sets[block.sets.length - 1];
  if (prev) return toDraft(prev);
  if (block.target_reps != null || block.target_weight_kg != null)
    return toDraft({ reps: block.target_reps, weight_kg: block.target_weight_kg });
  const end = last[last.length - 1];
  return end ? toDraft(end) : { reps: "", weight: "", duration: "" };
}

/** Last time's sets not yet matched by this workout (for "Same as last time"). */
export function remainingFromLastTime(block: S["WorkoutExercise"]): S["SetOut"][] {
  return (block.last_time?.sets ?? []).slice(block.sets.length);
}

/** Turn a draft into the request body, or an error message. */
export function draftToSet(
  d: SetDraft,
  kind: S["ExerciseKind"],
): { ok: true; body: Omit<S["SetCreate"], "exercise_id"> } | { ok: false; error: string } {
  const reps = d.reps.trim() ? Number(d.reps) : null;
  const weight = d.weight.trim() ? Number(d.weight) : null;
  const duration = d.duration.trim() ? parseDuration(d.duration) : null;
  if (reps != null && (!Number.isInteger(reps) || reps < 0)) return { ok: false, error: "Reps are a whole number." };
  if (weight != null && (!Number.isFinite(weight) || weight < 0)) return { ok: false, error: "Weight is in kg." };
  if (d.duration.trim() && duration == null) return { ok: false, error: "Time is m:ss." };
  if (reps == null && duration == null)
    return { ok: false, error: kind === "cardio" ? "Enter a time." : "Enter reps." };
  return { ok: true, body: { reps, weight_kg: weight, duration_s: duration } };
}

export function setLabel(s: S["SetOut"]): string {
  const parts: string[] = [];
  if (s.reps != null) parts.push(s.weight_kg ? `${s.reps} × ${trim(s.weight_kg, 2)} kg` : `${s.reps} reps`);
  if (s.duration_s != null) parts.push(fmtDuration(s.duration_s));
  if (s.rpe != null) parts.push(`RPE ${trim(s.rpe)}`);
  return parts.join(" · ");
}

/** 0..1 of a target, or null when there's no target. */
export function share(value: number, target: number | null | undefined): number | null {
  return target ? Math.min(1, value / target) : null;
}

/** Sleep minutes as "7h 15m". */
export function fmtSleep(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m ? `${h}h ${m}m` : `${h}h`;
}
