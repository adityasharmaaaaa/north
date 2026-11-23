"""Work sessions: the piece that links a task to the calendar.

A session is one attempt to work on a task. Planned time lives on its work block (a
`calendar_events` row with kind=work_block, 1:1); actual time lives on the session
(invariant 2). This module also owns the unified calendar feed, because it is the layer that
can see events, work blocks and task due dates together.

At startup it registers hooks into the tasks module (minutes, session lists, cancelling
future sessions) and the goals module (planned vs actual minutes)."""

import uuid
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import local_midnight, local_today, minutes_between, utcnow
from app.modules.activity import service as activity
from app.modules.calendar import service as calendar
from app.modules.goals import service as goals
from app.modules.sessions.models import WorkSession
from app.modules.sessions.schemas import FeedItem, LogIn, ScheduleIn, SessionOut, SessionPatch
from app.modules.tasks import service as tasks
from app.modules.tasks.schemas import TaskRef, TaskSessionOut
from app.modules.users import service as users
from app.shared.enums import (
    ActivityAction,
    Actor,
    EventKind,
    SessionStatus,
    Source,
    TaskStatus,
)

__all__ = ["WorkSession", "register_hooks"]

Minutes = tuple[int, int]
DONE = (SessionStatus.completed, SessionStatus.partial)
SESSION_FIELDS = ["task_id", "calendar_event_id", "status", "actual_minutes"]
_ACTUAL_FIELDS = ("actual_start_at", "actual_end_at", "actual_minutes")


# --- lookups ---------------------------------------------------------------------------


async def get_session(db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID) -> WorkSession:
    s = await db.get(WorkSession, session_id)
    if s is None or s.user_id != user_id:
        raise NotFound("Session not found.", code="session_not_found")
    return s


def needs_review(s: WorkSession, block: calendar.CalendarEvent | None, now: datetime) -> bool:
    """Invariant 11: a planned session whose block has already ended."""
    return (
        s.status == SessionStatus.planned
        and block is not None
        and block.end_at is not None
        and block.end_at <= now
    )


async def decorate(
    db: AsyncSession, user_id: uuid.UUID, rows: list[WorkSession]
) -> list[SessionOut]:
    if not rows:
        return []
    now = utcnow()
    blocks = await calendar.events_by_ids(
        db, user_id, {s.calendar_event_id for s in rows if s.calendar_event_id}
    )
    task_rows = await tasks.get_tasks(
        db, user_id, {s.task_id for s in rows if s.task_id}, include_deleted=True
    )
    goal_refs = await goals.refs(db, user_id, {t.goal_id for t in task_rows.values() if t.goal_id})
    topic_ids = {s.topic_id for s in rows if s.topic_id} | {
        t.topic_id for t in task_rows.values() if t.topic_id
    }
    topics = await tasks.topic_links(db, user_id, topic_ids)
    out = []
    for s in rows:
        item = SessionOut.model_validate(s)
        block = blocks.get(s.calendar_event_id) if s.calendar_event_id else None
        if block is not None:
            item.planned_start_at, item.planned_end_at = block.start_at, block.end_at
        item.needs_review = needs_review(s, block, now)
        task = task_rows.get(s.task_id) if s.task_id else None
        topic_id = s.topic_id
        if task is not None:
            item.task = TaskRef.model_validate(task)
            item.goal = goal_refs.get(task.goal_id) if task.goal_id else None
            topic_id = task.topic_id
        item.topic = topics.get(topic_id) if topic_id else None
        out.append(item)
    return out


