"""Tasks: the only record of to-do work in the app.

Owns status/completion, goal + milestone linkage (invariant 4), subtasks, dependencies,
tags, list/kanban order (fractional `sort_key`) and recurrence-on-complete.

Session-derived numbers (planned/actual minutes, session lists) and session cleanup come
from `session_hooks`, which the sessions module registers at startup."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import day_bounds, local_midnight, local_today, utcnow
from app.modules.activity import service as activity
from app.modules.goals import service as goals
from app.modules.goals.schemas import TaskCounts
from app.modules.tasks.models import Task, TaskDependency, TaskTag
from app.modules.tasks.schemas import (
    TaskCreate,
    TaskDetail,
    TaskMove,
    TaskOrder,
    TaskOut,
    TaskPatch,
    TaskRef,
    TaskSessionOut,
    TopicLink,
)
from app.modules.users import service as users
from app.modules.users.schemas import TagOut
from app.shared import quickfind as qf
from app.shared import recurrence
from app.shared.enums import ActivityAction, Actor, TaskKind, TaskStatus
from app.shared.graph import reaches
from app.shared.ordering import key_between
from app.shared.quickfind import Found
from app.shared.schemas import decode_cursor, offset_page

__all__ = [
    "Task",
    "TaskSessionOut",
    "TopicLink",
    "add_completed_listener",
    "ref_hooks",
    "register_hooks",
    "session_hooks",
]

Minutes = tuple[int, int]  # (planned, actual)
CLOSED = (TaskStatus.completed, TaskStatus.archived)


@dataclass
class SessionHooks:
    minutes_by_task: (
        Callable[[AsyncSession, uuid.UUID, list[uuid.UUID]], Awaitable[dict[uuid.UUID, Minutes]]]
        | None
    ) = None
    sessions_for_task: (
        Callable[[AsyncSession, uuid.UUID, uuid.UUID], Awaitable[list[TaskSessionOut]]] | None
    ) = None
    future_planned_count: (
        Callable[[AsyncSession, uuid.UUID, uuid.UUID, datetime], Awaitable[int]] | None
    ) = None
    cancel_future_sessions: (
        Callable[[AsyncSession, uuid.UUID, uuid.UUID, datetime], Awaitable[int]] | None
    ) = None


session_hooks = SessionHooks()


@dataclass
class RefHooks:
    # Learning OS topics by id (only the user's own), registered by the learning module.
    topic_links: (
        Callable[[AsyncSession, uuid.UUID, set[uuid.UUID]], Awaitable[dict[uuid.UUID, TopicLink]]]
        | None
    ) = None

    # task id -> open topic revision id, for "Revise" tasks (registered by learning).
    open_revisions: (
        Callable[[AsyncSession, uuid.UUID, list[uuid.UUID]], Awaitable[dict[uuid.UUID, uuid.UUID]]]
        | None
    ) = None


ref_hooks = RefHooks()

# Called after a task becomes completed, on every path (PATCH, kanban move).
CompletedListener = Callable[[AsyncSession, users.User, Task, Actor], Awaitable[None]]
completed_listeners: list[CompletedListener] = []


def add_completed_listener(fn: CompletedListener) -> None:
    if fn not in completed_listeners:
        completed_listeners.append(fn)


async def topic_links(
    db: AsyncSession, user_id: uuid.UUID, ids: set[uuid.UUID]
) -> dict[uuid.UUID, TopicLink]:
    if not ids or ref_hooks.topic_links is None:
        return {}
    return await ref_hooks.topic_links(db, user_id, ids)


async def check_topic(db: AsyncSession, user_id: uuid.UUID, topic_id: uuid.UUID | None) -> None:
    """A topic reference must be one of the user's topics."""
    if topic_id is not None and topic_id not in await topic_links(db, user_id, {topic_id}):
        raise NotFound("Topic not found.", code="topic_not_found")


TASK_FIELDS = [
    "title",
    "status",
    "priority",
    "goal_id",
    "milestone_id",
    "parent_task_id",
    "topic_id",
    "project_id",
    "kind",
    "due_at",
    "estimated_minutes",
]


# --- lookups ---------------------------------------------------------------------------


async def get_task(db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID) -> Task:
    task = await db.get(Task, task_id)
    if task is None or task.user_id != user_id or task.deleted_at is not None:
        raise NotFound("Task not found.", code="task_not_found")
    return task


