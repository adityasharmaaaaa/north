import uuid
from datetime import date, datetime

from fastapi import APIRouter, Query, Response

from app.modules.auth.deps import DB, CurrentUser
from app.modules.fitness import service
from app.modules.fitness.schemas import (
    BodyIn,
    BodyOut,
    ExerciseCreate,
    ExerciseDetail,
    ExerciseOut,
    ExercisePatch,
    FitnessInsights,
    FitnessToday,
    MealCreate,
    MealOut,
    MealPatch,
    RoutineCreate,
    RoutineOut,
    RoutinePatch,
    RunCreate,
    RunOut,
    RunPatch,
    SavedMealCreate,
    SavedMealOut,
    SetCreate,
    SetOut,
    SetPatch,
    TargetsOut,
    TargetsPatch,
    WaterSet,
    WorkoutCreate,
    WorkoutDetail,
    WorkoutPatch,
    WorkoutSummary,
)
from app.shared.schemas import Schema

router = APIRouter(prefix="/fitness", tags=["fitness"])


class SavedMealLog(Schema):
    eaten_at: datetime | None = None


class WaterOut(Schema):
    day: date
    ml: int


# --- overview --------------------------------------------------------------------------


@router.get("/today", response_model=FitnessToday)
async def fitness_today(user: CurrentUser, db: DB) -> FitnessToday:
    return await service.today(db, user)


@router.get("/insights", response_model=FitnessInsights)
async def fitness_insights(
    user: CurrentUser, db: DB, weeks: int = Query(default=12, ge=1, le=service.MAX_INSIGHT_WEEKS)
) -> FitnessInsights:
    return await service.insights(db, user, weeks)


@router.get("/targets", response_model=TargetsOut)
async def get_targets(user: CurrentUser, db: DB) -> TargetsOut:
    return await service.get_targets(db, user)


@router.patch("/targets", response_model=TargetsOut)
async def update_targets(patch: TargetsPatch, user: CurrentUser, db: DB) -> TargetsOut:
    return await service.update_targets(db, user, patch)


# --- exercises -------------------------------------------------------------------------


@router.get("/exercises", response_model=list[ExerciseOut])
async def list_exercises(
    user: CurrentUser, db: DB, include_archived: bool = False
) -> list[ExerciseOut]:
    return await service.list_exercises(db, user, include_archived=include_archived)


@router.post("/exercises", response_model=ExerciseOut, status_code=201)
async def create_exercise(data: ExerciseCreate, user: CurrentUser, db: DB) -> ExerciseOut:
    return await service.create_exercise(db, user, data)


@router.get("/exercises/{exercise_id}", response_model=ExerciseDetail)
async def get_exercise(exercise_id: uuid.UUID, user: CurrentUser, db: DB) -> ExerciseDetail:
    return await service.exercise_detail(db, user, exercise_id)


@router.patch("/exercises/{exercise_id}", response_model=ExerciseOut)
async def update_exercise(
    exercise_id: uuid.UUID, patch: ExercisePatch, user: CurrentUser, db: DB
) -> ExerciseOut:
    return await service.update_exercise(db, user, exercise_id, patch)