async def list_sessions(
    db: AsyncSession,
    user: users.User,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    task_id: uuid.UUID | None = None,
    topic_id: uuid.UUID | None = None,
    status: list[SessionStatus] | None = None,
    review_only: bool = False,
    limit: int = 500,
) -> list[SessionOut]:
    block = calendar.CalendarEvent
    when = sa.func.coalesce(block.start_at, WorkSession.actual_start_at, WorkSession.created_at)
    stmt = (
        sa.select(WorkSession)
        .outerjoin(block, block.id == WorkSession.calendar_event_id)
        .where(WorkSession.user_id == user.id)
    )
    if start is not None:
        stmt = stmt.where(when >= start)
    if end is not None:
        stmt = stmt.where(when < end)
    if task_id is not None:
        stmt = stmt.where(WorkSession.task_id == task_id)
    if topic_id is not None:
        task = tasks.Task
        stmt = stmt.where(
            sa.or_(
                WorkSession.topic_id == topic_id,
                WorkSession.task_id.in_(sa.select(task.id).where(task.topic_id == topic_id)),
            )
        )
    if status:
        stmt = stmt.where(WorkSession.status.in_(status))
    if review_only:
        stmt = stmt.where(
            WorkSession.status == SessionStatus.planned,
            block.deleted_at.is_(None),
            block.end_at <= utcnow(),
        )
    rows = list((await db.scalars(stmt.order_by(when, WorkSession.id).limit(limit))).all())
    items = await decorate(db, user.id, rows)
    if review_only:
        # Sessions of deleted tasks are history, not something to review.
        live = await tasks.get_tasks(db, user.id, {i.task_id for i in items if i.task_id})
        items = [i for i in items if i.task_id is None or i.task_id in live]
    return items


async def session_out(db: AsyncSession, user: users.User, session_id: uuid.UUID) -> SessionOut:
    return (await decorate(db, user.id, [await get_session(db, user.id, session_id)]))[0]


# --- writes ----------------------------------------------------------------------------


async def _record(
    db: AsyncSession,
    user_id: uuid.UUID,
    s: WorkSession,
    action: ActivityAction,
    changes: dict[str, Any] | None,
    actor: Actor,
) -> None:
    await activity.record(
        db,
        user_id=user_id,
        entity_type="work_session",
        entity_id=s.id,
        action=action,
        actor=actor,
        changes=changes,
    )


async def _open_task(db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID) -> tasks.Task:
    task = await tasks.get_task(db, user_id, task_id)
    if task.status in (TaskStatus.completed, TaskStatus.archived):
        raise Unprocessable("Reopen the task before scheduling it.", code="task_closed")
    return task


async def schedule_task(
    db: AsyncSession,
    user: users.User,
    task_id: uuid.UUID,
    data: ScheduleIn,
    actor: Actor = Actor.user,
) -> WorkSession:
    """Create a planned session and its work block in one transaction."""
    task = await _open_task(db, user.id, task_id)
    block = await calendar.create_work_block(
        db, user, data.start_at, data.end_at, actor=actor, flexibility=data.flexibility
    )
    s = WorkSession(
        user_id=user.id,
        task_id=task.id,
        calendar_event_id=block.id,
        status=SessionStatus.planned,
        notes=data.notes,
        source=Source.ai if actor == Actor.ai else Source.user,
    )
    db.add(s)
    await db.flush()
    await _record(
        db, user.id, s, ActivityAction.created, activity.snapshot(s, SESSION_FIELDS), actor
    )
    return s


async def log_time(
    db: AsyncSession, user: users.User, task_id: uuid.UUID, data: LogIn, actor: Actor = Actor.user
) -> WorkSession:
    """Record time worked after the fact. No calendar block is created."""
    task = await tasks.get_task(db, user.id, task_id)
    start, end, minutes = data.actual_start_at, data.actual_end_at, data.actual_minutes
    if minutes is None:
        assert start is not None and end is not None
        minutes = minutes_between(start, end)
    if start is None and end is None:
        end = utcnow()
        start = end - timedelta(minutes=minutes)
    elif start is None:
        assert end is not None
        start = end - timedelta(minutes=minutes)
    elif end is None:
        end = start + timedelta(minutes=minutes)
    s = WorkSession(
        user_id=user.id,
        task_id=task.id,
        status=data.status,
        actual_start_at=start,
        actual_end_at=end,
        actual_minutes=minutes,
        notes=data.notes,
    )
    db.add(s)
    await db.flush()
    await _record(
        db, user.id, s, ActivityAction.created, activity.snapshot(s, SESSION_FIELDS), actor
    )
    return s


