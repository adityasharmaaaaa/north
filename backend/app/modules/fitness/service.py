"""Fitness and health (P4.3). Owns exercises, routines, workouts and their sets, runs,
meals, saved meals, water and the daily body log. Records, pace, volume and weekly totals
are computed on read (`stats.py`) in the user's timezone, never stored.

Workouts per week count toward the goal picked in the fitness targets through
`goals.stats_hooks.workout_adherence_by_goal`, registered at startup (ADR 0001)."""

import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import day_bounds, ensure_aware, local_today, utcnow
from app.modules.activity import service as activity
from app.modules.fitness import stats
from app.modules.fitness.models import (
    BodyMetric,
    Exercise,
    ExerciseKind,
    Meal,
    MuscleGroup,
    RoutineExercise,
    Run,
    SavedMeal,
    WaterLog,
    Workout,
    WorkoutRoutine,
    WorkoutSet,
)
from app.modules.fitness.schemas import (
    BodyIn,
    BodyOut,
    ExerciseCreate,
    ExerciseDetail,
    ExerciseOut,
    ExercisePatch,
    ExerciseRecord,
    FitnessInsights,
    FitnessToday,
    LastTime,
    MealCreate,
    MealOut,
    MealPatch,
    NutritionPoint,
    PacePoint,
    RecordsOut,
    RoutineCreate,
    RoutineItemIn,
    RoutineItemOut,
    RoutineOut,
    RoutinePatch,
    RunCreate,
    RunOut,
    RunPatch,
    RunRecord,
    SavedMealCreate,
    SavedMealOut,
    SetCreate,
    SetOut,
    SetPatch,
    TargetsOut,
    TargetsPatch,
    Totals,
    WeekPoint,
    WeightPoint,
    WorkoutCreate,
    WorkoutDetail,
    WorkoutExercise,
    WorkoutPatch,
    WorkoutSummary,
)
from app.modules.goals import service as goals
from app.modules.users import service as users
from app.shared.enums import ActivityAction, Actor

__all__ = ["day_facts", "register_hooks", "today"]

# A workout or meal may start a little in the future (clock skew), not more.
FUTURE_SLACK = timedelta(minutes=5)
MAX_INSIGHT_WEEKS = 52
GOAL_ADHERENCE_DAYS = 30

K, B, C = ExerciseKind.strength, ExerciseKind.bodyweight, ExerciseKind.cardio
M = MuscleGroup
STARTER_LIBRARY: list[tuple[str, MuscleGroup, ExerciseKind]] = [
    ("Bench press", M.chest, K),
    ("Incline dumbbell press", M.chest, K),
    ("Push-up", M.chest, B),
    ("Deadlift", M.back, K),
    ("Barbell row", M.back, K),
    ("Lat pulldown", M.back, K),
    ("Pull-up", M.back, B),
    ("Overhead press", M.shoulders, K),
    ("Lateral raise", M.shoulders, K),
    ("Bicep curl", M.arms, K),
    ("Tricep pushdown", M.arms, K),
    ("Dip", M.arms, B),
    ("Squat", M.legs, K),
    ("Romanian deadlift", M.legs, K),
    ("Leg press", M.legs, K),
    ("Lunge", M.legs, K),
    ("Calf raise", M.legs, K),
    ("Plank", M.core, B),
    ("Hanging leg raise", M.core, B),
    ("Rowing machine", M.cardio, C),
    ("Cycling", M.cardio, C),
    ("Jump rope", M.cardio, C),
]
TARGET_FIELDS = list(TargetsPatch.model_fields)


async def _record(
    db: AsyncSession,
    user_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    action: ActivityAction,
    changes: dict[str, Any] | None,
    actor: Actor = Actor.user,
) -> None:
    await activity.record(
        db,
        user_id=user_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor=actor,
        changes=changes,
    )


def _not_future(day: date, user: users.User, code: str) -> None:
    if day > local_today(user.timezone):
        raise Unprocessable("That day hasn't happened yet.", code=code)


def _not_future_instant(at: datetime, code: str) -> datetime:
    at = ensure_aware(at)
    if at > utcnow() + FUTURE_SLACK:
        raise Unprocessable("That time hasn't happened yet.", code=code)
    return at


async def _owned[T](
    db: AsyncSession, model: type[T], user_id: uuid.UUID, row_id: uuid.UUID, what: str
) -> T:
    row = await db.get(model, row_id)
    if row is None or getattr(row, "user_id", None) != user_id:
        raise NotFound(f"{what.capitalize()} not found.", code=f"{what}_not_found")
    return row


# --- exercises -------------------------------------------------------------------------