async def get_tasks(
    db: AsyncSession, user_id: uuid.UUID, ids: set[uuid.UUID], *, include_deleted: bool = False
) -> dict[uuid.UUID, Task]:
    if not ids:
        return {}
    stmt = sa.select(Task).where(Task.user_id == user_id, Task.id.in_(ids))
    if not include_deleted:
        stmt = stmt.where(Task.deleted_at.is_(None))
    rows = await db.scalars(stmt)
    return {t.id: t for t in rows.all()}


def is_overdue(task: Task, now: datetime, today_start: datetime) -> bool:
    if task.due_at is None or task.status in CLOSED:
        return False
    return task.due_at < (today_start if task.due_all_day else now)


def _overdue_clause(now: datetime, today_start: datetime) -> sa.ColumnElement[bool]:
    return sa.and_(
        Task.due_at.is_not(None),
        Task.status.not_in(CLOSED),
        sa.case((Task.due_all_day, Task.due_at < today_start), else_=Task.due_at < now),
    )


# --- read model ------------------------------------------------------------------------


async def decorate(db: AsyncSession, user: users.User, tasks: list[Task]) -> list[TaskOut]:
    """Attach tags, goal/milestone refs, subtask counts, minutes and overdue to tasks."""
    if not tasks:
        return []
    ids = [t.id for t in tasks]
    now = utcnow()
    today_start = local_midnight(local_today(user.timezone, now), user.timezone)

    tag_rows = await db.execute(
        sa.select(TaskTag.task_id, users.Tag)
        .join(users.Tag, users.Tag.id == TaskTag.tag_id)
        .where(TaskTag.task_id.in_(ids))
        .order_by(users.Tag.name)
    )
    tags: dict[uuid.UUID, list[TagOut]] = {}
    for task_id, tag in tag_rows:
        tags.setdefault(task_id, []).append(TagOut.model_validate(tag))

    sub_rows = await db.execute(
        sa.select(
            Task.parent_task_id,
            sa.func.count(),
            sa.func.count().filter(Task.status == TaskStatus.completed),
        )
        .where(Task.parent_task_id.in_(ids), Task.deleted_at.is_(None))
        .group_by(Task.parent_task_id)
    )
    subs = {r[0]: (int(r[1]), int(r[2])) for r in sub_rows}

    goal_refs = await goals.refs(db, user.id, {t.goal_id for t in tasks if t.goal_id})
    ms_titles = await goals.milestone_titles(
        db, user.id, {t.milestone_id for t in tasks if t.milestone_id}
    )
    topics = await topic_links(db, user.id, {t.topic_id for t in tasks if t.topic_id})
    projects = await goals.project_refs(db, user.id, {t.project_id for t in tasks if t.project_id})
    revisions: dict[uuid.UUID, uuid.UUID] = {}
    topical = [t.id for t in tasks if t.topic_id]
    if topical and ref_hooks.open_revisions:
        revisions = await ref_hooks.open_revisions(db, user.id, topical)
    minutes: dict[uuid.UUID, Minutes] = {}
    if session_hooks.minutes_by_task:
        minutes = await session_hooks.minutes_by_task(db, user.id, ids)

    out = []
    for t in tasks:
        item = TaskOut.model_validate(t)
        item.tags = tags.get(t.id, [])
        item.goal = goal_refs.get(t.goal_id) if t.goal_id else None
        item.milestone_title = ms_titles.get(t.milestone_id) if t.milestone_id else None
        item.topic = topics.get(t.topic_id) if t.topic_id else None
        item.project = projects.get(t.project_id) if t.project_id else None
        item.revision_id = revisions.get(t.id)
        item.subtask_count, item.subtasks_completed = subs.get(t.id, (0, 0))
        item.planned_minutes, item.actual_minutes = minutes.get(t.id, (0, 0))
        item.overdue = is_overdue(t, now, today_start)
        out.append(item)
    return out


