import uuid
from datetime import datetime

from fastapi import APIRouter, Query, Response

from app.modules.auth.deps import DB, CurrentUser
from app.modules.calendar import service as calendar
from app.modules.sessions import service
from app.modules.sessions.schemas import FeedItem, LogIn, ScheduleIn, SessionOut, SessionPatch
from app.shared.enums import SessionStatus

router = APIRouter(tags=["sessions"])


@router.get("/calendar/feed", response_model=list[FeedItem], tags=["calendar"])
async def calendar_feed(
    user: CurrentUser, db: DB, start: datetime, end: datetime
) -> list[FeedItem]:
    lo, hi = calendar.check_window(start, end)
    return await service.feed(db, user, lo, hi)


@router.post("/tasks/{task_id}/sessions", response_model=SessionOut, status_code=201)
async def schedule_task(
    task_id: uuid.UUID, data: ScheduleIn, user: CurrentUser, db: DB
) -> SessionOut:
    s = await service.schedule_task(db, user, task_id, data)
    return await service.session_out(db, user, s.id)


@router.post("/tasks/{task_id}/sessions/log", response_model=SessionOut, status_code=201)
async def log_time(task_id: uuid.UUID, data: LogIn, user: CurrentUser, db: DB) -> SessionOut:
    s = await service.log_time(db, user, task_id, data)
    return await service.session_out(db, user, s.id)


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(
    user: CurrentUser,
    db: DB,
    start: datetime | None = None,
    end: datetime | None = None,
    task_id: uuid.UUID | None = None,
    topic_id: uuid.UUID | None = None,
    status: list[SessionStatus] | None = Query(None),
    needs_review: bool = False,
    limit: int = Query(500, ge=1, le=1000),
) -> list[SessionOut]:
    return await service.list_sessions(
        db,
        user,
        start=start,
        end=end,
        task_id=task_id,
        topic_id=topic_id,
        status=status,
        review_only=needs_review,
        limit=limit,
    )


@router.get("/sessions/{session_id}", response_model=SessionOut)
async def get_session(session_id: uuid.UUID, user: CurrentUser, db: DB) -> SessionOut:
    return await service.session_out(db, user, session_id)


@router.patch("/sessions/{session_id}", response_model=SessionOut)
async def patch_session(
    session_id: uuid.UUID, patch: SessionPatch, user: CurrentUser, db: DB
) -> SessionOut:
    await service.update_session(db, user, session_id, patch)
    return await service.session_out(db, user, session_id)


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(session_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_session(db, user, session_id)
    return Response(status_code=204)
