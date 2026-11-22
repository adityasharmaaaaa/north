import uuid
from datetime import date

from fastapi import APIRouter, Query, Response

from app.modules.auth.deps import DB, CurrentUser
from app.modules.habits import service
from app.modules.habits.schemas import (
    HabitCreate,
    HabitMove,
    HabitOut,
    HabitPatch,
    HabitsToday,
    LogSet,
)

router = APIRouter(tags=["habits"])


@router.get("/habits", response_model=list[HabitOut])
async def list_habits(
    user: CurrentUser,
    db: DB,
    include_archived: bool = False,
    days: int = Query(default=28, ge=1, le=service.MAX_GRID_DAYS),
) -> list[HabitOut]:
    return await service.list_habits(db, user, include_archived=include_archived, days=days)


@router.get("/habits/today", response_model=HabitsToday)
async def habits_today(user: CurrentUser, db: DB) -> HabitsToday:
    return await service.today(db, user)


@router.post("/habits", response_model=HabitOut, status_code=201)
async def create_habit(data: HabitCreate, user: CurrentUser, db: DB) -> HabitOut:
    h = await service.create_habit(db, user, data)
    return await service.habit_out(db, user, h.id)


@router.get("/habits/{habit_id}", response_model=HabitOut)
async def get_habit(
    habit_id: uuid.UUID,
    user: CurrentUser,
    db: DB,
    days: int = Query(default=28, ge=1, le=service.MAX_GRID_DAYS),
) -> HabitOut:
    return await service.habit_out(db, user, habit_id, days)


@router.patch("/habits/{habit_id}", response_model=HabitOut)
async def update_habit(
    habit_id: uuid.UUID, patch: HabitPatch, user: CurrentUser, db: DB
) -> HabitOut:
    await service.update_habit(db, user, habit_id, patch)
    return await service.habit_out(db, user, habit_id)


@router.post("/habits/{habit_id}/move", response_model=HabitOut)
async def move_habit(habit_id: uuid.UUID, body: HabitMove, user: CurrentUser, db: DB) -> HabitOut:
    await service.move_habit(db, user, habit_id, body)
    return await service.habit_out(db, user, habit_id)


@router.delete("/habits/{habit_id}", status_code=204)
async def delete_habit(habit_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_habit(db, user, habit_id)
    return Response(status_code=204)


@router.put("/habits/{habit_id}/logs/{day}", response_model=HabitOut)
async def set_log(
    habit_id: uuid.UUID, day: date, body: LogSet, user: CurrentUser, db: DB
) -> HabitOut:
    await service.set_log(db, user, habit_id, day, body.count)
    return await service.habit_out(db, user, habit_id)