async def _ensure_library(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Add the starter library the first time a user with no exercises looks."""
    if await db.scalar(sa.select(Exercise.id).where(Exercise.user_id == user_id).limit(1)):
        return
    for name, group, kind in STARTER_LIBRARY:
        db.add(Exercise(user_id=user_id, name=name, muscle_group=group, kind=kind))
    await db.flush()


async def _set_counts(db: AsyncSession, user_id: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = await db.execute(
        sa.select(WorkoutSet.exercise_id, sa.func.count())
        .where(WorkoutSet.user_id == user_id)
        .group_by(WorkoutSet.exercise_id)
    )
    return {e: n for e, n in rows.all()}


def _exercise_out(e: Exercise, counts: dict[uuid.UUID, int]) -> ExerciseOut:
    out = ExerciseOut.model_validate(e)
    out.set_count = counts.get(e.id, 0)
    return out


async def _exercises(
    db: AsyncSession, user_id: uuid.UUID, ids: set[uuid.UUID]
) -> dict[uuid.UUID, ExerciseOut]:
    if not ids:
        return {}
    rows = await db.scalars(
        sa.select(Exercise).where(Exercise.user_id == user_id, Exercise.id.in_(ids))
    )
    counts = await _set_counts(db, user_id)
    return {e.id: _exercise_out(e, counts) for e in rows.all()}


async def list_exercises(
    db: AsyncSession, user: users.User, *, include_archived: bool = False
) -> list[ExerciseOut]:
    await _ensure_library(db, user.id)
    stmt = sa.select(Exercise).where(Exercise.user_id == user.id)
    if not include_archived:
        stmt = stmt.where(Exercise.archived_at.is_(None))
    rows = await db.scalars(stmt.order_by(sa.func.lower(Exercise.name)))
    counts = await _set_counts(db, user.id)
    return [_exercise_out(e, counts) for e in rows.all()]


async def _unique_exercise_name(
    db: AsyncSession, user_id: uuid.UUID, name: str, exclude: uuid.UUID | None = None
) -> None:
    stmt = sa.select(Exercise.id).where(
        Exercise.user_id == user_id, sa.func.lower(Exercise.name) == name.lower()
    )
    if exclude:
        stmt = stmt.where(Exercise.id != exclude)
    if await db.scalar(stmt):
        raise Conflict("You already have an exercise with that name.", code="exercise_name_taken")


async def create_exercise(db: AsyncSession, user: users.User, data: ExerciseCreate) -> ExerciseOut:
    await _ensure_library(db, user.id)
    name = data.name.strip()
    await _unique_exercise_name(db, user.id, name)
    e = Exercise(user_id=user.id, name=name, muscle_group=data.muscle_group, kind=data.kind)
    db.add(e)
    await db.flush()
    await _record(
        db,
        user.id,
        "exercise",
        e.id,
        ActivityAction.created,
        activity.snapshot(e, ["name", "muscle_group", "kind"]),
    )
    return _exercise_out(e, {})


async def update_exercise(
    db: AsyncSession, user: users.User, exercise_id: uuid.UUID, patch: ExercisePatch
) -> ExerciseOut:
    e = await _owned(db, Exercise, user.id, exercise_id, "exercise")
    data = patch.model_dump(exclude_unset=True)
    for required in ("name", "muscle_group", "kind", "archived"):
        if required in data and data[required] is None:
            raise Unprocessable(f"{required} cannot be null.", code="null_not_allowed")
    if "name" in data:
        data["name"] = data["name"].strip()
        await _unique_exercise_name(db, user.id, data["name"], exclude=e.id)
    archived = data.pop("archived", None)
    changes = activity.diff(e, data)
    for k, v in data.items():
        setattr(e, k, v)
    if archived is not None and archived != (e.archived_at is not None):
        e.archived_at = utcnow() if archived else None
        changes["archived"] = [not archived, archived]
    await db.flush()
    if changes:
        await _record(db, user.id, "exercise", e.id, ActivityAction.updated, changes)
    return (await _exercises(db, user.id, {e.id}))[e.id]


async def delete_exercise(db: AsyncSession, user: users.User, exercise_id: uuid.UUID) -> None:
    """Only an exercise without logged sets can be deleted; archive the others."""
    e = await _owned(db, Exercise, user.id, exercise_id, "exercise")
    if await db.scalar(sa.select(WorkoutSet.id).where(WorkoutSet.exercise_id == e.id).limit(1)):
        raise Conflict("This exercise has logged sets. Archive it instead.", code="exercise_in_use")
    await _record(db, user.id, "exercise", e.id, ActivityAction.deleted, {"name": [e.name, None]})
    await db.delete(e)
    await db.flush()


# --- set history and records -----------------------------------------------------------

# (set, the workout's start) ordered oldest first per exercise.
History = dict[uuid.UUID, list[tuple[WorkoutSet, datetime]]]


async def _history(db: AsyncSession, user_id: uuid.UUID, exercise_ids: set[uuid.UUID]) -> History:
    out: History = defaultdict(list)
    if not exercise_ids:
        return out
    rows = await db.execute(
        sa.select(WorkoutSet, Workout.started_at)
        .join(Workout, Workout.id == WorkoutSet.workout_id)
        .where(WorkoutSet.user_id == user_id, WorkoutSet.exercise_id.in_(exercise_ids))
        .order_by(Workout.started_at, WorkoutSet.workout_id, WorkoutSet.position)
    )
    for s, started in rows.all():
        out[s.exercise_id].append((s, started))
    return out


def _set_like(s: WorkoutSet) -> stats.SetLike:
    return stats.SetLike(reps=s.reps, weight_kg=s.weight_kg)


def _set_records(history: History) -> dict[uuid.UUID, list[str]]:
    """Records each set broke against the sets before it, by set id."""
    out: dict[uuid.UUID, list[str]] = {}
    for items in history.values():
        sets = [s for s, _ in items]
        for s, recs in zip(sets, stats.annotate_sets([_set_like(x) for x in sets]), strict=True):
            out[s.id] = recs
    return out


def _set_out(s: WorkoutSet, records: dict[uuid.UUID, list[str]]) -> SetOut:
    out = SetOut.model_validate(s)
    out.records = records.get(s.id, [])
    return out


def _records_out(sets: list[WorkoutSet]) -> RecordsOut:
    r = stats.records(_set_like(s) for s in sets)
    return RecordsOut(
        max_weight_kg=r.max_weight_kg, best_e1rm_kg=r.best_e1rm_kg, max_reps=r.max_reps
    )


def _last_time(
    items: list[tuple[WorkoutSet, datetime]],
    before: datetime,
    records: dict[uuid.UUID, list[str]],
    tz_name: str,
) -> LastTime | None:
    """The sets of the latest workout that started before `before`."""
    earlier = [(s, t) for s, t in items if t < before]
    if not earlier:
        return None
    wid, started = earlier[-1][0].workout_id, earlier[-1][1]
    return LastTime(
        workout_id=wid,
        day=local_today(tz_name, started),
        sets=[_set_out(s, records) for s, _ in earlier if s.workout_id == wid],
    )


async def exercise_detail(
    db: AsyncSession, user: users.User, exercise_id: uuid.UUID
) -> ExerciseDetail:
    e = await _owned(db, Exercise, user.id, exercise_id, "exercise")
    history = await _history(db, user.id, {e.id})
    items = history.get(e.id, [])
    records = _set_records(history)
    return ExerciseDetail(
        exercise=_exercise_out(e, {e.id: len(items)}),
        records=_records_out([s for s, _ in items]),
        last_time=_last_time(items, utcnow() + FUTURE_SLACK * 2, records, user.timezone),
    )


# --- routines --------------------------------------------------------------------------


async def _check_exercises(db: AsyncSession, user_id: uuid.UUID, ids: list[uuid.UUID]) -> None:
    if not ids:
        return
    found = set(
        (
            await db.scalars(
                sa.select(Exercise.id).where(Exercise.user_id == user_id, Exercise.id.in_(ids))
            )
        ).all()
    )
    if set(ids) - found:
        raise NotFound("Exercise not found.", code="exercise_not_found")


async def _unique_routine_name(
    db: AsyncSession, user_id: uuid.UUID, name: str, exclude: uuid.UUID | None = None
) -> None:
    stmt = sa.select(WorkoutRoutine.id).where(
        WorkoutRoutine.user_id == user_id, sa.func.lower(WorkoutRoutine.name) == name.lower()
    )
    if exclude:
        stmt = stmt.where(WorkoutRoutine.id != exclude)
    if await db.scalar(stmt):
        raise Conflict("You already have a routine with that name.", code="routine_name_taken")


async def _routine_items(
    db: AsyncSession, routine_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[RoutineExercise]]:
    out: dict[uuid.UUID, list[RoutineExercise]] = defaultdict(list)
    if not routine_ids:
        return out
    rows = await db.scalars(
        sa.select(RoutineExercise)
        .where(RoutineExercise.routine_id.in_(routine_ids))
        .order_by(RoutineExercise.position)
    )
    for item in rows.all():
        out[item.routine_id].append(item)
    return out


async def _routines_out(
    db: AsyncSession, user: users.User, routines: list[WorkoutRoutine]
) -> list[RoutineOut]:
    items = await _routine_items(db, [r.id for r in routines])
    exercises = await _exercises(
        db, user.id, {i.exercise_id for lst in items.values() for i in lst}
    )
    last_rows = await db.execute(
        sa.select(Workout.routine_id, sa.func.max(Workout.started_at))
        .where(Workout.user_id == user.id, Workout.routine_id.in_([r.id for r in routines]))
        .group_by(Workout.routine_id)
    )
    last = {rid: local_today(user.timezone, at) for rid, at in last_rows.all() if rid}
    out = []
    for r in routines:
        o = RoutineOut.model_validate(r)
        o.exercises = [
            RoutineItemOut(
                exercise=exercises[i.exercise_id],
                target_sets=i.target_sets,
                target_reps=i.target_reps,
                target_weight_kg=i.target_weight_kg,
            )
            for i in items.get(r.id, [])
            if i.exercise_id in exercises
        ]
        o.last_done = last.get(r.id)
        out.append(o)
    return out


async def list_routines(
    db: AsyncSession, user: users.User, *, include_archived: bool = False
) -> list[RoutineOut]:
    stmt = sa.select(WorkoutRoutine).where(WorkoutRoutine.user_id == user.id)
    if not include_archived:
        stmt = stmt.where(WorkoutRoutine.archived_at.is_(None))
    rows = await db.scalars(stmt.order_by(sa.func.lower(WorkoutRoutine.name)))
    return await _routines_out(db, user, list(rows.all()))


async def routine_out(db: AsyncSession, user: users.User, routine_id: uuid.UUID) -> RoutineOut:
    r = await _owned(db, WorkoutRoutine, user.id, routine_id, "routine")
    return (await _routines_out(db, user, [r]))[0]


async def _replace_items(
    db: AsyncSession, user_id: uuid.UUID, routine_id: uuid.UUID, items: list[RoutineItemIn]
) -> None:
    await _check_exercises(db, user_id, [i.exercise_id for i in items])
    await db.execute(sa.delete(RoutineExercise).where(RoutineExercise.routine_id == routine_id))
    for pos, i in enumerate(items):
        db.add(RoutineExercise(routine_id=routine_id, position=pos, **i.model_dump()))


async def create_routine(db: AsyncSession, user: users.User, data: RoutineCreate) -> RoutineOut:
    name = data.name.strip()
    await _unique_routine_name(db, user.id, name)
    r = WorkoutRoutine(user_id=user.id, name=name, notes=data.notes)
    db.add(r)
    await db.flush()
    await _replace_items(db, user.id, r.id, data.exercises)
    await db.flush()
    await _record(
        db,
        user.id,
        "routine",
        r.id,
        ActivityAction.created,
        {"name": [None, name], "exercises": [None, len(data.exercises)]},
    )
    return await routine_out(db, user, r.id)


async def update_routine(
    db: AsyncSession, user: users.User, routine_id: uuid.UUID, patch: RoutinePatch
) -> RoutineOut:
    r = await _owned(db, WorkoutRoutine, user.id, routine_id, "routine")
    data = patch.model_dump(exclude_unset=True)
    for required in ("name", "exercises", "archived"):
        if required in data and data[required] is None:
            raise Unprocessable(f"{required} cannot be null.", code="null_not_allowed")
    if "name" in data:
        data["name"] = data["name"].strip()
        await _unique_routine_name(db, user.id, data["name"], exclude=r.id)
    archived = data.pop("archived", None)
    data.pop("exercises", None)
    changes = activity.diff(r, data)
    for k, v in data.items():
        setattr(r, k, v)
    if patch.exercises is not None:
        await _replace_items(db, user.id, r.id, patch.exercises)
        changes["exercises"] = [None, len(patch.exercises)]
    if archived is not None and archived != (r.archived_at is not None):
        r.archived_at = utcnow() if archived else None
        changes["archived"] = [not archived, archived]
    await db.flush()
    if changes:
        await _record(db, user.id, "routine", r.id, ActivityAction.updated, changes)
    return await routine_out(db, user, r.id)


async def delete_routine(db: AsyncSession, user: users.User, routine_id: uuid.UUID) -> None:
    """Workouts done from it keep their sets; they just lose the link."""
    r = await _owned(db, WorkoutRoutine, user.id, routine_id, "routine")
    await _record(db, user.id, "routine", r.id, ActivityAction.deleted, {"name": [r.name, None]})
    await db.delete(r)
    await db.flush()


# --- workouts --------------------------------------------------------------------------


async def _sets_of(db: AsyncSession, workout_ids: list[uuid.UUID]) -> list[WorkoutSet]:
    if not workout_ids:
        return []
    rows = await db.scalars(
        sa.select(WorkoutSet)
        .where(WorkoutSet.workout_id.in_(workout_ids))
        .order_by(WorkoutSet.workout_id, WorkoutSet.position)
    )
    return list(rows.all())


async def _summaries(
    db: AsyncSession, user: users.User, workouts: list[Workout]
) -> list[WorkoutSummary]:
    sets = await _sets_of(db, [w.id for w in workouts])
    by_workout: dict[uuid.UUID, list[WorkoutSet]] = defaultdict(list)
    for s in sets:
        by_workout[s.workout_id].append(s)
    ex_ids = {s.exercise_id for s in sets}
    exercises = await _exercises(db, user.id, ex_ids)
    records = _set_records(await _history(db, user.id, ex_ids))
    out = []
    for w in workouts:
        ws = by_workout.get(w.id, [])
        names: list[str] = []
        for s in ws:
            e = exercises.get(s.exercise_id)
            if e and e.name not in names:
                names.append(e.name)
        item = WorkoutSummary.model_validate(
            {
                **{f: getattr(w, f) for f in WorkoutSummary.model_fields if hasattr(w, f)},
                "day": local_today(user.timezone, w.started_at),
            }
        )
        item.set_count = len(ws)
        item.volume_kg = round(stats.volume(_set_like(s) for s in ws), 1)
        item.exercise_names = names
        item.record_count = sum(1 for s in ws if records.get(s.id))
        out.append(item)
    return out


async def list_workouts(
    db: AsyncSession,
    user: users.User,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 50,
) -> list[WorkoutSummary]:
    stmt = sa.select(Workout).where(Workout.user_id == user.id)
    if date_from:
        stmt = stmt.where(Workout.started_at >= day_bounds(date_from, user.timezone)[0])
    if date_to:
        stmt = stmt.where(Workout.started_at < day_bounds(date_to, user.timezone)[1])
    rows = await db.scalars(stmt.order_by(Workout.started_at.desc()).limit(limit))
    return await _summaries(db, user, list(rows.all()))


async def workout_detail(
    db: AsyncSession, user: users.User, workout_id: uuid.UUID
) -> WorkoutDetail:
    w = await _owned(db, Workout, user.id, workout_id, "workout")
    summary = (await _summaries(db, user, [w]))[0]
    sets = await _sets_of(db, [w.id])
    targets: dict[uuid.UUID, RoutineExercise] = {}
    order: list[uuid.UUID] = []
    if w.routine_id:
        for item in (await _routine_items(db, [w.routine_id])).get(w.routine_id, []):
            targets.setdefault(item.exercise_id, item)
            if item.exercise_id not in order:
                order.append(item.exercise_id)
    for s in sets:
        if s.exercise_id not in order:
            order.append(s.exercise_id)
    exercises = await _exercises(db, user.id, set(order))
    history = await _history(db, user.id, set(order))
    records = _set_records(history)
    blocks = []
    for ex_id in order:
        if ex_id not in exercises:
            continue
        t = targets.get(ex_id)
        blocks.append(
            WorkoutExercise(
                exercise=exercises[ex_id],
                sets=[_set_out(s, records) for s in sets if s.exercise_id == ex_id],
                target_sets=t.target_sets if t else None,
                target_reps=t.target_reps if t else None,
                target_weight_kg=t.target_weight_kg if t else None,
                last_time=_last_time(history.get(ex_id, []), w.started_at, records, user.timezone),
            )
        )
    return WorkoutDetail(**summary.model_dump(), exercises=blocks)


async def create_workout(
    db: AsyncSession, user: users.User, data: WorkoutCreate, actor: Actor = Actor.user
) -> Workout:
    started = _not_future_instant(data.started_at or utcnow(), "workout_in_future")
    ended = ensure_aware(data.ended_at) if data.ended_at else None
    if ended and ended < started:
        raise Unprocessable("A workout ends after it starts.", code="workout_ends_before_start")
    name = data.name.strip() if data.name else None
    if data.routine_id:
        routine = await _owned(db, WorkoutRoutine, user.id, data.routine_id, "routine")
        name = name or routine.name
    w = Workout(
        user_id=user.id,
        name=name or "Workout",
        routine_id=data.routine_id,
        started_at=started,
        ended_at=ended,
        notes=data.notes,
    )
    db.add(w)
    await db.flush()
    await _record(
        db,
        user.id,
        "workout",
        w.id,
        ActivityAction.created,
        activity.snapshot(w, ["name", "routine_id", "started_at"]),
        actor,
    )
    return w


async def update_workout(
    db: AsyncSession, user: users.User, workout_id: uuid.UUID, patch: WorkoutPatch
) -> Workout:
    w = await _owned(db, Workout, user.id, workout_id, "workout")
    data = patch.model_dump(exclude_unset=True)
    for required in ("name", "started_at"):
        if required in data and data[required] is None:
            raise Unprocessable(f"{required} cannot be null.", code="null_not_allowed")
    if "name" in data:
        data["name"] = data["name"].strip()
    if data.get("started_at"):
        data["started_at"] = _not_future_instant(data["started_at"], "workout_in_future")
    if data.get("ended_at"):
        data["ended_at"] = ensure_aware(data["ended_at"])
    ended, started = data.get("ended_at", w.ended_at), data.get("started_at", w.started_at)
    if ended is not None and ended < started:
        raise Unprocessable("A workout ends after it starts.", code="workout_ends_before_start")
    changes = activity.diff(w, data)
    for k, v in data.items():
        setattr(w, k, v)
    await db.flush()
    if changes:
        await _record(db, user.id, "workout", w.id, ActivityAction.updated, changes)
    return w


async def delete_workout(db: AsyncSession, user: users.User, workout_id: uuid.UUID) -> None:
    w = await _owned(db, Workout, user.id, workout_id, "workout")
    await _record(db, user.id, "workout", w.id, ActivityAction.deleted, {"name": [w.name, None]})
    await db.delete(w)
    await db.flush()


async def _set_with_records(db: AsyncSession, user: users.User, s: WorkoutSet) -> SetOut:
    records = _set_records(await _history(db, user.id, {s.exercise_id}))
    return _set_out(s, records)


async def add_set(
    db: AsyncSession, user: users.User, workout_id: uuid.UUID, data: SetCreate
) -> SetOut:
    w = await _owned(db, Workout, user.id, workout_id, "workout")
    await _check_exercises(db, user.id, [data.exercise_id])
    last = await db.scalar(
        sa.select(sa.func.max(WorkoutSet.position)).where(WorkoutSet.workout_id == w.id)
    )
    s = WorkoutSet(user_id=user.id, workout_id=w.id, position=(last or 0) + 1, **data.model_dump())
    db.add(s)
    await db.flush()
    await _record(
        db,
        user.id,
        "workout",
        w.id,
        ActivityAction.updated,
        {"set_added": [None, data.model_dump(mode="json")]},
    )
    return await _set_with_records(db, user, s)


async def update_set(
    db: AsyncSession, user: users.User, set_id: uuid.UUID, patch: SetPatch
) -> SetOut:
    s = await _owned(db, WorkoutSet, user.id, set_id, "set")
    data = patch.model_dump(exclude_unset=True)
    reps = data.get("reps", s.reps)
    duration = data.get("duration_s", s.duration_s)
    if reps is None and duration is None:
        raise Unprocessable("A set needs reps or a duration.", code="set_empty")
    changes = activity.diff(s, data)
    for k, v in data.items():
        setattr(s, k, v)
    await db.flush()
    if changes:
        await _record(db, user.id, "workout", s.workout_id, ActivityAction.updated, changes)
    return await _set_with_records(db, user, s)


async def delete_set(db: AsyncSession, user: users.User, set_id: uuid.UUID) -> None:
    s = await _owned(db, WorkoutSet, user.id, set_id, "set")
    await _record(
        db,
        user.id,
        "workout",
        s.workout_id,
        ActivityAction.updated,
        {"set_removed": [str(s.id), None]},
    )
    await db.delete(s)
    await db.flush()


# --- runs ------------------------------------------------------------------------------


async def _all_runs(db: AsyncSession, user_id: uuid.UUID) -> list[Run]:
    rows = await db.scalars(
        sa.select(Run).where(Run.user_id == user_id).order_by(Run.day, Run.created_at, Run.id)
    )
    return list(rows.all())


def _runs_out(runs: list[Run]) -> dict[uuid.UUID, RunOut]:
    """Every run with its pace and the records it broke (`runs` oldest first)."""
    likes = [stats.RunLike(r.distance_m, r.duration_s) for r in runs]
    out = {}
    for r, recs in zip(runs, stats.annotate_runs(likes), strict=True):
        o = RunOut.model_validate(r)
        o.pace_s_per_km = round(stats.pace_s_per_km(r.distance_m, r.duration_s), 1)
        o.records = recs
        out[r.id] = o
    return out


async def list_runs(
    db: AsyncSession,
    user: users.User,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[RunOut]:
    runs = await _all_runs(db, user.id)
    decorated = _runs_out(runs)
    picked = [
        decorated[r.id]
        for r in runs
        if (date_from is None or r.day >= date_from) and (date_to is None or r.day <= date_to)
    ]
    return picked[::-1]


async def run_out(db: AsyncSession, user: users.User, run_id: uuid.UUID) -> RunOut:
    await _owned(db, Run, user.id, run_id, "run")
    return _runs_out(await _all_runs(db, user.id))[run_id]


async def create_run(
    db: AsyncSession, user: users.User, data: RunCreate, actor: Actor = Actor.user
) -> RunOut:
    _not_future(data.day, user, "run_in_future")
    r = Run(user_id=user.id, **data.model_dump())
    db.add(r)
    await db.flush()
    await _record(
        db,
        user.id,
        "run",
        r.id,
        ActivityAction.created,
        activity.snapshot(r, list(data.model_fields)),
        actor,
    )
    return await run_out(db, user, r.id)


async def update_run(
    db: AsyncSession, user: users.User, run_id: uuid.UUID, patch: RunPatch
) -> RunOut:
    r = await _owned(db, Run, user.id, run_id, "run")
    data = patch.model_dump(exclude_unset=True)
    for required in ("day", "distance_m", "duration_s"):
        if required in data and data[required] is None:
            raise Unprocessable(f"{required} cannot be null.", code="null_not_allowed")
    if "day" in data:
        _not_future(data["day"], user, "run_in_future")
    changes = activity.diff(r, data)
    for k, v in data.items():
        setattr(r, k, v)
    await db.flush()
    if changes:
        await _record(db, user.id, "run", r.id, ActivityAction.updated, changes)
    return await run_out(db, user, r.id)


async def delete_run(db: AsyncSession, user: users.User, run_id: uuid.UUID) -> None:
    r = await _owned(db, Run, user.id, run_id, "run")
    await _record(
        db, user.id, "run", r.id, ActivityAction.deleted, {"distance_m": [r.distance_m, None]}
    )
    await db.delete(r)
    await db.flush()


# --- meals, saved meals and water ------------------------------------------------------

MACROS = ["kcal", "protein_g", "carbs_g", "fat_g"]


async def list_meals(db: AsyncSession, user: users.User, day: date) -> list[MealOut]:
    start, end = day_bounds(day, user.timezone)
    rows = await db.scalars(
        sa.select(Meal)
        .where(Meal.user_id == user.id, Meal.eaten_at >= start, Meal.eaten_at < end)
        .order_by(Meal.eaten_at, Meal.id)
    )
    return [MealOut.model_validate(m) for m in rows.all()]


async def _upsert_saved(
    db: AsyncSession, user_id: uuid.UUID, name: str, macros: dict[str, Any]
) -> SavedMeal:
    sm = await db.scalar(
        sa.select(SavedMeal).where(
            SavedMeal.user_id == user_id, sa.func.lower(SavedMeal.name) == name.lower()
        )
    )
    if sm is None:
        sm = SavedMeal(user_id=user_id, name=name, **macros)
        db.add(sm)
    else:
        for k, v in macros.items():
            setattr(sm, k, v)
    await db.flush()
    return sm


async def create_meal(db: AsyncSession, user: users.User, data: MealCreate) -> MealOut:
    eaten = _not_future_instant(data.eaten_at or utcnow(), "meal_in_future")
    name = data.name.strip()
    macros = data.model_dump(include=set(MACROS))
    m = Meal(user_id=user.id, name=name, eaten_at=eaten, **macros)
    db.add(m)
    await db.flush()
    if data.save:
        await _upsert_saved(db, user.id, name, macros)
    await _record(
        db, user.id, "meal", m.id, ActivityAction.created, activity.snapshot(m, ["name", *MACROS])
    )
    return MealOut.model_validate(m)


async def update_meal(
    db: AsyncSession, user: users.User, meal_id: uuid.UUID, patch: MealPatch
) -> MealOut:
    m = await _owned(db, Meal, user.id, meal_id, "meal")
    data = patch.model_dump(exclude_unset=True)
    for k in list(data):
        if data[k] is None:
            raise Unprocessable(f"{k} cannot be null.", code="null_not_allowed")
    if "name" in data:
        data["name"] = data["name"].strip()
    if "eaten_at" in data:
        data["eaten_at"] = _not_future_instant(data["eaten_at"], "meal_in_future")
    changes = activity.diff(m, data)
    for k, v in data.items():
        setattr(m, k, v)
    await db.flush()
    if changes:
        await _record(db, user.id, "meal", m.id, ActivityAction.updated, changes)
    return MealOut.model_validate(m)


async def delete_meal(db: AsyncSession, user: users.User, meal_id: uuid.UUID) -> None:
    m = await _owned(db, Meal, user.id, meal_id, "meal")
    await _record(db, user.id, "meal", m.id, ActivityAction.deleted, {"name": [m.name, None]})
    await db.delete(m)
    await db.flush()


async def list_saved_meals(db: AsyncSession, user: users.User) -> list[SavedMealOut]:
    rows = await db.scalars(
        sa.select(SavedMeal)
        .where(SavedMeal.user_id == user.id)
        .order_by(sa.func.lower(SavedMeal.name))
    )
    return [SavedMealOut.model_validate(m) for m in rows.all()]


async def create_saved_meal(
    db: AsyncSession, user: users.User, data: SavedMealCreate
) -> SavedMealOut:
    name = data.name.strip()
    if await db.scalar(
        sa.select(SavedMeal.id).where(
            SavedMeal.user_id == user.id, sa.func.lower(SavedMeal.name) == name.lower()
        )
    ):
        raise Conflict("You already saved a meal with that name.", code="saved_meal_name_taken")
    sm = await _upsert_saved(db, user.id, name, data.model_dump(include=set(MACROS)))
    await _record(db, user.id, "saved_meal", sm.id, ActivityAction.created, {"name": [None, name]})
    return SavedMealOut.model_validate(sm)


async def delete_saved_meal(db: AsyncSession, user: users.User, saved_id: uuid.UUID) -> None:
    sm = await _owned(db, SavedMeal, user.id, saved_id, "saved_meal")
    await _record(
        db, user.id, "saved_meal", sm.id, ActivityAction.deleted, {"name": [sm.name, None]}
    )
    await db.delete(sm)
    await db.flush()


async def log_saved_meal(
    db: AsyncSession, user: users.User, saved_id: uuid.UUID, eaten_at: datetime | None
) -> MealOut:
    sm = await _owned(db, SavedMeal, user.id, saved_id, "saved_meal")
    data = MealCreate(
        name=sm.name,
        eaten_at=eaten_at,
        kcal=sm.kcal,
        protein_g=sm.protein_g,
        carbs_g=sm.carbs_g,
        fat_g=sm.fat_g,
    )
    return await create_meal(db, user, data)


async def water_ml(db: AsyncSession, user_id: uuid.UUID, day: date) -> int:
    ml = await db.scalar(
        sa.select(WaterLog.ml).where(WaterLog.user_id == user_id, WaterLog.day == day)
    )
    return ml or 0


async def set_water(db: AsyncSession, user: users.User, day: date, ml: int) -> int:
    _not_future(day, user, "water_in_future")
    row = await db.scalar(
        sa.select(WaterLog).where(WaterLog.user_id == user.id, WaterLog.day == day)
    )
    old = row.ml if row else 0
    if old == ml:
        return ml
    if ml == 0:
        assert row is not None
        await db.delete(row)
        entity_id = row.id
    elif row is None:
        row = WaterLog(user_id=user.id, day=day, ml=ml)
        db.add(row)
        await db.flush()
        entity_id = row.id
    else:
        row.ml = ml
        entity_id = row.id
    await db.flush()
    await _record(
        db,
        user.id,
        "water",
        entity_id,
        ActivityAction.updated,
        {f"ml@{day.isoformat()}": [old, ml]},
    )
    return ml


# --- body log --------------------------------------------------------------------------


def _body_out(day: date, row: BodyMetric | None) -> BodyOut:
    if row is None:
        return BodyOut(day=day)
    out = BodyOut.model_validate(row)
    out.exists = True
    return out


async def get_body(db: AsyncSession, user: users.User, day: date) -> BodyOut:
    row = await db.scalar(
        sa.select(BodyMetric).where(BodyMetric.user_id == user.id, BodyMetric.day == day)
    )
    return _body_out(day, row)


async def list_body(
    db: AsyncSession, user: users.User, date_from: date, date_to: date
) -> list[BodyOut]:
    rows = await db.scalars(
        sa.select(BodyMetric)
        .where(
            BodyMetric.user_id == user.id, BodyMetric.day >= date_from, BodyMetric.day <= date_to
        )
        .order_by(BodyMetric.day.desc())
    )
    return [_body_out(r.day, r) for r in rows.all()]


BODY_FIELDS = ["weight_kg", "sleep_minutes", "measurements", "recovery_notes"]


async def put_body(db: AsyncSession, user: users.User, day: date, data: BodyIn) -> BodyOut:
    """Replace the day's body log; an all-empty log removes it."""
    _not_future(day, user, "body_in_future")
    values = data.model_dump()
    if values["recovery_notes"] is not None:
        values["recovery_notes"] = values["recovery_notes"].strip() or None
    row = await db.scalar(
        sa.select(BodyMetric).where(BodyMetric.user_id == user.id, BodyMetric.day == day)
    )
    empty = all(values[f] is None for f in BODY_FIELDS)
    if empty:
        if row is not None:
            await _record(db, user.id, "body", row.id, ActivityAction.deleted, None)
            await db.delete(row)
            await db.flush()
        return BodyOut(day=day)
    if row is None:
        row = BodyMetric(user_id=user.id, day=day, **values)
        db.add(row)
        await db.flush()
        await _record(
            db, user.id, "body", row.id, ActivityAction.created, activity.snapshot(row, BODY_FIELDS)
        )
    else:
        changes = activity.diff(row, values)
        for k, v in values.items():
            setattr(row, k, v)
        await db.flush()
        if changes:
            await _record(db, user.id, "body", row.id, ActivityAction.updated, changes)
    return _body_out(day, row)


# --- targets ---------------------------------------------------------------------------


async def get_targets(db: AsyncSession, user: users.User) -> TargetsOut:
    s = await users.get_settings(db, user.id)
    out = TargetsOut.model_validate({f: getattr(s, f) for f in TARGET_FIELDS})
    if s.workout_goal_id:
        out.workout_goal = (await goals.refs(db, user.id, {s.workout_goal_id})).get(
            s.workout_goal_id
        )
        if out.workout_goal is None:
            out.workout_goal_id = None
    return out


async def update_targets(db: AsyncSession, user: users.User, patch: TargetsPatch) -> TargetsOut:
    """Every target is nullable: null clears it."""
    s = await users.get_settings(db, user.id)
    data = patch.model_dump(exclude_unset=True)
    if data.get("workout_goal_id"):
        await goals.get_goal(db, user.id, data["workout_goal_id"])
    changes = activity.diff(s, data)
    for k, v in data.items():
        setattr(s, k, v)
    await db.flush()
    if changes:
        await _record(db, user.id, "fitness_targets", user.id, ActivityAction.updated, changes)
    return await get_targets(db, user)


# --- today and insights ----------------------------------------------------------------


async def _workouts_between(
    db: AsyncSession, user: users.User, first: date, last: date
) -> list[Workout]:
    start = day_bounds(first, user.timezone)[0]
    end = day_bounds(last, user.timezone)[1]
    rows = await db.scalars(
        sa.select(Workout)
        .where(Workout.user_id == user.id, Workout.started_at >= start, Workout.started_at < end)
        .order_by(Workout.started_at)
    )
    return list(rows.all())


async def _run_km(db: AsyncSession, user_id: uuid.UUID, first: date, last: date) -> float:
    m = await db.scalar(
        sa.select(sa.func.coalesce(sa.func.sum(Run.distance_m), 0)).where(
            Run.user_id == user_id, Run.day >= first, Run.day <= last
        )
    )
    return round((m or 0) / 1000, 2)


async def today(db: AsyncSession, user: users.User) -> FitnessToday:
    day = local_today(user.timezone)
    ws = stats.week_start(day)
    week = await _workouts_between(db, user, ws, day)
    todays = [w for w in week if local_today(user.timezone, w.started_at) == day]
    meals = await list_meals(db, user, day)
    open_row = await db.scalar(
        sa.select(Workout)
        .where(
            Workout.user_id == user.id,
            Workout.ended_at.is_(None),
            Workout.started_at >= utcnow() - timedelta(hours=18),
        )
        .order_by(Workout.started_at.desc())
        .limit(1)
    )
    return FitnessToday(
        date=day,
        targets=await get_targets(db, user),
        week_workouts=len(week),
        week_run_km=await _run_km(db, user.id, ws, day),
        workouts=await _summaries(db, user, todays),
        runs=await list_runs(db, user, date_from=day, date_to=day),
        meals=meals,
        totals=Totals(
            kcal=sum(m.kcal for m in meals),
            protein_g=round(sum(m.protein_g for m in meals), 1),
            carbs_g=round(sum(m.carbs_g for m in meals), 1),
            fat_g=round(sum(m.fat_g for m in meals), 1),
        ),
        water_ml=await water_ml(db, user.id, day),
        body=await get_body(db, user, day),
        open_workout=(await _summaries(db, user, [open_row]))[0] if open_row else None,
    )


async def insights(db: AsyncSession, user: users.User, weeks: int = 12) -> FitnessInsights:
    weeks = min(max(weeks, 1), MAX_INSIGHT_WEEKS)
    day = local_today(user.timezone)
    first = stats.week_start(day) - timedelta(weeks=weeks - 1)
    tz = user.timezone

    points = {
        first + timedelta(weeks=i): WeekPoint(week_start=first + timedelta(weeks=i))
        for i in range(weeks)
    }
    workouts = await _workouts_between(db, user, first, day)
    week_of = {w.id: stats.week_start(local_today(tz, w.started_at)) for w in workouts}
    for w in workouts:
        points[week_of[w.id]].workouts += 1
    for s in await _sets_of(db, [w.id for w in workouts]):
        points[week_of[s.workout_id]].volume_kg += (s.reps or 0) * (s.weight_kg or 0)
    runs = [r for r in await _all_runs(db, user.id) if first <= r.day <= day]
    for r in runs:
        points[stats.week_start(r.day)].run_km += r.distance_m / 1000
    for p in points.values():
        p.volume_kg = round(p.volume_kg, 1)
        p.run_km = round(p.run_km, 2)

    body = await db.execute(
        sa.select(BodyMetric.day, BodyMetric.weight_kg)
        .where(
            BodyMetric.user_id == user.id,
            BodyMetric.day >= first,
            BodyMetric.day <= day,
            BodyMetric.weight_kg.is_not(None),
        )
        .order_by(BodyMetric.day)
    )
    weights = [(d, float(w)) for d, w in body.all() if w is not None]
    avgs = stats.rolling_mean(weights)

    start, end = day_bounds(first, tz)[0], day_bounds(day, tz)[1]
    meal_rows = await db.scalars(
        sa.select(Meal).where(Meal.user_id == user.id, Meal.eaten_at >= start, Meal.eaten_at < end)
    )
    per_day: dict[date, list[float]] = {}
    for m in meal_rows.all():
        acc = per_day.setdefault(local_today(tz, m.eaten_at), [0, 0])
        acc[0] += m.kcal
        acc[1] += m.protein_g

    all_sets = await _history(
        db,
        user.id,
        set(
            (
                await db.scalars(
                    sa.select(WorkoutSet.exercise_id)
                    .where(WorkoutSet.user_id == user.id)
                    .distinct()
                )
            ).all()
        ),
    )
    exercises = await _exercises(db, user.id, set(all_sets))
    ex_records = sorted(
        (
            ExerciseRecord(exercise=exercises[e], records=_records_out([s for s, _ in items]))
            for e, items in all_sets.items()
            if e in exercises
        ),
        key=lambda r: -r.exercise.set_count,
    )
    best = stats.best_efforts(
        stats.RunLike(r.distance_m, r.duration_s) for r in await _all_runs(db, user.id)
    )

    return FitnessInsights(
        weeks=list(points.values()),
        pace=[
            PacePoint(
                day=r.day,
                distance_km=round(r.distance_m / 1000, 2),
                pace_s_per_km=round(stats.pace_s_per_km(r.distance_m, r.duration_s), 1),
            )
            for r in runs
        ],
        weight=[
            WeightPoint(day=d, weight_kg=w, avg_7=a)
            for (d, w), a in zip(weights, avgs, strict=True)
        ],
        nutrition=[
            NutritionPoint(day=d, kcal=int(v[0]), protein_g=round(v[1], 1))
            for d, v in sorted(per_day.items())
        ],
        exercise_records=ex_records,
        run_records=[
            RunRecord(
                distance=label,
                pace_s_per_km=round(best[label], 1),
                time_s=round(best[label] * d / 1000),
            )
            for label, d in stats.RUN_DISTANCES.items()
            if label in best
        ],
        targets=await get_targets(db, user),
    )


async def day_facts(db: AsyncSession, user: users.User, day: date) -> tuple[list[str], float]:
    """Workout names and run km on a local day, for the journal's day summary."""
    workouts = await _workouts_between(db, user, day, day)
    return [w.name for w in workouts], await _run_km(db, user.id, day, day)


# --- hooks -----------------------------------------------------------------------------


async def _adherence_by_goal(
    db: AsyncSession, user_id: uuid.UUID, tz_name: str, today_: date
) -> dict[uuid.UUID, float]:
    """30-day adherence to the weekly workout target, for the goal picked in targets."""
    s = await users.get_settings(db, user_id)
    if not s.workout_goal_id or not s.weekly_workout_target:
        return {}
    try:
        goal = await goals.get_goal(db, user_id, s.workout_goal_id)
    except NotFound:
        return {}
    lo = today_ - timedelta(days=GOAL_ADHERENCE_DAYS + 7)
    rows = await db.scalars(
        sa.select(Workout.started_at).where(
            Workout.user_id == user_id,
            Workout.started_at >= day_bounds(lo, tz_name)[0],
        )
    )
    per_day: dict[date, int] = defaultdict(int)
    for at in rows.all():
        per_day[local_today(tz_name, at)] += 1
    a = stats.workout_adherence(
        per_day, s.weekly_workout_target, goal.start_date, today_, GOAL_ADHERENCE_DAYS
    )
    return {goal.id: a} if a is not None else {}


async def _on_goal_deleted(db: AsyncSession, user_id: uuid.UUID, goal_id: uuid.UUID) -> None:
    s = await users.get_settings(db, user_id)
    if s.workout_goal_id == goal_id:
        s.workout_goal_id = None
        await db.flush()


def register_hooks() -> None:
    goals.stats_hooks.workout_adherence_by_goal = _adherence_by_goal
    goals.add_listener(goals.goal_deleted_listeners, _on_goal_deleted)


async def daily_activity(
    db: AsyncSession, user: users.User, first: date, last: date
) -> tuple[dict[date, int], dict[date, int]]:
    """(workouts and runs per local day, sleep minutes per day) for analytics (P6.5)."""
    start, _ = day_bounds(first, user.timezone)
    _, end = day_bounds(last, user.timezone)
    workouts = await db.execute(
        sa.select(sa.cast(sa.func.timezone(user.timezone, Workout.started_at), sa.Date)).where(
            Workout.user_id == user.id, Workout.started_at >= start, Workout.started_at < end
        )
    )
    active: dict[date, int] = {}
    for (d,) in workouts.all():
        active[d] = active.get(d, 0) + 1
    runs = await db.execute(
        sa.select(Run.day).where(Run.user_id == user.id, Run.day >= first, Run.day <= last)
    )
    for (d,) in runs.all():
        active[d] = active.get(d, 0) + 1
    sleep = await db.execute(
        sa.select(BodyMetric.day, BodyMetric.sleep_minutes).where(
            BodyMetric.user_id == user.id,
            BodyMetric.day >= first,
            BodyMetric.day <= last,
            BodyMetric.sleep_minutes.is_not(None),
        )
    )
    return active, {d: int(m or 0) for d, m in sleep.all()}