async def update_session(
    db: AsyncSession,
    user: users.User,
    session_id: uuid.UUID,
    patch: SessionPatch,
    actor: Actor = Actor.user,
) -> WorkSession:
    """Status changes and actual-time edits. Completing a planned session without actual
    times takes the planned slot as the actual time."""
    s = await get_session(db, user.id, session_id)
    data = patch.model_dump(exclude_unset=True)
    if "status" in data and data["status"] is None:
        raise Unprocessable("status cannot be null.", code="null_not_allowed")
    before = {f: getattr(s, f) for f in ("status", *_ACTUAL_FIELDS, "notes")}
    block = (
        (await calendar.events_by_ids(db, user.id, {s.calendar_event_id})).get(s.calendar_event_id)
        if s.calendar_event_id
        else None
    )
    now = utcnow()
    for key in (*_ACTUAL_FIELDS, "notes"):
        if key in data:
            setattr(s, key, data[key])
    status: SessionStatus = data.get("status", s.status)
    times_given = "actual_start_at" in data or "actual_end_at" in data
    minutes_given = "actual_minutes" in data and data["actual_minutes"] is not None

    if status == SessionStatus.planned:
        if block is None:
            raise Unprocessable(
                "Only sessions with a calendar block can be planned.",
                code="planned_requires_block",
            )
        s.actual_start_at = s.actual_end_at = s.actual_minutes = None
    elif status == SessionStatus.in_progress:
        if before["status"] != SessionStatus.in_progress and await db.scalar(
            sa.select(WorkSession.id).where(
                WorkSession.user_id == user.id,
                WorkSession.status == SessionStatus.in_progress,
                WorkSession.id != s.id,
            )
        ):
            raise Conflict(
                "A focus session is already running. Stop or discard it first.",
                code="focus_already_running",
            )
        s.actual_start_at = s.actual_start_at or now
    elif status in DONE:
        if s.paused_at is not None:  # a paused timer: the pause ends now
            s.paused_seconds += max(0, int((now - s.paused_at).total_seconds()))
            s.paused_at = None
        if s.actual_start_at and not s.actual_end_at and not minutes_given:
            s.actual_end_at = max(now, s.actual_start_at)
        if s.actual_minutes is None and not s.actual_start_at and status == SessionStatus.completed:
            if block is None or block.start_at is None or block.end_at is None:
                raise Unprocessable(
                    "Give actual_minutes or actual times.", code="actual_minutes_required"
                )
            s.actual_start_at, s.actual_end_at = block.start_at, block.end_at
        if (
            s.actual_start_at
            and s.actual_end_at
            and not minutes_given
            and (times_given or s.actual_minutes is None)
        ):
            s.actual_minutes = max(
                0,
                minutes_between(s.actual_start_at, s.actual_end_at) - s.paused_seconds // 60,
            )
        if s.actual_minutes is None:
            raise Unprocessable(
                "Give actual_minutes or actual times.", code="actual_minutes_required"
            )
    if s.actual_start_at and s.actual_end_at and s.actual_end_at < s.actual_start_at:
        raise Unprocessable("actual_end_at must be after actual_start_at.", code="invalid_times")
    s.status = status
    await db.flush()
    changes = {
        k: [activity.jsonable(v), activity.jsonable(getattr(s, k))]
        for k, v in before.items()
        if getattr(s, k) != v
    }
    if changes:
        await _record(
            db,
            user.id,
            s,
            ActivityAction.status_changed if "status" in changes else ActivityAction.updated,
            changes,
            actor,
        )
    return s


async def delete_session(
    db: AsyncSession, user: users.User, session_id: uuid.UUID, actor: Actor = Actor.user
) -> None:
    """Only planned sessions can be deleted; their block goes with them. Anything that
    happened (completed, partial, missed, skipped) stays as history."""
    s = await get_session(db, user.id, session_id)
    if s.status != SessionStatus.planned:
        raise Conflict(
            "Only planned sessions can be deleted. Past sessions are kept as history.",
            code="session_not_deletable",
        )
    await _remove_planned(db, user.id, s, actor)


