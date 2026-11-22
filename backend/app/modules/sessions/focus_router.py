import uuid

from fastapi import APIRouter, Query, Response

from app.modules.auth.deps import DB, CurrentUser
from app.modules.sessions import analytics, focus, service
from app.modules.sessions.schemas import (
    FocusAnalytics,
    FocusStart,
    FocusStop,
    FocusSummary,
    SessionOut,
)

router = APIRouter(prefix="/focus", tags=["focus"])


@router.get("/current", response_model=SessionOut | None)
async def current(user: CurrentUser, db: DB) -> SessionOut | None:
    """The running focus session, if any. The clock is derived from its timestamps."""
    s = await focus.current(db, user.id)
    return await service.session_out(db, user, s.id) if s else None


@router.get("/summary", response_model=FocusSummary)
async def summary(user: CurrentUser, db: DB) -> FocusSummary:
    return await focus.summary(db, user)


@router.get("/analytics", response_model=FocusAnalytics)
async def focus_analytics(
    user: CurrentUser, db: DB, weeks: int = Query(default=12, ge=1, le=52)
) -> FocusAnalytics:
    """When you focus best, planned vs actual per week, and where attention goes."""
    return await analytics.analytics(db, user, weeks)


@router.post("/start", response_model=SessionOut, status_code=201)
async def start(data: FocusStart, user: CurrentUser, db: DB) -> SessionOut:
    s = await focus.start(db, user, data)
    return await service.session_out(db, user, s.id)


@router.post("/{session_id}/pause", response_model=SessionOut)
async def pause(session_id: uuid.UUID, user: CurrentUser, db: DB) -> SessionOut:
    await focus.pause(db, user, session_id)
    return await service.session_out(db, user, session_id)


@router.post("/{session_id}/resume", response_model=SessionOut)
async def resume(session_id: uuid.UUID, user: CurrentUser, db: DB) -> SessionOut:
    await focus.resume(db, user, session_id)
    return await service.session_out(db, user, session_id)


@router.post("/{session_id}/stop", response_model=SessionOut)
async def stop(session_id: uuid.UUID, data: FocusStop, user: CurrentUser, db: DB) -> SessionOut:
    """Stop the timer and record how it went."""
    await focus.stop(db, user, session_id, data)
    return await service.session_out(db, user, session_id)


@router.post("/{session_id}/discard", status_code=204)
async def discard(session_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    """Throw the running timer away (a planned session goes back to planned)."""
    await focus.discard(db, user, session_id)
    return Response(status_code=204)