@router.delete("/exercises/{exercise_id}", status_code=204)
async def delete_exercise(exercise_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_exercise(db, user, exercise_id)
    return Response(status_code=204)


# --- routines --------------------------------------------------------------------------


@router.get("/routines", response_model=list[RoutineOut])
async def list_routines(
    user: CurrentUser, db: DB, include_archived: bool = False
) -> list[RoutineOut]:
    return await service.list_routines(db, user, include_archived=include_archived)


@router.post("/routines", response_model=RoutineOut, status_code=201)
async def create_routine(data: RoutineCreate, user: CurrentUser, db: DB) -> RoutineOut:
    return await service.create_routine(db, user, data)


@router.get("/routines/{routine_id}", response_model=RoutineOut)
async def get_routine(routine_id: uuid.UUID, user: CurrentUser, db: DB) -> RoutineOut:
    return await service.routine_out(db, user, routine_id)


@router.patch("/routines/{routine_id}", response_model=RoutineOut)
async def update_routine(
    routine_id: uuid.UUID, patch: RoutinePatch, user: CurrentUser, db: DB
) -> RoutineOut:
    return await service.update_routine(db, user, routine_id, patch)


@router.delete("/routines/{routine_id}", status_code=204)
async def delete_routine(routine_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_routine(db, user, routine_id)
    return Response(status_code=204)


# --- workouts and sets -----------------------------------------------------------------


@router.get("/workouts", response_model=list[WorkoutSummary])
async def list_workouts(
    user: CurrentUser,
    db: DB,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=500),
) -> list[WorkoutSummary]:
    return await service.list_workouts(db, user, date_from=date_from, date_to=date_to, limit=limit)


@router.post("/workouts", response_model=WorkoutDetail, status_code=201)
async def create_workout(data: WorkoutCreate, user: CurrentUser, db: DB) -> WorkoutDetail:
    w = await service.create_workout(db, user, data)
    return await service.workout_detail(db, user, w.id)


@router.get("/workouts/{workout_id}", response_model=WorkoutDetail)
async def get_workout(workout_id: uuid.UUID, user: CurrentUser, db: DB) -> WorkoutDetail:
    return await service.workout_detail(db, user, workout_id)


@router.patch("/workouts/{workout_id}", response_model=WorkoutDetail)
async def update_workout(
    workout_id: uuid.UUID, patch: WorkoutPatch, user: CurrentUser, db: DB
) -> WorkoutDetail:
    await service.update_workout(db, user, workout_id, patch)
    return await service.workout_detail(db, user, workout_id)


@router.delete("/workouts/{workout_id}", status_code=204)
async def delete_workout(workout_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_workout(db, user, workout_id)
    return Response(status_code=204)


@router.post("/workouts/{workout_id}/sets", response_model=SetOut, status_code=201)
async def add_set(workout_id: uuid.UUID, data: SetCreate, user: CurrentUser, db: DB) -> SetOut:
    return await service.add_set(db, user, workout_id, data)


@router.patch("/sets/{set_id}", response_model=SetOut)
async def update_set(set_id: uuid.UUID, patch: SetPatch, user: CurrentUser, db: DB) -> SetOut:
    return await service.update_set(db, user, set_id, patch)


@router.delete("/sets/{set_id}", status_code=204)
async def delete_set(set_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_set(db, user, set_id)
    return Response(status_code=204)


# --- runs ------------------------------------------------------------------------------


@router.get("/runs", response_model=list[RunOut])
async def list_runs(
    user: CurrentUser,
    db: DB,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
) -> list[RunOut]:
    return await service.list_runs(db, user, date_from=date_from, date_to=date_to)


@router.post("/runs", response_model=RunOut, status_code=201)
async def create_run(data: RunCreate, user: CurrentUser, db: DB) -> RunOut:
    return await service.create_run(db, user, data)


@router.patch("/runs/{run_id}", response_model=RunOut)
async def update_run(run_id: uuid.UUID, patch: RunPatch, user: CurrentUser, db: DB) -> RunOut:
    return await service.update_run(db, user, run_id, patch)


@router.delete("/runs/{run_id}", status_code=204)
async def delete_run(run_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_run(db, user, run_id)
    return Response(status_code=204)


# --- nutrition -------------------------------------------------------------------------


@router.get("/meals", response_model=list[MealOut])
async def list_meals(user: CurrentUser, db: DB, day: date) -> list[MealOut]:
    return await service.list_meals(db, user, day)


@router.post("/meals", response_model=MealOut, status_code=201)
async def create_meal(data: MealCreate, user: CurrentUser, db: DB) -> MealOut:
    return await service.create_meal(db, user, data)


@router.patch("/meals/{meal_id}", response_model=MealOut)
async def update_meal(meal_id: uuid.UUID, patch: MealPatch, user: CurrentUser, db: DB) -> MealOut:
    return await service.update_meal(db, user, meal_id, patch)


@router.delete("/meals/{meal_id}", status_code=204)
async def delete_meal(meal_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_meal(db, user, meal_id)
    return Response(status_code=204)


@router.get("/saved-meals", response_model=list[SavedMealOut])
async def list_saved_meals(user: CurrentUser, db: DB) -> list[SavedMealOut]:
    return await service.list_saved_meals(db, user)


@router.post("/saved-meals", response_model=SavedMealOut, status_code=201)
async def create_saved_meal(data: SavedMealCreate, user: CurrentUser, db: DB) -> SavedMealOut:
    return await service.create_saved_meal(db, user, data)


@router.delete("/saved-meals/{saved_id}", status_code=204)
async def delete_saved_meal(saved_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_saved_meal(db, user, saved_id)
    return Response(status_code=204)


@router.post("/saved-meals/{saved_id}/log", response_model=MealOut, status_code=201)
async def log_saved_meal(
    saved_id: uuid.UUID, body: SavedMealLog, user: CurrentUser, db: DB
) -> MealOut:
    return await service.log_saved_meal(db, user, saved_id, body.eaten_at)


@router.put("/water/{day}", response_model=WaterOut)
async def set_water(day: date, body: WaterSet, user: CurrentUser, db: DB) -> WaterOut:
    return WaterOut(day=day, ml=await service.set_water(db, user, day, body.ml))


# --- body log --------------------------------------------------------------------------


@router.get("/body", response_model=list[BodyOut])
async def list_body(
    user: CurrentUser,
    db: DB,
    date_from: date = Query(alias="from"),
    date_to: date = Query(alias="to"),
) -> list[BodyOut]:
    return await service.list_body(db, user, date_from, date_to)


@router.get("/body/{day}", response_model=BodyOut)
async def get_body(day: date, user: CurrentUser, db: DB) -> BodyOut:
    return await service.get_body(db, user, day)


@router.put("/body/{day}", response_model=BodyOut)
async def put_body(day: date, body: BodyIn, user: CurrentUser, db: DB) -> BodyOut:
    return await service.put_body(db, user, day, body)
