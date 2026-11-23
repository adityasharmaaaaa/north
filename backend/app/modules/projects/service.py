"""Projects (P4.1). Owns the project record only: tasks, bugs (`tasks.kind = bug`) and goals
point at a project, and its milestones are its goals' milestones, so nothing is stored
twice (Phase 4 decision 1). Progress and development hours are computed from tasks and
sessions on read.

Tasks and goals sit below this module, so they validate and label `project_id` through
`goals.ref_hooks.project_refs`, registered at startup (ADR 0001)."""

import uuid
from collections import defaultdict
from datetime import date, timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import local_midnight, local_today
from app.modules.activity import service as activity
from app.modules.goals import service as goals
from app.modules.goals.models import Goal, Milestone
from app.modules.goals.schemas import GoalRef, ProjectRef
from app.modules.projects.models import Project
from app.modules.projects.schemas import (
    HISTORY_WEEKS,
    ProjectCreate,
    ProjectDetail,
    ProjectMilestone,
    ProjectMove,
    ProjectOut,
    ProjectPatch,
    WeekMinutes,
)
from app.modules.sessions.models import WorkSession
from app.modules.tasks.models import Task
from app.modules.users import service as users
from app.shared import quickfind as qf
from app.shared.enums import (
    ActivityAction,
    Actor,
    MilestoneStatus,
    ProjectStatus,
    TaskKind,
    TaskStatus,
)
from app.shared.ordering import key_between
from app.shared.quickfind import Found

__all__ = ["get_project", "register_hooks"]

PROJECT_FIELDS = [
    "name",
    "status",
    "repo_url",
    "deploy_url",
    "tech_stack",
    "area_id",
    "color",
]
OPEN_MILESTONE = (MilestoneStatus.pending, MilestoneStatus.in_progress)


# --- lookups ---------------------------------------------------------------------------


async def get_project(db: AsyncSession, user_id: uuid.UUID, project_id: uuid.UUID) -> Project:
    p = await db.get(Project, project_id)
    if p is None or p.user_id != user_id:
        raise NotFound("Project not found.", code="project_not_found")
    return p


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


# --- read model ------------------------------------------------------------------------


async def _task_stats(
    db: AsyncSession, user_id: uuid.UUID, ids: list[uuid.UUID], default_minutes: int
) -> dict[uuid.UUID, tuple[int, int, int, float]]:
    """project -> (tasks, done, open bugs, progress). Archived tasks don't count."""
    weight = sa.func.coalesce(Task.estimated_minutes, default_minutes)
    done = Task.status == TaskStatus.completed
    rows = await db.execute(
        sa.select(
            Task.project_id,
            sa.func.count(),
            sa.func.count().filter(done),
            sa.func.count().filter(Task.kind == TaskKind.bug, sa.not_(done)),
            sa.func.sum(weight),
            sa.func.coalesce(sa.func.sum(weight).filter(done), 0),
        )
        .where(
            Task.user_id == user_id,
            Task.project_id.in_(ids),
            Task.deleted_at.is_(None),
            Task.status != TaskStatus.archived,
        )
        .group_by(Task.project_id)
    )
    return {
        r[0]: (int(r[1]), int(r[2]), int(r[3]), float(r[5]) / float(r[4]) if r[4] else 0.0)
        for r in rows
        if r[0] is not None
    }


def _session_filter(user_id: uuid.UUID, ids: list[uuid.UUID]) -> list[sa.ColumnElement[bool]]:
    return [
        WorkSession.user_id == user_id,
        Task.project_id.in_(ids),
        Task.deleted_at.is_(None),
        WorkSession.actual_start_at.is_not(None),
        WorkSession.actual_minutes.is_not(None),
    ]


async def _minutes(
    db: AsyncSession, user: users.User, ids: list[uuid.UUID], since: date
) -> dict[uuid.UUID, tuple[int, int]]:
    """project -> (minutes since `since` (local), all-time minutes) from done sessions."""
    cutoff = local_midnight(since, user.timezone)
    rows = await db.execute(
        sa.select(
            Task.project_id,
            sa.func.coalesce(
                sa.func.sum(WorkSession.actual_minutes).filter(
                    WorkSession.actual_start_at >= cutoff
                ),
                0,
            ),
            sa.func.sum(WorkSession.actual_minutes),
        )
        .select_from(WorkSession)
        .join(Task, Task.id == WorkSession.task_id)
        .where(*_session_filter(user.id, ids))
        .group_by(Task.project_id)
    )
    return {r[0]: (int(r[1] or 0), int(r[2] or 0)) for r in rows if r[0] is not None}