async def list_tasks(
    db: AsyncSession,
    user: users.User,
    *,
    status: list[TaskStatus] | None = None,
    priority: list[str] | None = None,
    goal_id: uuid.UUID | None = None,
    milestone_id: uuid.UUID | None = None,
    area_id: uuid.UUID | None = None,
    topic_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    kind: TaskKind | None = None,
    tag_id: uuid.UUID | None = None,
    parent_id: uuid.UUID | None = None,
    top_level: bool = False,
    due_from: date | None = None,
    due_to: date | None = None,
    overdue: bool | None = None,
    q: str | None = None,
    include_completed: bool = False,
    order: TaskOrder = "sort",
    cursor: str | None = None,
    limit: int = 100,
) -> tuple[list[TaskOut], str | None]:
    now = utcnow()
    today_start = local_midnight(local_today(user.timezone, now), user.timezone)
    stmt = sa.select(Task).where(Task.user_id == user.id, Task.deleted_at.is_(None))
    if status:
        stmt = stmt.where(Task.status.in_(status))
    elif not include_completed:
        stmt = stmt.where(Task.status.not_in(CLOSED))
    if priority:
        stmt = stmt.where(Task.priority.in_(priority))
    if goal_id:
        stmt = stmt.where(Task.goal_id == goal_id)
    if milestone_id:
        stmt = stmt.where(Task.milestone_id == milestone_id)
    if area_id:
        stmt = stmt.where(Task.area_id == area_id)
    if topic_id:
        stmt = stmt.where(Task.topic_id == topic_id)
    if project_id:
        stmt = stmt.where(Task.project_id == project_id)
    if kind:
        stmt = stmt.where(Task.kind == kind)
    if tag_id:
        stmt = stmt.where(Task.id.in_(sa.select(TaskTag.task_id).where(TaskTag.tag_id == tag_id)))
    if parent_id:
        stmt = stmt.where(Task.parent_task_id == parent_id)
    elif top_level:
        stmt = stmt.where(Task.parent_task_id.is_(None))
    if due_from:
        stmt = stmt.where(Task.due_at >= local_midnight(due_from, user.timezone))
    if due_to:
        stmt = stmt.where(Task.due_at < day_bounds(due_to, user.timezone)[1])
    if overdue is True:
        stmt = stmt.where(_overdue_clause(now, today_start))
    elif overdue is False:
        stmt = stmt.where(sa.not_(_overdue_clause(now, today_start)))
    if q:
        pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(sa.or_(Task.title.ilike(pattern), Task.description.ilike(pattern)))

    orderings: dict[str, list[Any]] = {
        "sort": [Task.sort_key],
        "due": [Task.due_at.asc().nulls_last(), Task.priority],
        "priority": [Task.priority, Task.due_at.asc().nulls_last()],
        "created": [Task.created_at.desc()],
    }
    ordering = orderings[order]
    offset = int(decode_cursor(cursor).get("o", 0))
    rows = list(
        (await db.scalars(stmt.order_by(*ordering, Task.id).offset(offset).limit(limit + 1))).all()
    )
    page, next_cursor = offset_page(rows, offset, limit)
    return await decorate(db, user, page), next_cursor


async def task_detail(db: AsyncSession, user: users.User, task_id: uuid.UUID) -> TaskDetail:
    task = await get_task(db, user.id, task_id)
    detail = TaskDetail.model_validate((await decorate(db, user, [task]))[0].model_dump())

    subtasks = list(
        (
            await db.scalars(
                sa.select(Task)
                .where(Task.parent_task_id == task.id, Task.deleted_at.is_(None))
                .order_by(Task.sort_key, Task.id)
            )
        ).all()
    )
    detail.subtasks = await decorate(db, user, subtasks)

    dep_rows = (
        await db.execute(
            sa.select(TaskDependency.task_id, TaskDependency.depends_on_task_id).where(
                sa.or_(
                    TaskDependency.task_id == task.id,
                    TaskDependency.depends_on_task_id == task.id,
                )
            )
        )
    ).all()
    related = await get_tasks(
        db, user.id, {r.depends_on_task_id for r in dep_rows} | {r.task_id for r in dep_rows}
    )
    for row in dep_rows:
        if row.task_id == task.id and row.depends_on_task_id in related:
            detail.dependencies.append(TaskRef.model_validate(related[row.depends_on_task_id]))
        elif row.depends_on_task_id == task.id and row.task_id in related:
            detail.dependents.append(TaskRef.model_validate(related[row.task_id]))

    if task.parent_task_id:
        parent = (await get_tasks(db, user.id, {task.parent_task_id})).get(task.parent_task_id)
        detail.parent = TaskRef.model_validate(parent) if parent else None
    if session_hooks.sessions_for_task:
        detail.sessions = await session_hooks.sessions_for_task(db, user.id, task.id)
    if session_hooks.future_planned_count:
        detail.future_planned_sessions = await session_hooks.future_planned_count(
            db, user.id, task.id, utcnow()
        )
    detail.next_instance_id = await db.scalar(
        sa.select(Task.id).where(Task.recurrence_parent_id == task.id, Task.deleted_at.is_(None))
    )
    return detail


