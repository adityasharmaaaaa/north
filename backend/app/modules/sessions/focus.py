"""Focus timer (Phase 3): a work session that is running *now*.

The timer lives on the session row, not in the browser: `actual_start_at`, `paused_at` and
`paused_seconds` are enough to derive the clock, so it survives reloads and second tabs.
Pomodoro breaks are pauses, so focused time never includes them. At most one session is
`in_progress` per user (partial unique index).

Starting on a task whose planned block is running adopts that planned session rather than
creating a second one; discarding it puts it back to planned."""

import uuid
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, Unprocessable
from app.core.time import day_bounds, local_today, utcnow
from app.modules.activity import service as activity
from app.modules.calendar import service as calendar
from app.modules.sessions.models import FocusMode, WorkSession
from app.modules.sessions.schemas import FocusStart, FocusStop, FocusSummary
from app.modules.sessions.service import (
    DONE,
    SESSION_FIELDS,
    _open_task,
    _record,
    focused_minutes,
    get_session,
)
from app.modules.tasks import service as tasks
from app.modules.users import service as users
from app.shared.enums import ActivityAction, Actor, SessionStatus

# A planned block counts as "running now" from a little before it starts.
EARLY_START = timedelta(minutes=15)
_TIMER_FIELDS = ("mode", "target_minutes", "paused_at", "interval_started_at")
# A pomodoro round paused within this much of its end still counts as done.
ROUND_SLACK = timedelta(minutes=1)
_REFLECTION = (
    "focus_rating",
    "distractions",
    "distraction_notes",
    "difficulty",
    "productivity",
    "work_done",
)


def focused_seconds(s: WorkSession, now: datetime) -> int:
    """Time actually worked: wall time since start minus pauses (including a pause that is
    still going on)."""
    if s.actual_start_at is None:
        return 0
    end = s.actual_end_at or now
    paused = s.paused_seconds
    if s.paused_at is not None and s.status == SessionStatus.in_progress:
        paused += int((now - s.paused_at).total_seconds())
    return max(0, int((end - s.actual_start_at).total_seconds()) - paused)


async def current(db: AsyncSession, user_id: uuid.UUID) -> WorkSession | None:
    return await db.scalar(
        sa.select(WorkSession).where(
            WorkSession.user_id == user_id, WorkSession.status == SessionStatus.in_progress
        )
    )


def _already_running() -> Conflict:
    return Conflict(
        "A focus session is already running. Stop or discard it first.",
        code="focus_already_running",
    )


async def _running_block_session(
    db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID, now: datetime
) -> WorkSession | None:
    block = calendar.CalendarEvent
    return await db.scalar(
        sa.select(WorkSession)
        .join(block, block.id == WorkSession.calendar_event_id)
        .where(
            WorkSession.user_id == user_id,
            WorkSession.task_id == task_id,
            WorkSession.status == SessionStatus.planned,
            block.deleted_at.is_(None),
            block.start_at <= now + EARLY_START,
            block.end_at > now,
        )
        .order_by(block.start_at)
        .limit(1)
    )


async def start(
    db: AsyncSession, user: users.User, data: FocusStart, actor: Actor = Actor.user
) -> WorkSession:
    if await current(db, user.id) is not None:
        raise _already_running()
    now = utcnow()
    target = data.target_minutes
    if data.mode == FocusMode.pomodoro and target is None:
        target = (await users.get_settings(db, user.id)).pomodoro_work_minutes

    s: WorkSession | None = None
    if data.session_id is not None:
        s = await get_session(db, user.id, data.session_id)
        if s.status != SessionStatus.planned:
            raise Unprocessable(
                "Only a planned session can be started.", code="session_not_startable"
            )
        if s.task_id is not None:
            await _open_task(db, user.id, s.task_id)
    elif data.task_id is not None:
        await _open_task(db, user.id, data.task_id)
        s = await _running_block_session(db, user.id, data.task_id, now)

    elif data.topic_id is not None:
        await tasks.check_topic(db, user.id, data.topic_id)

    created = s is None
    if s is None:
        s = WorkSession(user_id=user.id, task_id=data.task_id, topic_id=data.topic_id)
        db.add(s)
    s.status = SessionStatus.in_progress
    s.actual_start_at, s.actual_end_at, s.actual_minutes = now, None, None
    s.mode, s.target_minutes = data.mode, target
    s.paused_at, s.paused_seconds = None, 0
    s.interval_started_at, s.cycles = now, 0
    if data.notes is not None:
        s.notes = data.notes
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as e:  # a second tab won the race
        raise _already_running() from e
    if created:
        await _record(
            db, user.id, s, ActivityAction.created, activity.snapshot(s, SESSION_FIELDS), actor
        )
    else:
        await _record(
            db,
            user.id,
            s,
            ActivityAction.status_changed,
            {"status": ["planned", "in_progress"]},
            actor,
        )
    return s


