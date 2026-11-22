import uuid
from datetime import date, datetime
from typing import Self

from pydantic import Field, field_validator, model_validator

from app.modules.fitness.models import ExerciseKind, MuscleGroup
from app.modules.goals.schemas import GoalRef
from app.shared.schemas import Schema

# --- exercises -------------------------------------------------------------------------


class ExerciseCreate(Schema):
    name: str = Field(min_length=1, max_length=80)
    muscle_group: MuscleGroup
    kind: ExerciseKind = ExerciseKind.strength


class ExercisePatch(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    muscle_group: MuscleGroup | None = None
    kind: ExerciseKind | None = None
    archived: bool | None = None


class RecordsOut(Schema):
    max_weight_kg: float | None = None
    best_e1rm_kg: float | None = None
    max_reps: int | None = None


class ExerciseOut(Schema):
    id: uuid.UUID
    name: str
    muscle_group: MuscleGroup
    kind: ExerciseKind
    archived_at: datetime | None
    # How many sets were ever logged (sorts the picker by use).
    set_count: int = 0


class SetOut(Schema):
    id: uuid.UUID
    workout_id: uuid.UUID
    exercise_id: uuid.UUID
    position: int
    reps: int | None
    weight_kg: float | None
    rpe: float | None
    duration_s: int | None
    # Records this set broke when it was logged ("weight", "e1rm", "reps").
    records: list[str] = []


class LastTime(Schema):
    """The sets of the most recent earlier workout with this exercise."""

    workout_id: uuid.UUID
    day: date
    sets: list[SetOut]


class ExerciseDetail(Schema):
    exercise: ExerciseOut
    records: RecordsOut
    last_time: LastTime | None = None


# --- routines --------------------------------------------------------------------------


class RoutineItemIn(Schema):
    exercise_id: uuid.UUID
    target_sets: int = Field(default=3, ge=1, le=20)
    target_reps: int | None = Field(default=None, ge=1, le=1000)
    target_weight_kg: float | None = Field(default=None, ge=0, le=1000)


class RoutineCreate(Schema):
    name: str = Field(min_length=1, max_length=80)
    notes: str | None = Field(default=None, max_length=2000)
    exercises: list[RoutineItemIn] = Field(default=[], max_length=30)


class RoutinePatch(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    notes: str | None = Field(default=None, max_length=2000)
    # Replaces the whole list when given.
    exercises: list[RoutineItemIn] | None = Field(default=None, max_length=30)
    archived: bool | None = None


class RoutineItemOut(Schema):
    exercise: ExerciseOut
    target_sets: int
    target_reps: int | None
    target_weight_kg: float | None


class RoutineOut(Schema):
    id: uuid.UUID
    name: str
    notes: str | None
    archived_at: datetime | None
    exercises: list[RoutineItemOut] = []
    last_done: date | None = None


# --- workouts --------------------------------------------------------------------------


class WorkoutCreate(Schema):
    routine_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=80)
    # Defaults to now; a past start logs a workout after the fact.
    started_at: datetime | None = None
    ended_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=4000)


class WorkoutPatch(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    started_at: datetime | None = None
    ended_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=4000)


class SetCreate(Schema):
    exercise_id: uuid.UUID
    reps: int | None = Field(default=None, ge=0, le=1000)
    weight_kg: float | None = Field(default=None, ge=0, le=1000)
    rpe: float | None = Field(default=None, ge=1, le=10)
    duration_s: int | None = Field(default=None, gt=0, le=24 * 3600)

    @model_validator(mode="after")
    def _something(self) -> Self:
        if self.reps is None and self.duration_s is None:
            raise ValueError("a set needs reps or a duration")
        return self


class SetPatch(Schema):
    reps: int | None = Field(default=None, ge=0, le=1000)
    weight_kg: float | None = Field(default=None, ge=0, le=1000)
    rpe: float | None = Field(default=None, ge=1, le=10)
    duration_s: int | None = Field(default=None, gt=0, le=24 * 3600)


class WorkoutSummary(Schema):
    id: uuid.UUID
    name: str
    routine_id: uuid.UUID | None
    started_at: datetime
    ended_at: datetime | None
    notes: str | None
    day: date
    set_count: int = 0
    volume_kg: float = 0
    exercise_names: list[str] = []
    # Records broken in this workout.
    record_count: int = 0


class WorkoutExercise(Schema):
    """One exercise of the workout: its sets so far, the routine's targets and last time."""

    exercise: ExerciseOut
    sets: list[SetOut] = []
    target_sets: int | None = None
    target_reps: int | None = None
    target_weight_kg: float | None = None
    last_time: LastTime | None = None


class WorkoutDetail(WorkoutSummary):
    exercises: list[WorkoutExercise] = []


# --- runs ------------------------------------------------------------------------------


class RunCreate(Schema):
    day: date
    distance_m: int = Field(gt=0, le=500_000)
    duration_s: int = Field(gt=0, le=48 * 3600)
    notes: str | None = Field(default=None, max_length=2000)


class RunPatch(Schema):
    day: date | None = None
    distance_m: int | None = Field(default=None, gt=0, le=500_000)
    duration_s: int | None = Field(default=None, gt=0, le=48 * 3600)
    notes: str | None = Field(default=None, max_length=2000)