async def history(db: AsyncSession, user: users.User, start: date, end: date) -> list[TaskOut]:
    """Tasks completed on local days [start, end] (inclusive)."""
    lo = local_midnight(start, user.timezone)
    hi = day_bounds(end, user.timezone)[1]
    rows = await db.scalars(
        sa.select(Task)
        .where(
            Task.user_id == user.id,
            Task.deleted_at.is_(None),
            Task.status == TaskStatus.completed,
            Task.completed_at >= lo,
            Task.completed_at < hi,
        )
        .order_by(Task.completed_at.desc())
    )
    return await decorate(db, user, list(rows.all()))


# --- validation helpers ----------------------------------------------------------------


async def _resolve_links(
    db: AsyncSession,
    user_id: uuid.UUID,
    goal_id: uuid.UUID | None,
    milestone_id: uuid.UUID | None,
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """Invariant 4: a milestone implies its goal. Returns (goal_id, milestone_id)."""
    if milestone_id is not None:
        ms = await goals.get_milestone(db, user_id, milestone_id)
        if goal_id is not None and goal_id != ms.goal_id:
            raise Unprocessable(
                "The milestone belongs to a different goal.", code="milestone_goal_mismatch"
            )
        goal_id = ms.goal_id
    if goal_id is not None:
        await goals.get_goal(db, user_id, goal_id)
    return goal_id, milestone_id


async def _check_parent(
    db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID | None, parent_id: uuid.UUID | None
) -> None:
    if parent_id is None:
        return
    await get_task(db, user_id, parent_id)
    if task_id is not None and (
        parent_id == task_id
        or await reaches(
            db,
            table="tasks",
            from_col="id",
            to_col="parent_task_id",
            start=parent_id,
            target=task_id,
        )
    ):
        raise Unprocessable(
            "A task cannot be a subtask of itself or of its own subtasks.", code="task_cycle"
        )


def _normalize_due(due_at: datetime | None, all_day: bool, tz_name: str) -> datetime | None:
    """All-day due dates are stored as the local midnight that starts the due day."""
    if due_at is None or not all_day:
        return due_at
    return local_midnight(due_at.astimezone(ZoneInfo(tz_name)).date(), tz_name)


def _check_rule(rule: str | None, due_at: datetime | None, tz_name: str) -> str | None:
    if rule is None:
        return None
    if due_at is None:
        raise Unprocessable(
            "A recurring task needs a due date to anchor its recurrence.",
            code="recurrence_requires_due",
        )
    try:
        return recurrence.validate(rule, due_at.astimezone(ZoneInfo(tz_name)))
    except recurrence.RuleError as exc:
        raise Unprocessable(str(exc), code="invalid_recurrence") from exc


async def _last_key(db: AsyncSession, user_id: uuid.UUID, status: TaskStatus) -> str | None:
    return await db.scalar(
        sa.select(sa.func.max(Task.sort_key)).where(
            Task.user_id == user_id, Task.status == status, Task.deleted_at.is_(None)
        )
    )


async def _set_tags(
    db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID, tag_ids: list[uuid.UUID]
) -> None:
    tags = await users.get_tags(db, user_id, tag_ids)
    await db.execute(sa.delete(TaskTag).where(TaskTag.task_id == task_id))
    for tag in tags:
        db.add(TaskTag(task_id=task_id, tag_id=tag.id))
    await db.flush()


def _apply_status(task: Task, status: TaskStatus, now: datetime) -> None:
    task.status = status
    if status == TaskStatus.completed:
        task.completed_at = task.completed_at or now
    else:
        task.completed_at = None
    if status != TaskStatus.blocked:
        task.blocked_reason = None


# --- writes ----------------------------------------------------------------------------


async def create_task(
    db: AsyncSession, user: users.User, data: TaskCreate, actor: Actor = Actor.user
) -> Task:
    goal_id, milestone_id = await _resolve_links(db, user.id, data.goal_id, data.milestone_id)
    await _check_parent(db, user.id, None, data.parent_task_id)
    await users.ensure_area(db, user.id, data.area_id)
    await check_topic(db, user.id, data.topic_id)
    await goals.check_project(db, user.id, data.project_id)
    due_at = _normalize_due(data.due_at, data.due_all_day, user.timezone)
    rule = _check_rule(data.recurrence_rule, due_at, user.timezone)

    values = data.model_dump(
        exclude={"tag_ids", "status", "goal_id", "milestone_id", "due_at", "recurrence_rule"}
    )
    task = Task(
        user_id=user.id,
        goal_id=goal_id,
        milestone_id=milestone_id,
        due_at=due_at,
        recurrence_rule=rule,
        sort_key=key_between(await _last_key(db, user.id, data.status), None),
        **values,
    )
    _apply_status(task, data.status, utcnow())
    if data.status == TaskStatus.blocked:
        task.blocked_reason = data.blocked_reason
    db.add(task)
    await db.flush()
    if data.tag_ids:
        await _set_tags(db, user.id, task.id, data.tag_ids)
    await activity.record(
        db,
        user_id=user.id,
        entity_type="task",
        entity_id=task.id,
        action=ActivityAction.created,
        actor=actor,
        changes=activity.snapshot(task, TASK_FIELDS),
    )
    return task


async def update_task(
    db: AsyncSession,
    user: users.User,
    task_id: uuid.UUID,
    patch: TaskPatch,
    actor: Actor = Actor.user,
) -> Task:
    task = await get_task(db, user.id, task_id)
    data = patch.model_dump(exclude_unset=True, exclude={"cancel_future_sessions"})
    for required in ("title", "status", "priority", "due_all_day", "kind"):
        if required in data and data[required] is None:
            raise Unprocessable(f"{required} cannot be null.", code="null_not_allowed")

    if "goal_id" in data or "milestone_id" in data:
        goal_id = data.get("goal_id", task.goal_id)
        milestone_id = data.get("milestone_id", task.milestone_id)
        if "goal_id" in data and "milestone_id" not in data and milestone_id is not None:
            # Moving to another goal (or unlinking) drops a milestone of the old goal.
            ms = await goals.get_milestone(db, user.id, milestone_id)
            if ms.goal_id != goal_id:
                milestone_id = None
        data["goal_id"], data["milestone_id"] = await _resolve_links(
            db, user.id, goal_id, milestone_id
        )
    if "parent_task_id" in data:
        await _check_parent(db, user.id, task.id, data["parent_task_id"])
    if "area_id" in data:
        await users.ensure_area(db, user.id, data["area_id"])
    if "topic_id" in data:
        await check_topic(db, user.id, data["topic_id"])
    if "project_id" in data:
        await goals.check_project(db, user.id, data["project_id"])
    if "due_at" in data or "due_all_day" in data:
        data["due_at"] = _normalize_due(
            data.get("due_at", task.due_at),
            data.get("due_all_day", task.due_all_day),
            user.timezone,
        )
    if "recurrence_rule" in data or "due_at" in data:
        rule = data.get("recurrence_rule", task.recurrence_rule)
        data["recurrence_rule"] = _check_rule(rule, data.get("due_at", task.due_at), user.timezone)

    tag_ids = data.pop("tag_ids", None)
    changes = activity.diff(task, data)
    status = data.pop("status", None)
    reason_given = "blocked_reason" in data
    blocked_reason = data.pop("blocked_reason", None)

    for key, value in data.items():
        setattr(task, key, value)
    was_completed = task.status == TaskStatus.completed
    if status is not None and status != task.status:
        await _ensure_sort_slot(db, task, status)
        _apply_status(task, status, utcnow())
    if reason_given and task.status == TaskStatus.blocked:
        task.blocked_reason = blocked_reason
    await db.flush()
    if tag_ids is not None:
        await _set_tags(db, user.id, task.id, tag_ids)
        changes["tags"] = [None, [str(t) for t in tag_ids]]

    if task.status == TaskStatus.completed and not was_completed:
        await _on_completed(db, user, task, patch.cancel_future_sessions, actor)

    if changes:
        await activity.record(
            db,
            user_id=user.id,
            entity_type="task",
            entity_id=task.id,
            action=ActivityAction.status_changed
            if set(changes) == {"status"}
            else ActivityAction.updated,
            actor=actor,
            changes=changes,
        )
    return task


async def _ensure_sort_slot(db: AsyncSession, task: Task, status: TaskStatus) -> None:
    """Changing status via PATCH appends the task at the end of the new column."""
    task.sort_key = key_between(await _last_key(db, task.user_id, status), None)


async def _on_completed(
    db: AsyncSession, user: users.User, task: Task, cancel_future: bool, actor: Actor
) -> None:
    now = utcnow()
    if cancel_future and session_hooks.cancel_future_sessions:
        await session_hooks.cancel_future_sessions(db, user.id, task.id, now)
    if task.recurrence_rule and task.due_at:
        await _spawn_next_instance(db, user, task, now, actor)
    for listener in completed_listeners:
        await listener(db, user, task, actor)


async def _spawn_next_instance(
    db: AsyncSession, user: users.User, task: Task, now: datetime, actor: Actor
) -> Task | None:
    """Recurrence-on-complete: create the next instance once (idempotent per instance)."""
    existing = await db.scalar(
        sa.select(Task.id).where(Task.recurrence_parent_id == task.id, Task.deleted_at.is_(None))
    )
    if existing is not None or task.recurrence_rule is None or task.due_at is None:
        return None
    zone = ZoneInfo(user.timezone)
    rule = recurrence.parse(task.recurrence_rule, task.due_at.astimezone(zone))
    nxt = rule.after(task.due_at.astimezone(zone), inc=False)
    if nxt is not None and nxt <= now:
        nxt = rule.after(now.astimezone(zone), inc=False)
    if nxt is None:
        return None  # the series has ended
    tag_ids = list(
        (await db.scalars(sa.select(TaskTag.tag_id).where(TaskTag.task_id == task.id))).all()
    )
    data = TaskCreate(
        title=task.title,
        description=task.description,
        priority=task.priority,
        goal_id=task.goal_id,
        milestone_id=task.milestone_id,
        parent_task_id=task.parent_task_id,
        area_id=task.area_id,
        project_id=task.project_id,
        kind=task.kind,
        due_at=nxt.astimezone(UTC),
        due_all_day=task.due_all_day,
        estimated_minutes=task.estimated_minutes,
        difficulty=task.difficulty,
        energy=task.energy,
        recurrence_rule=task.recurrence_rule,
        tag_ids=tag_ids,
        source=task.source,
    )
    new = await create_task(db, user, data, actor=Actor.system if actor == Actor.user else actor)
    new.recurrence_parent_id = task.id
    await db.flush()
    return new


async def move_task(db: AsyncSession, user: users.User, task_id: uuid.UUID, body: TaskMove) -> Task:
    """Kanban/list reordering: place the task between neighbours inside `body.status`."""
    task = await get_task(db, user.id, task_id)
    if task.id in (body.after_id, body.before_id):
        raise Unprocessable("A task cannot be placed relative to itself.", code="invalid_move")
    base = sa.select(Task.sort_key).where(
        Task.user_id == user.id,
        Task.status == body.status,
        Task.deleted_at.is_(None),
        Task.id != task.id,
    )

    async def key_of(neighbour: uuid.UUID) -> str:
        other = await get_task(db, user.id, neighbour)
        if other.status != body.status:
            raise Unprocessable(
                "Neighbour task is in a different status column.", code="invalid_move"
            )
        return other.sort_key

    lower = await key_of(body.after_id) if body.after_id else None
    upper = await key_of(body.before_id) if body.before_id else None
    if lower is not None and upper is None:
        upper = await db.scalar(base.where(Task.sort_key > lower).order_by(Task.sort_key).limit(1))
    elif upper is not None and lower is None:
        lower = await db.scalar(
            base.where(Task.sort_key < upper).order_by(Task.sort_key.desc()).limit(1)
        )
    elif lower is None and upper is None:
        lower = await db.scalar(base.order_by(Task.sort_key.desc()).limit(1))
    if lower is not None and upper is not None and lower >= upper:
        raise Unprocessable("after_id must sort before before_id.", code="invalid_move")

    old_status = task.status
    task.sort_key = key_between(lower, upper)
    if body.status != old_status:
        _apply_status(task, body.status, utcnow())
    await db.flush()
    if body.status != old_status:
        await activity.record(
            db,
            user_id=user.id,
            entity_type="task",
            entity_id=task.id,
            action=ActivityAction.status_changed,
            changes={"status": [old_status.value, body.status.value]},
        )
        if body.status == TaskStatus.completed:
            await _on_completed(db, user, task, body.cancel_future_sessions, Actor.user)
    return task


async def delete_task(
    db: AsyncSession, user: users.User, task_id: uuid.UUID, actor: Actor = Actor.user
) -> None:
    """Soft delete with subtasks. Future planned sessions go too; past ones stay (inv. 9)."""
    task = await get_task(db, user.id, task_id)
    now = utcnow()
    ids_query = sa.text(
        """
        WITH RECURSIVE tree(id) AS (
            SELECT CAST(:root AS uuid)
            UNION
            SELECT t.id FROM tasks t JOIN tree ON t.parent_task_id = tree.id
            WHERE t.deleted_at IS NULL
        )
        SELECT id FROM tree
        """
    )
    ids = [r[0] for r in await db.execute(ids_query, {"root": task.id})]
    await db.execute(sa.update(Task).where(Task.id.in_(ids)).values(deleted_at=now))
    await db.execute(
        sa.delete(TaskDependency).where(
            sa.or_(TaskDependency.task_id.in_(ids), TaskDependency.depends_on_task_id.in_(ids))
        )
    )
    if session_hooks.cancel_future_sessions:
        for tid in ids:
            await session_hooks.cancel_future_sessions(db, user.id, tid, now)
    await db.flush()
    for tid in ids:
        await activity.record(
            db,
            user_id=user.id,
            entity_type="task",
            entity_id=tid,
            action=ActivityAction.deleted,
            actor=actor,
        )


async def add_dependency(
    db: AsyncSession,
    user: users.User,
    task_id: uuid.UUID,
    depends_on: uuid.UUID,
    actor: Actor = Actor.user,
) -> None:
    await get_task(db, user.id, task_id)
    await get_task(db, user.id, depends_on)
    if task_id == depends_on:
        raise Unprocessable("A task cannot depend on itself.", code="task_dependency_cycle")
    if await db.get(TaskDependency, (task_id, depends_on)):
        raise Conflict("Dependency already exists.", code="dependency_exists")
    if await reaches(
        db,
        table="task_dependencies",
        from_col="task_id",
        to_col="depends_on_task_id",
        start=depends_on,
        target=task_id,
    ):
        raise Unprocessable("This dependency would create a cycle.", code="task_dependency_cycle")
    db.add(TaskDependency(task_id=task_id, depends_on_task_id=depends_on))
    await db.flush()
    await activity.record(
        db,
        user_id=user.id,
        entity_type="task",
        entity_id=task_id,
        action=ActivityAction.updated,
        actor=actor,
        changes={"dependency_added": [None, str(depends_on)]},
    )


async def remove_dependency(
    db: AsyncSession, user: users.User, task_id: uuid.UUID, depends_on: uuid.UUID
) -> None:
    await get_task(db, user.id, task_id)
    dep = await db.get(TaskDependency, (task_id, depends_on))
    if dep is None:
        raise NotFound("Dependency not found.", code="dependency_not_found")
    await db.delete(dep)
    await db.flush()
    await activity.record(
        db,
        user_id=user.id,
        entity_type="task",
        entity_id=task_id,
        action=ActivityAction.updated,
        changes={"dependency_removed": [str(depends_on), None]},
    )


# --- queries used by higher modules (sessions, dashboard) -------------------------------


async def due_between(
    db: AsyncSession, user_id: uuid.UUID, start: datetime, end: datetime
) -> list[Task]:
    """Open or completed tasks with a due instant in [start, end) (calendar virtual items)."""
    rows = await db.scalars(
        sa.select(Task)
        .where(
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            Task.status != TaskStatus.archived,
            Task.due_at >= start,
            Task.due_at < end,
        )
        .order_by(Task.due_at)
    )
    return list(rows.all())


async def overdue_tasks(db: AsyncSession, user: users.User, limit: int = 50) -> list[Task]:
    now = utcnow()
    today_start = local_midnight(local_today(user.timezone, now), user.timezone)
    rows = await db.scalars(
        sa.select(Task)
        .where(
            Task.user_id == user.id,
            Task.deleted_at.is_(None),
            _overdue_clause(now, today_start),
        )
        .order_by(Task.due_at, Task.priority)
        .limit(limit)
    )
    return list(rows.all())


async def completed_between(
    db: AsyncSession, user_id: uuid.UUID, start: datetime, end: datetime
) -> list[Task]:
    rows = await db.scalars(
        sa.select(Task).where(
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            Task.status == TaskStatus.completed,
            Task.completed_at >= start,
            Task.completed_at < end,
        )
    )
    return list(rows.all())


# --- hooks registered into the goals module ---------------------------------------------


def _weight(default_minutes: int) -> sa.ColumnElement[Any]:
    return sa.func.coalesce(Task.estimated_minutes, default_minutes)


def _counted() -> list[sa.ColumnElement[bool]]:
    """§3.1: top-level, non-archived, non-deleted tasks count towards progress."""
    return [
        Task.deleted_at.is_(None),
        Task.parent_task_id.is_(None),
        Task.status != TaskStatus.archived,
    ]


async def _weights_by_goal(
    db: AsyncSession, user_id: uuid.UUID, default_minutes: int
) -> dict[uuid.UUID, goals.Weights]:
    w = _weight(default_minutes)
    rows = await db.execute(
        sa.select(
            Task.goal_id,
            sa.func.sum(w),
            sa.func.coalesce(sa.func.sum(w).filter(Task.status == TaskStatus.completed), 0),
        )
        .where(Task.user_id == user_id, Task.goal_id.is_not(None), *_counted())
        .group_by(Task.goal_id)
    )
    return {r[0]: goals.Weights(float(r[1]), float(r[2])) for r in rows}


async def _weights_by_milestone(
    db: AsyncSession, user_id: uuid.UUID, goal_id: uuid.UUID, default_minutes: int
) -> dict[uuid.UUID, tuple[goals.Weights, int]]:
    w = _weight(default_minutes)
    rows = await db.execute(
        sa.select(
            Task.milestone_id,
            sa.func.sum(w),
            sa.func.coalesce(sa.func.sum(w).filter(Task.status == TaskStatus.completed), 0),
            sa.func.count(),
        )
        .where(
            Task.user_id == user_id,
            Task.goal_id == goal_id,
            Task.milestone_id.is_not(None),
            *_counted(),
        )
        .group_by(Task.milestone_id)
    )
    return {r[0]: (goals.Weights(float(r[1]), float(r[2])), int(r[3])) for r in rows}


async def _task_counts(
    db: AsyncSession, user_id: uuid.UUID, goal_id: uuid.UUID, now: datetime
) -> TaskCounts:
    user = await users.get_user(db, user_id)
    tz_name = user.timezone if user else "UTC"
    today_start = local_midnight(local_today(tz_name, now), tz_name)
    row = (
        await db.execute(
            sa.select(
                sa.func.count(),
                sa.func.count().filter(Task.status == TaskStatus.completed),
                sa.func.count().filter(Task.status.not_in(CLOSED)),
                sa.func.count().filter(_overdue_clause(now, today_start)),
            ).where(Task.user_id == user_id, Task.goal_id == goal_id, *_counted())
        )
    ).one()
    return TaskCounts(total=row[0], completed=row[1], open=row[2], overdue=row[3])


async def _on_goal_deleted(db: AsyncSession, user_id: uuid.UUID, goal_id: uuid.UUID) -> None:
    await db.execute(
        sa.update(Task)
        .where(Task.user_id == user_id, Task.goal_id == goal_id)
        .values(goal_id=None, milestone_id=None)
    )


async def _on_milestone_deleted(
    db: AsyncSession, user_id: uuid.UUID, milestone_id: uuid.UUID
) -> None:
    await db.execute(
        sa.update(Task)
        .where(Task.user_id == user_id, Task.milestone_id == milestone_id)
        .values(milestone_id=None)
    )


def register_hooks() -> None:
    goals.stats_hooks.weights_by_goal = _weights_by_goal
    goals.stats_hooks.weights_by_milestone = _weights_by_milestone
    goals.stats_hooks.task_counts = _task_counts
    goals.add_listener(goals.goal_deleted_listeners, _on_goal_deleted)
    goals.add_listener(goals.milestone_deleted_listeners, _on_milestone_deleted)


async def quick_find(db: AsyncSession, user_id: uuid.UUID, q: str, limit: int) -> list[Found]:
    """Tasks for the command palette: open ones first, then by match and recency."""
    s = qf.score(Task.title, q)
    is_open = Task.status.not_in(CLOSED)
    stmt = sa.select(Task, s).where(Task.user_id == user_id, Task.deleted_at.is_(None))
    if q:
        stmt = stmt.where(qf.matches(Task.title, q))
    rows = await db.execute(
        stmt.order_by(is_open.desc(), s.desc(), Task.updated_at.desc()).limit(limit)
    )
    return [
        Found(
            "task",
            t.id,
            t.title,
            t.status.value.replace("_", " "),
            f"/tasks?task={t.id}",
            int(sc),
            t.updated_at,
        )
        for t, sc in rows.all()
    ]


async def daily_completed(
    db: AsyncSession, user: users.User, start: datetime, end: datetime
) -> dict[date, int]:
    """Tasks completed per local day (P6.5)."""
    day = sa.cast(sa.func.timezone(user.timezone, Task.completed_at), sa.Date)
    rows = await db.execute(
        sa.select(day, sa.func.count())
        .where(
            Task.user_id == user.id,
            Task.deleted_at.is_(None),
            Task.completed_at >= start,
            Task.completed_at < end,
        )
        .group_by(day)
    )
    return {d: int(n) for d, n in rows.all()}