async def _running(db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID) -> WorkSession:
    s = await get_session(db, user_id, session_id)
    if s.status != SessionStatus.in_progress:
        raise Conflict("This session isn't running.", code="focus_not_running")
    return s


async def pause(db: AsyncSession, user: users.User, session_id: uuid.UUID) -> WorkSession:
    """Pause the timer. In pomodoro mode this is the break between rounds: a round that ran
    (nearly) its full length counts toward `cycles`, which picks short or long breaks."""
    s = await _running(db, user.id, session_id)
    if s.paused_at is None:
        now = utcnow()
        if (
            s.mode == FocusMode.pomodoro
            and s.target_minutes
            and s.interval_started_at is not None
            and now - s.interval_started_at >= timedelta(minutes=s.target_minutes) - ROUND_SLACK
        ):
            s.cycles += 1
        s.paused_at = now
        await db.flush()
    return s


def _fold_pause(s: WorkSession, now: datetime) -> None:
    if s.paused_at is not None:
        s.paused_seconds += max(0, int((now - s.paused_at).total_seconds()))
        s.paused_at = None


async def resume(db: AsyncSession, user: users.User, session_id: uuid.UUID) -> WorkSession:
    s = await _running(db, user.id, session_id)
    now = utcnow()
    if s.paused_at is not None:
        _fold_pause(s, now)
        s.interval_started_at = now  # the next round starts now
    await db.flush()
    return s


async def stop(
    db: AsyncSession,
    user: users.User,
    session_id: uuid.UUID,
    data: FocusStop,
    actor: Actor = Actor.user,
) -> WorkSession:
    s = await _running(db, user.id, session_id)
    now = utcnow()
    _fold_pause(s, now)
    s.actual_end_at = now
    s.actual_minutes = round(focused_seconds(s, now) / 60)
    s.status = data.status
    for field in _REFLECTION:
        setattr(s, field, getattr(data, field))
    if data.notes is not None:
        s.notes = data.notes
    await db.flush()
    await _record(
        db,
        user.id,
        s,
        ActivityAction.status_changed,
        {
            "status": ["in_progress", s.status.value],
            "actual_minutes": [None, s.actual_minutes],
        },
        actor,
    )
    return s


async def discard(
    db: AsyncSession, user: users.User, session_id: uuid.UUID, actor: Actor = Actor.user
) -> WorkSession | None:
    """Throw the running timer away. A planned session goes back to planned; an ad-hoc one
    is deleted. Returns the session if it still exists."""
    s = await _running(db, user.id, session_id)
    if s.calendar_event_id is None:
        await _record(db, user.id, s, ActivityAction.deleted, None, actor)
        await db.delete(s)
        await db.flush()
        return None
    s.status = SessionStatus.planned
    s.actual_start_at = s.actual_end_at = s.actual_minutes = None
    for field in _TIMER_FIELDS:
        setattr(s, field, None)
    s.paused_seconds = s.cycles = 0
    await db.flush()
    await _record(
        db, user.id, s, ActivityAction.status_changed, {"status": ["in_progress", "planned"]}, actor
    )
    return s


async def summary(db: AsyncSession, user: users.User) -> FocusSummary:
    settings = await users.get_settings(db, user.id)
    now = utcnow()
    today = local_today(user.timezone, now)
    day_start, day_end = day_bounds(today, user.timezone)
    week_first = today - timedelta(days=(today.weekday() - settings.week_starts_on) % 7)
    week_start, _ = day_bounds(week_first, user.timezone)
    week_end, _ = day_bounds(week_first + timedelta(days=7), user.timezone)
    sessions_today = await db.scalar(
        sa.select(sa.func.count()).where(
            WorkSession.user_id == user.id,
            WorkSession.status.in_(DONE),
            WorkSession.actual_start_at >= day_start,
            WorkSession.actual_start_at < day_end,
        )
    )
    avg = await db.scalar(
        sa.select(sa.func.avg(WorkSession.focus_rating)).where(
            WorkSession.user_id == user.id,
            WorkSession.status.in_(DONE),
            WorkSession.actual_start_at >= now - timedelta(days=7),
        )
    )
    return FocusSummary(
        today_minutes=await focused_minutes(db, user.id, day_start, day_end),
        week_minutes=await focused_minutes(db, user.id, week_start, week_end),
        daily_target_minutes=settings.daily_focus_target_minutes,
        weekly_target_minutes=settings.weekly_focus_target_minutes,
        sessions_today=int(sessions_today or 0),
        avg_focus_rating_7d=round(float(avg), 1) if avg is not None else None,
    )