async def _remove_planned(
    db: AsyncSession, user_id: uuid.UUID, s: WorkSession, actor: Actor
) -> None:
    if s.calendar_event_id:
        await calendar.delete_work_block(db, user_id, s.calendar_event_id, actor)
    await _record(db, user_id, s, ActivityAction.deleted, None, actor)
    await db.delete(s)
    await db.flush()


# --- unified calendar feed -------------------------------------------------------------


async def feed(
    db: AsyncSession, user: users.User, start: datetime, end: datetime
) -> list[FeedItem]:
    """Every calendar view reads this: expanded events, work blocks with their task, and
    task due dates as virtual items (invariant 3)."""
    now = utcnow()
    occs = await calendar.occurrences(db, user.id, start, end)
    block_ids = {o.row.id for o in occs if o.row.kind == EventKind.work_block}
    sessions_by_block: dict[uuid.UUID, WorkSession] = {}
    if block_ids:
        rows = await db.scalars(
            sa.select(WorkSession).where(
                WorkSession.user_id == user.id, WorkSession.calendar_event_id.in_(block_ids)
            )
        )
        sessions_by_block = {s.calendar_event_id: s for s in rows.all() if s.calendar_event_id}
    due = await tasks.due_between(db, user.id, start, end)
    task_ids = {s.task_id for s in sessions_by_block.values() if s.task_id}
    task_rows = await tasks.get_tasks(db, user.id, task_ids, include_deleted=True)
    goal_refs = await goals.refs(
        db,
        user.id,
        {t.goal_id for t in [*task_rows.values(), *due] if t.goal_id},
    )

    items: list[FeedItem] = []
    for occ in occs:
        ev = occ.row
        base: dict[str, Any] = {
            "id": occ.occurrence_id,
            "all_day": ev.all_day,
            "start_at": occ.start_at,
            "end_at": occ.end_at,
            "start_date": occ.start_date,
            "end_date": occ.end_date,
            "event_id": ev.id,
            "kind": ev.kind,
            "series_id": occ.series_id,
            "occurrence_start": occ.original_start,
            "is_recurring": occ.series_id is not None,
            "is_exception": ev.recurrence_parent_id is not None,
            "flexibility": ev.flexibility,
            "busy": ev.busy,
            "color": ev.color,
            "area_id": ev.area_id,
            "location": ev.location,
            # Mirrored to an external calendar (P6.2), and whether a local edit awaits push.
            "synced_with": ev.external_provider,
            "sync_pending": bool(ev.external_provider) and ev.sync_state == "pending",
        }
        if ev.kind == EventKind.event:
            items.append(FeedItem(type="event", title=ev.title or "", **base))
            continue
        s = sessions_by_block.get(ev.id)
        task = task_rows.get(s.task_id) if s and s.task_id else None
        if s is None:
            continue  # a block without a session is not shown (should not exist)
        items.append(
            FeedItem(
                type="work_block",
                title=task.title if task else "Focus session",
                session_id=s.id,
                session_status=s.status,
                needs_review=needs_review(s, ev, now),
                task_id=task.id if task else None,
                task_status=task.status if task else None,
                goal=goal_refs.get(task.goal_id) if task and task.goal_id else None,
                **base,
            )
        )

    zone = ZoneInfo(user.timezone)
    today_start = local_midnight(local_today(user.timezone, now), user.timezone)
    for t in due:
        assert t.due_at is not None
        local_day = t.due_at.astimezone(zone).date()
        items.append(
            FeedItem(
                id=f"due:{t.id}",
                type="due",
                virtual=True,
                title=t.title,
                all_day=t.due_all_day,
                start_at=None if t.due_all_day else t.due_at,
                end_at=None if t.due_all_day else t.due_at,
                start_date=local_day if t.due_all_day else None,
                end_date=local_day + timedelta(days=1) if t.due_all_day else None,
                task_id=t.id,
                task_status=t.status,
                goal=goal_refs.get(t.goal_id) if t.goal_id else None,
                overdue=tasks.is_overdue(t, now, today_start),
            )
        )
    return items