class RunOut(Schema):
    id: uuid.UUID
    day: date
    distance_m: int
    duration_s: int
    notes: str | None
    pace_s_per_km: float = 0
    # Record distances this run was the fastest over when logged ("1k", "5k", "10k").
    records: list[str] = []


# --- nutrition -------------------------------------------------------------------------


class _Macros(Schema):
    kcal: int = Field(default=0, ge=0, le=20000)
    protein_g: float = Field(default=0, ge=0, le=2000)
    carbs_g: float = Field(default=0, ge=0, le=2000)
    fat_g: float = Field(default=0, ge=0, le=2000)


class MealCreate(_Macros):
    name: str = Field(min_length=1, max_length=120)
    # Defaults to now.
    eaten_at: datetime | None = None
    # Also keep it as a saved meal for one-tap logging.
    save: bool = False


class MealPatch(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    eaten_at: datetime | None = None
    kcal: int | None = Field(default=None, ge=0, le=20000)
    protein_g: float | None = Field(default=None, ge=0, le=2000)
    carbs_g: float | None = Field(default=None, ge=0, le=2000)
    fat_g: float | None = Field(default=None, ge=0, le=2000)


class MealOut(Schema):
    id: uuid.UUID
    name: str
    eaten_at: datetime
    kcal: int
    protein_g: float
    carbs_g: float
    fat_g: float


class SavedMealCreate(_Macros):
    name: str = Field(min_length=1, max_length=120)


class SavedMealOut(Schema):
    id: uuid.UUID
    name: str
    kcal: int
    protein_g: float
    carbs_g: float
    fat_g: float


class WaterSet(Schema):
    """Water drunk that day in ml; 0 clears it."""

    ml: int = Field(ge=0, le=20000)


# --- body log --------------------------------------------------------------------------


class BodyIn(Schema):
    """The whole day's body log. Saving it empty removes it."""

    weight_kg: float | None = Field(default=None, ge=20, le=400)
    sleep_minutes: int | None = Field(default=None, ge=0, le=1440)
    # Measurements in cm by name, e.g. {"waist": 82}.
    measurements: dict[str, float] | None = None
    recovery_notes: str | None = Field(default=None, max_length=4000)

    @field_validator("measurements")
    @classmethod
    def _measurements(cls, v: dict[str, float] | None) -> dict[str, float] | None:
        if not v:
            return None
        clean = {k.strip().lower(): round(x, 1) for k, x in v.items() if k.strip()}
        if len(clean) > 20 or any(len(k) > 40 for k in clean):
            raise ValueError("at most 20 measurements with short names")
        if any(x <= 0 or x > 500 for x in clean.values()):
            raise ValueError("measurements are 0 to 500 cm")
        return clean or None


class BodyOut(Schema):
    day: date
    weight_kg: float | None = None
    sleep_minutes: int | None = None
    measurements: dict[str, float] | None = None
    recovery_notes: str | None = None
    exists: bool = False


# --- targets, today and insights -------------------------------------------------------


class TargetsOut(Schema):
    weekly_workout_target: int | None = None
    weekly_run_km_target: float | None = None
    daily_kcal_target: int | None = None
    daily_protein_g_target: int | None = None
    daily_water_ml_target: int | None = None
    workout_goal_id: uuid.UUID | None = None
    workout_goal: GoalRef | None = None


class TargetsPatch(Schema):
    weekly_workout_target: int | None = Field(default=None, ge=1, le=21)
    weekly_run_km_target: float | None = Field(default=None, gt=0, le=500)
    daily_kcal_target: int | None = Field(default=None, gt=0, le=20000)
    daily_protein_g_target: int | None = Field(default=None, gt=0, le=1000)
    daily_water_ml_target: int | None = Field(default=None, gt=0, le=20000)
    workout_goal_id: uuid.UUID | None = None


class Totals(Schema):
    kcal: int = 0
    protein_g: float = 0
    carbs_g: float = 0
    fat_g: float = 0


class FitnessToday(Schema):
    date: date
    targets: TargetsOut
    week_workouts: int = 0
    week_run_km: float = 0
    workouts: list[WorkoutSummary] = []
    runs: list[RunOut] = []
    meals: list[MealOut] = []
    totals: Totals
    water_ml: int = 0
    body: BodyOut
    # An unfinished workout (started, not ended), to resume.
    open_workout: WorkoutSummary | None = None


class WeekPoint(Schema):
    week_start: date
    workouts: int = 0
    volume_kg: float = 0
    run_km: float = 0


class PacePoint(Schema):
    day: date
    distance_km: float
    pace_s_per_km: float


class WeightPoint(Schema):
    day: date
    weight_kg: float
    avg_7: float


class NutritionPoint(Schema):
    day: date
    kcal: int
    protein_g: float


class ExerciseRecord(Schema):
    exercise: ExerciseOut
    records: RecordsOut


class RunRecord(Schema):
    distance: str
    pace_s_per_km: float
    # Time over the distance at that pace.
    time_s: int


class FitnessInsights(Schema):
    weeks: list[WeekPoint]
    pace: list[PacePoint]
    weight: list[WeightPoint]
    nutrition: list[NutritionPoint]
    exercise_records: list[ExerciseRecord]
    run_records: list[RunRecord]
    targets: TargetsOut
