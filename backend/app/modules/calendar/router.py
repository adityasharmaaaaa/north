"""Calendar event CRUD and free time. The combined feed (events + work blocks + task due
items) lives in the sessions module, which is the layer that can see tasks and events."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Query, Response

from app.core.time import ensure_aware
from app.modules.auth.deps import DB, CurrentUser
from app.modules.calendar import service
from app.modules.calendar.schemas import (
    EventCreate,
    EventOut,
    EventPatch,
    FreeSlotOut,
    FreeTimeOut,
)
from app.shared.enums import EditScope

router = APIRouter(prefix="/calendar", tags=["calendar"])


@router.post("/events", response_model=EventOut, status_code=201)
async def create_event(data: EventCreate, user: CurrentUser, db: DB) -> EventOut:
    return EventOut.model_validate(await service.create_event(db, user, data))


@router.get("/events/{event_id}", response_model=EventOut)
async def get_event(event_id: uuid.UUID, user: CurrentUser, db: DB) -> EventOut:
    return EventOut.model_validate(await service.get_event(db, user.id, event_id))


@router.patch("/events/{event_id}", response_model=EventOut)
async def patch_event(
    event_id: uuid.UUID,
    patch: EventPatch,
    user: CurrentUser,
    db: DB,
    scope: EditScope = EditScope.all,
    occurrence_start: datetime | None = None,
) -> EventOut:
    ev = await service.update_event(
        db,
        user,
        event_id,
        patch,
        scope,
        ensure_aware(occurrence_start) if occurrence_start else None,
    )
    return EventOut.model_validate(ev)


@router.delete("/events/{event_id}", status_code=204)
async def delete_event(
    event_id: uuid.UUID,
    user: CurrentUser,
    db: DB,
    scope: EditScope = EditScope.all,
    occurrence_start: datetime | None = None,
) -> Response:
    await service.delete_event(
        db,
        user,
        event_id,
        scope,
        ensure_aware(occurrence_start) if occurrence_start else None,
    )
    return Response(status_code=204)


@router.get("/free-time", response_model=FreeTimeOut)
async def free_time(
    user: CurrentUser,
    db: DB,
    start: datetime,
    end: datetime,
    min_minutes: int = Query(5, ge=1, le=240),
) -> FreeTimeOut:
    lo, hi = service.check_window(start, end)
    slots = await service.free_time(db, user, lo, hi, min_minutes)
    return FreeTimeOut(
        slots=[
            FreeSlotOut(start=s.start, end=s.end, minutes=s.minutes, purpose=s.purpose)
            for s in slots
        ],
        total_minutes=sum(s.minutes for s in slots),
    )