# --- read helpers for the dashboard ----------------------------------------------------


async def focused_minutes(
    db: AsyncSession, user_id: uuid.UUID, start: datetime, end: datetime
) -> int:
    value = await db.scalar(
        sa.select(sa.func.coalesce(sa.func.sum(WorkSession.actual_minutes), 0)).where(
            WorkSession.user_id == user_id,
            WorkSession.status.in_(DONE),
            WorkSession.actual_start_at >= start,
            WorkSession.actual_start_at < end,
        )
    )
    return int(value or 0)


# --- hooks for the tasks and goals modules ---------------------------------------------


def _planned_minutes_col() -> sa.ColumnElement[Any]:
    block = calendar.CalendarEvent
    return sa.func.coalesce(
        sa.func.sum(sa.func.extract("epoch", block.end_at - block.start_at)) / 60, 0
    )


async def _minutes_grouped(
    db: AsyncSession, user_id: uuid.UUID, key: Any, *where: sa.ColumnElement[bool]
) -> dict[uuid.UUID, Minutes]:
    block = calendar.CalendarEvent
    task = tasks.Task
    planned_rows = await db.execute(
        sa.select(key, _planned_minutes_col())
        .select_from(WorkSession)
        .join(task, task.id == WorkSession.task_id)
        .join(block, block.id == WorkSession.calendar_event_id)
        .where(WorkSession.user_id == user_id, block.deleted_at.is_(None), *where)
        .group_by(key)
    )
    actual_rows = await db.execute(
        sa.select(key, sa.func.coalesce(sa.func.sum(WorkSession.actual_minutes), 0))
        .select_from(WorkSession)
        .join(task, task.id == WorkSession.task_id)
        .where(WorkSession.user_id == user_id, *where)
        .group_by(key)
    )
    out: dict[uuid.UUID, list[int]] = {}
    for k, planned in planned_rows:
        out.setdefault(k, [0, 0])[0] = round(float(planned))
    for k, actual in actual_rows:
        out.setdefault(k, [0, 0])[1] = int(actual)
    return {k: (v[0], v[1]) for k, v in out.items() if k is not None}


async def _minutes_by_task(
    db: AsyncSession, user_id: uuid.UUID, task_ids: list[uuid.UUID]
) -> dict[uuid.UUID, Minutes]:
    if not task_ids:
        return {}
    return await _minutes_grouped(db, user_id, WorkSession.task_id, tasks.Task.id.in_(task_ids))


async def _minutes_by_goal(
    db: AsyncSession, user_id: uuid.UUID, goal_ids: list[uuid.UUID]
) -> dict[uuid.UUID, Minutes]:
    if not goal_ids:
        return {}
    task = tasks.Task
    return await _minutes_grouped(
        db, user_id, task.goal_id, task.goal_id.in_(goal_ids), task.deleted_at.is_(None)
    )


async def _minutes_by_milestone(
    db: AsyncSession, user_id: uuid.UUID, goal_id: uuid.UUID
) -> dict[uuid.UUID, Minutes]:
    task = tasks.Task
    return await _minutes_grouped(
        db,
        user_id,
        task.milestone_id,
        task.goal_id == goal_id,
        task.milestone_id.is_not(None),
        task.deleted_at.is_(None),
    )


async def _sessions_for_task(
    db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID
) -> list[TaskSessionOut]:
    user = await users.get_user(db, user_id)
    assert user is not None
    items = await list_sessions(db, user, task_id=task_id)
    return [TaskSessionOut.model_validate(i.model_dump()) for i in items]