async def _milestones(
    db: AsyncSession, user_id: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[ProjectMilestone]]:
    """project -> its goals' milestones, by target date (undated last), then goal order."""
    rows = await db.execute(
        sa.select(Goal.project_id, Goal.title, Milestone)
        .join(Milestone, Milestone.goal_id == Goal.id)
        .where(
            Goal.user_id == user_id,
            Goal.project_id.in_(ids),
            Goal.deleted_at.is_(None),
            Milestone.deleted_at.is_(None),
        )
        .order_by(Milestone.target_date.asc().nulls_last(), Goal.created_at, Milestone.sort_order)
    )
    out: dict[uuid.UUID, list[ProjectMilestone]] = defaultdict(list)
    for project_id, goal_title, ms in rows:
        if project_id is None:
            continue
        out[project_id].append(
            ProjectMilestone(
                id=ms.id,
                goal_id=ms.goal_id,
                goal_title=goal_title,
                title=ms.title,
                target_date=ms.target_date,
                status=ms.status,
            )
        )
    return out


async def _goal_counts(
    db: AsyncSession, user_id: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    rows = await db.execute(
        sa.select(Goal.project_id, sa.func.count())
        .where(Goal.user_id == user_id, Goal.project_id.in_(ids), Goal.deleted_at.is_(None))
        .group_by(Goal.project_id)
    )
    return {r[0]: int(r[1]) for r in rows if r[0] is not None}


async def _decorate(
    db: AsyncSession, user: users.User, projects: list[Project]
) -> list[ProjectOut]:
    if not projects:
        return []
    ids = [p.id for p in projects]
    settings = await users.get_settings(db, user.id)
    stats = await _task_stats(db, user.id, ids, settings.default_task_minutes)
    minutes = await _minutes(db, user, ids, week_start(local_today(user.timezone)))
    milestones = await _milestones(db, user.id, ids)
    goal_counts = await _goal_counts(db, user.id, ids)
    out = []
    for p in projects:
        item = ProjectOut.model_validate(p)
        item.task_count, item.tasks_done, item.open_bugs, progress = stats.get(p.id, (0, 0, 0, 0.0))
        item.progress = round(progress, 4)
        item.minutes_this_week, item.total_minutes = minutes.get(p.id, (0, 0))
        item.goal_count = goal_counts.get(p.id, 0)
        item.next_milestone = next(
            (m for m in milestones.get(p.id, []) if m.status in OPEN_MILESTONE), None
        )
        out.append(item)
    return out


async def list_projects(
    db: AsyncSession, user: users.User, *, status: list[ProjectStatus] | None = None
) -> list[ProjectOut]:
    stmt = sa.select(Project).where(Project.user_id == user.id)
    if status:
        stmt = stmt.where(Project.status.in_(status))
    else:
        stmt = stmt.where(Project.status != ProjectStatus.archived)
    rows = await db.scalars(stmt.order_by(Project.position, Project.id))
    return await _decorate(db, user, list(rows.all()))


async def _weekly_minutes(
    db: AsyncSession, user: users.User, project_id: uuid.UUID, today: date
) -> list[WeekMinutes]:
    first = week_start(today) - timedelta(weeks=HISTORY_WEEKS - 1)
    local_day = sa.func.date(sa.func.timezone(user.timezone, WorkSession.actual_start_at))
    rows = await db.execute(
        sa.select(local_day, sa.func.sum(WorkSession.actual_minutes))
        .select_from(WorkSession)
        .join(Task, Task.id == WorkSession.task_id)
        .where(
            *_session_filter(user.id, [project_id]),
            WorkSession.actual_start_at >= local_midnight(first, user.timezone),
        )
        .group_by(local_day)
    )
    by_week: dict[date, int] = defaultdict(int)
    for day, minutes in rows:
        by_week[week_start(day)] += int(minutes or 0)
    return [
        WeekMinutes(week_start=w, minutes=by_week.get(w, 0))
        for w in (first + timedelta(weeks=i) for i in range(HISTORY_WEEKS))
    ]


async def project_detail(
    db: AsyncSession, user: users.User, project_id: uuid.UUID
) -> ProjectDetail:
    p = await get_project(db, user.id, project_id)
    detail = ProjectDetail.model_validate((await _decorate(db, user, [p]))[0].model_dump())
    goal_rows = await db.scalars(
        sa.select(Goal)
        .where(Goal.user_id == user.id, Goal.project_id == p.id, Goal.deleted_at.is_(None))
        .order_by(Goal.created_at)
    )
    detail.goals = [GoalRef.model_validate(g) for g in goal_rows.all()]
    detail.milestones = (await _milestones(db, user.id, [p.id])).get(p.id, [])
    detail.weekly_minutes = await _weekly_minutes(db, user, p.id, local_today(user.timezone))
    return detail


# --- writes ----------------------------------------------------------------------------


async def _record(
    db: AsyncSession,
    user_id: uuid.UUID,
    entity_id: uuid.UUID,
    action: ActivityAction,
    changes: dict[str, list[object]] | None,
    actor: Actor,
) -> None:
    await activity.record(
        db,
        user_id=user_id,
        entity_type="project",
        entity_id=entity_id,
        action=action,
        actor=actor,
        changes=changes,
    )


async def _unique_name(
    db: AsyncSession, user_id: uuid.UUID, name: str, exclude: uuid.UUID | None = None
) -> None:
    stmt = sa.select(Project.id).where(
        Project.user_id == user_id, sa.func.lower(Project.name) == name.lower()
    )
    if exclude is not None:
        stmt = stmt.where(Project.id != exclude)
    if await db.scalar(stmt):
        raise Conflict("You already have a project with that name.", code="project_name_taken")


async def create_project(
    db: AsyncSession, user: users.User, data: ProjectCreate, actor: Actor = Actor.user
) -> Project:
    name = data.name.strip()
    await _unique_name(db, user.id, name)
    await users.ensure_area(db, user.id, data.area_id)
    last = await db.scalar(
        sa.select(Project.position)
        .where(Project.user_id == user.id)
        .order_by(Project.position.desc())
        .limit(1)
    )
    values = data.model_dump()
    values["tech_stack"] = values["tech_stack"] or []
    p = Project(user_id=user.id, **{**values, "name": name}, position=key_between(last, None))
    db.add(p)
    await db.flush()
    await _record(
        db, user.id, p.id, ActivityAction.created, activity.snapshot(p, PROJECT_FIELDS), actor
    )
    return p


async def update_project(
    db: AsyncSession,
    user: users.User,
    project_id: uuid.UUID,
    patch: ProjectPatch,
    actor: Actor = Actor.user,
) -> Project:
    p = await get_project(db, user.id, project_id)
    data = patch.model_dump(exclude_unset=True)
    for required in ("name", "status", "color"):
        if required in data and data[required] is None:
            raise Unprocessable(f"{required} cannot be null.", code="null_not_allowed")
    if "name" in data:
        data["name"] = data["name"].strip()
        await _unique_name(db, user.id, data["name"], exclude=p.id)
    if "area_id" in data:
        await users.ensure_area(db, user.id, data["area_id"])
    if "tech_stack" in data:
        data["tech_stack"] = data["tech_stack"] or []
    changes = activity.diff(p, data)
    for key, value in data.items():
        setattr(p, key, value)
    await db.flush()
    if changes:
        action = (
            ActivityAction.status_changed if set(changes) == {"status"} else ActivityAction.updated
        )
        await _record(db, user.id, p.id, action, changes, actor)
    return p


async def move_project(
    db: AsyncSession, user: users.User, project_id: uuid.UUID, body: ProjectMove
) -> Project:
    p = await get_project(db, user.id, project_id)
    after = await get_project(db, user.id, body.after_id) if body.after_id else None
    before = await get_project(db, user.id, body.before_id) if body.before_id else None
    if after is None and before is None:
        raise Unprocessable("Give after_id or before_id.", code="move_target_required")
    p.position = key_between(after.position if after else None, before.position if before else None)
    await db.flush()
    return p


async def delete_project(
    db: AsyncSession, user: users.User, project_id: uuid.UUID, actor: Actor = Actor.user
) -> None:
    """Deletes the project. Its tasks and goals are kept and unlinked (FK `SET NULL`)."""
    p = await get_project(db, user.id, project_id)
    await _record(db, user.id, p.id, ActivityAction.deleted, {"name": [p.name, None]}, actor)
    await db.delete(p)
    await db.flush()


# --- hooks for the goals and tasks modules ---------------------------------------------


async def _project_refs(
    db: AsyncSession, user_id: uuid.UUID, ids: set[uuid.UUID]
) -> dict[uuid.UUID, ProjectRef]:
    rows = await db.scalars(
        sa.select(Project).where(Project.user_id == user_id, Project.id.in_(ids))
    )
    return {p.id: ProjectRef.model_validate(p) for p in rows.all()}


def register_hooks() -> None:
    goals.ref_hooks.project_refs = _project_refs


async def quick_find(db: AsyncSession, user_id: uuid.UUID, q: str, limit: int) -> list[Found]:
    s = qf.score(Project.name, q)
    stmt = sa.select(Project, s).where(Project.user_id == user_id)
    if q:
        stmt = stmt.where(qf.matches(Project.name, q))
    rows = await db.execute(stmt.order_by(s.desc(), Project.updated_at.desc()).limit(limit))
    return [
        Found("project", p.id, p.name, p.status.value, f"/projects/{p.id}", int(sc), p.updated_at)
        for p, sc in rows.all()
    ]