async def _future_planned(
    db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID, now: datetime
) -> list[WorkSession]:
    block = calendar.CalendarEvent
    rows = await db.scalars(
        sa.select(WorkSession)
        .join(block, block.id == WorkSession.calendar_event_id)
        .where(
            WorkSession.user_id == user_id,
            WorkSession.task_id == task_id,
            WorkSession.status == SessionStatus.planned,
            block.start_at > now,
        )
    )
    return list(rows.all())


async def _future_planned_count(
    db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID, now: datetime
) -> int:
    return len(await _future_planned(db, user_id, task_id, now))


async def _cancel_future_sessions(
    db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID, now: datetime
) -> int:
    """Invariants 8 and 9: future planned sessions (and their blocks) go; history stays."""
    rows = await _future_planned(db, user_id, task_id, now)
    for s in rows:
        await _remove_planned(db, user_id, s, Actor.user)
    return len(rows)


def register_hooks() -> None:
    tasks.session_hooks.minutes_by_task = _minutes_by_task
    tasks.session_hooks.sessions_for_task = _sessions_for_task
    tasks.session_hooks.future_planned_count = _future_planned_count
    tasks.session_hooks.cancel_future_sessions = _cancel_future_sessions
    goals.stats_hooks.minutes_by_goal = _minutes_by_goal
    goals.stats_hooks.minutes_by_milestone = _minutes_by_milestone


async def block_titles(
    db: AsyncSession, user_id: uuid.UUID, block_ids: list[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """The task title of each work block (for calendars that show your plan, P6.2)."""
    if not block_ids:
        return {}
    rows = await db.execute(
        sa.select(WorkSession.calendar_event_id, tasks.Task.title)
        .join(tasks.Task, tasks.Task.id == WorkSession.task_id, isouter=True)
        .where(WorkSession.user_id == user_id, WorkSession.calendar_event_id.in_(block_ids))
    )
    return {block: title or "Focus" for block, title in rows.all() if block is not None}


# --- daily series for cross-domain analytics (P6.5) ------------------------------------


def _local_day(column: Any, tz: str) -> Any:
    return sa.cast(sa.func.timezone(tz, column), sa.Date)


async def daily_focus(
    db: AsyncSession, user: users.User, start: datetime, end: datetime
) -> dict[date, int]:
    """Focused minutes per local day (completed or partial sessions)."""
    day = _local_day(WorkSession.actual_start_at, user.timezone)
    rows = await db.execute(
        sa.select(day, sa.func.sum(WorkSession.actual_minutes))
        .where(
            WorkSession.user_id == user.id,
            WorkSession.status.in_(DONE),
            WorkSession.actual_start_at >= start,
            WorkSession.actual_start_at < end,
        )
        .group_by(day)
    )
    return {d: int(m or 0) for d, m in rows.all()}


async def minutes_by_task_between(
    db: AsyncSession, user_id: uuid.UUID, start: datetime, end: datetime
) -> dict[uuid.UUID, int]:
    rows = await db.execute(
        sa.select(WorkSession.task_id, sa.func.sum(WorkSession.actual_minutes))
        .where(
            WorkSession.user_id == user_id,
            WorkSession.status.in_(DONE),
            WorkSession.task_id.is_not(None),
            WorkSession.actual_start_at >= start,
            WorkSession.actual_start_at < end,
        )
        .group_by(WorkSession.task_id)
    )
    return {t: int(m or 0) for t, m in rows.all() if t is not None}


async def planned_outcomes(
    db: AsyncSession, user_id: uuid.UUID, start: datetime, end: datetime
) -> list[tuple[datetime, bool]]:
    """Each scheduled session that has started by now, by its planned start, and whether it
    was kept (completed or partial) rather than missed, skipped or never logged."""
    block = calendar.CalendarEvent
    now = utcnow()
    rows = await db.execute(
        sa.select(block.start_at, WorkSession.status)
        .join(block, block.id == WorkSession.calendar_event_id)
        .where(
            WorkSession.user_id == user_id,
            block.start_at >= start,
            block.start_at < min(end, now),
            WorkSession.status != SessionStatus.in_progress,
        )
    )
    return [(s, status in DONE) for s, status in rows.all() if s is not None]
