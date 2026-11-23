"""Goals and milestones. Owns: goal tree, goal dependencies, milestone ordering, and the
computed progress/health read model.

Task- and session-derived numbers come from `stats_hooks`, which the tasks and sessions
modules register at startup (they sit above goals in the dependency graph)."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import local_today
from app.modules.activity import service as activity
from app.modules.goals.models import Goal, GoalDependency, Milestone
from app.modules.goals.progress import (
    HealthStatus,
    Weights,
    combine_health,
    compute_health,
    compute_progress,
    forecast_completion,
    worse_health,
)
from app.modules.goals.schemas import (
    GoalCreate,
    GoalDetail,
    GoalOut,
    GoalPatch,
    GoalRef,
    MilestoneCreate,
    MilestoneOut,
    MilestonePatch,
    ProjectRef,
    TaskCounts,
)
from app.modules.users import service as users
from app.shared import quickfind as qf
from app.shared.enums import ActivityAction, Actor, GoalStatus, MilestoneStatus, ProgressMode
from app.shared.graph import reaches
from app.shared.quickfind import Found

__all__ = [
    "Goal",
    "Milestone",
    "Weights",
    "add_listener",
    "goal_deleted_listeners",
    "milestone_deleted_listeners",
    "ref_hooks",
    "stats_hooks",
]

Minutes = tuple[int, int]  # (planned, actual)


@dataclass
class StatsHooks:
    weights_by_goal: (
        Callable[[AsyncSession, uuid.UUID, int], Awaitable[dict[uuid.UUID, Weights]]] | None
    ) = None
    weights_by_milestone: (
        Callable[
            [AsyncSession, uuid.UUID, uuid.UUID, int],
            Awaitable[dict[uuid.UUID, tuple[Weights, int]]],
        ]
        | None
    ) = None
    task_counts: (
        Callable[[AsyncSession, uuid.UUID, uuid.UUID, datetime], Awaitable[TaskCounts]] | None
    ) = None
    minutes_by_goal: (
        Callable[[AsyncSession, uuid.UUID, list[uuid.UUID]], Awaitable[dict[uuid.UUID, Minutes]]]
        | None
    ) = None
    minutes_by_milestone: (
        Callable[[AsyncSession, uuid.UUID, uuid.UUID], Awaitable[dict[uuid.UUID, Minutes]]] | None
    ) = None
    # (db, user_id, timezone, today) -> 30-day adherence of each goal's linked habits.
    habit_adherence_by_goal: (
        Callable[[AsyncSession, uuid.UUID, str, date], Awaitable[dict[uuid.UUID, float]]] | None
    ) = None
    # Same shape: 30-day adherence to the weekly workout target (fitness).
    workout_adherence_by_goal: (
        Callable[[AsyncSession, uuid.UUID, str, date], Awaitable[dict[uuid.UUID, float]]] | None
    ) = None
    # (db, user_id, timezone, today) -> (progress, health) of each goal's linked savings
    # goals (finance): the least progress and the worst health when several link.
    savings_by_goal: (
        Callable[
            [AsyncSession, uuid.UUID, str, date],
            Awaitable[dict[uuid.UUID, tuple[float, HealthStatus | None]]],
        ]
        | None
    ) = None
    extra: dict[str, object] = field(default_factory=dict)


stats_hooks = StatsHooks()

ProjectRefs = Callable[
    [AsyncSession, uuid.UUID, set[uuid.UUID]], Awaitable[dict[uuid.UUID, ProjectRef]]
]


@dataclass
class RefHooks:
    # The user's projects by id, registered by the projects module (it sits above goals).
    project_refs: ProjectRefs | None = None


ref_hooks = RefHooks()


async def project_refs(
    db: AsyncSession, user_id: uuid.UUID, ids: set[uuid.UUID]
) -> dict[uuid.UUID, ProjectRef]:
    if not ids or ref_hooks.project_refs is None:
        return {}
    return await ref_hooks.project_refs(db, user_id, ids)


async def check_project(db: AsyncSession, user_id: uuid.UUID, project_id: uuid.UUID | None) -> None:
    """A project reference must be one of the user's projects (used by goals and tasks)."""
    if project_id is not None and project_id not in await project_refs(db, user_id, {project_id}):
        raise NotFound("Project not found.", code="project_not_found")


# Called after a goal / milestone is soft-deleted, so higher modules (tasks) can unlink
# their rows without goals importing them. Signature: (db, user_id, deleted_id).
DeleteListener = Callable[[AsyncSession, uuid.UUID, uuid.UUID], Awaitable[None]]
goal_deleted_listeners: list[DeleteListener] = []
milestone_deleted_listeners: list[DeleteListener] = []


def add_listener(listeners: list[DeleteListener], fn: DeleteListener) -> None:
    if fn not in listeners:
        listeners.append(fn)


GOAL_FIELDS = [
    "title",
    "horizon",
    "status",
    "priority",
    "parent_goal_id",
    "project_id",
    "start_date",
    "target_date",
    "progress_mode",
]


# --- lookups ---------------------------------------------------------------------------


async def get_goal(db: AsyncSession, user_id: uuid.UUID, goal_id: uuid.UUID) -> Goal:
    goal = await db.get(Goal, goal_id)
    if goal is None or goal.user_id != user_id or goal.deleted_at is not None:
        raise NotFound("Goal not found.", code="goal_not_found")
    return goal


async def get_milestone(db: AsyncSession, user_id: uuid.UUID, milestone_id: uuid.UUID) -> Milestone:
    ms = await db.get(Milestone, milestone_id)
    if ms is None or ms.user_id != user_id or ms.deleted_at is not None:
        raise NotFound("Milestone not found.", code="milestone_not_found")
    return ms


async def refs(
    db: AsyncSession, user_id: uuid.UUID, goal_ids: set[uuid.UUID]
) -> dict[uuid.UUID, GoalRef]:
    if not goal_ids:
        return {}
    rows = await db.scalars(
        sa.select(Goal).where(
            Goal.user_id == user_id, Goal.id.in_(goal_ids), Goal.deleted_at.is_(None)
        )
    )
    return {g.id: GoalRef.model_validate(g) for g in rows.all()}


async def milestone_titles(
    db: AsyncSession, user_id: uuid.UUID, ids: set[uuid.UUID]
) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = await db.execute(
        sa.select(Milestone.id, Milestone.title).where(
            Milestone.user_id == user_id, Milestone.id.in_(ids), Milestone.deleted_at.is_(None)
        )
    )
    return {r.id: r.title for r in rows}


async def _all_goals(db: AsyncSession, user_id: uuid.UUID) -> list[Goal]:
    rows = await db.scalars(
        sa.select(Goal)
        .where(Goal.user_id == user_id, Goal.deleted_at.is_(None))
        .order_by(Goal.created_at)
    )
    return list(rows.all())


async def completed_between(
    db: AsyncSession, user_id: uuid.UUID, start: datetime, end: datetime
) -> tuple[list[str], list[str]]:
    """Titles of the goals and the milestones completed in [start, end), oldest first."""
    done_goals = await db.scalars(
        sa.select(Goal.title)
        .where(
            Goal.user_id == user_id,
            Goal.deleted_at.is_(None),
            Goal.completed_at >= start,
            Goal.completed_at < end,
        )
        .order_by(Goal.completed_at)
    )
    done_milestones = await db.scalars(
        sa.select(Milestone.title)
        .join(Goal, Goal.id == Milestone.goal_id)
        .where(
            Milestone.user_id == user_id,
            Milestone.deleted_at.is_(None),
            Goal.deleted_at.is_(None),
            Milestone.completed_at >= start,
            Milestone.completed_at < end,
        )
        .order_by(Milestone.completed_at)
    )
    return list(done_goals.all()), list(done_milestones.all())


# --- read model ------------------------------------------------------------------------


async def _decorate(
    db: AsyncSession, user: users.User, goals: list[Goal], today: date
) -> dict[uuid.UUID, GoalOut]:
    settings = await users.get_settings(db, user.id)
    weights: dict[uuid.UUID, Weights] = {}
    if stats_hooks.weights_by_goal:
        weights = await stats_hooks.weights_by_goal(db, user.id, settings.default_task_minutes)
    progress = compute_progress(goals, weights)  # type: ignore[arg-type]
    projects = await project_refs(db, user.id, {g.project_id for g in goals if g.project_id})
    habits: dict[uuid.UUID, float] = {}
    if stats_hooks.habit_adherence_by_goal:
        habits = await stats_hooks.habit_adherence_by_goal(db, user.id, user.timezone, today)
    workouts: dict[uuid.UUID, float] = {}
    if stats_hooks.workout_adherence_by_goal:
        workouts = await stats_hooks.workout_adherence_by_goal(db, user.id, user.timezone, today)
    savings: dict[uuid.UUID, tuple[float, HealthStatus | None]] = {}
    if stats_hooks.savings_by_goal:
        savings = await stats_hooks.savings_by_goal(db, user.id, user.timezone, today)
    out: dict[uuid.UUID, GoalOut] = {}
    for g in goals:
        p = progress[g.id]
        health = compute_health(p, g.start_date, g.target_date, today, g.status)
        item = GoalOut.model_validate(g)
        item.progress = round(p, 4)
        # The worse of the habit and workout adherence counts toward health.
        routine = [a for a in (habits.get(g.id), workouts.get(g.id)) if a is not None]
        status = combine_health(
            health.status if health else None, min(routine) if routine else None, g.status
        )
        item.habit_adherence = round(habits[g.id], 4) if g.id in habits else None
        item.workout_adherence = round(workouts[g.id], 4) if g.id in workouts else None
        if g.id in savings:
            saved, saved_health = savings[g.id]
            item.savings_progress = round(saved, 4)
            # A linked savings goal behind its own timeline makes the goal's health worse.
            if g.status not in (GoalStatus.completed, GoalStatus.abandoned):
                status = worse_health(status, saved_health)
        item.health = status
        item.project = projects.get(g.project_id) if g.project_id else None
        item.expected_progress = round(health.expected, 4) if health else None
        item.forecast_date = (
            forecast_completion(p, g.start_date, today)
            if g.status not in (GoalStatus.completed, GoalStatus.abandoned)
            else None
        )
        out[g.id] = item
    return out


async def list_goals(
    db: AsyncSession,
    user: users.User,
    *,
    status: list[GoalStatus] | None = None,
    horizon: str | None = None,
    parent_id: uuid.UUID | None = None,
    top_level: bool = False,
    area_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
) -> list[GoalOut]:
    goals = await _all_goals(db, user.id)
    decorated = await _decorate(db, user, goals, local_today(user.timezone))
    result = []
    for g in goals:
        if status and g.status not in status:
            continue
        if horizon and g.horizon != horizon:
            continue
        if parent_id and g.parent_goal_id != parent_id:
            continue
        if top_level and g.parent_goal_id is not None:
            continue
        if area_id and g.area_id != area_id:
            continue
        if project_id and g.project_id != project_id:
            continue
        result.append(decorated[g.id])
    return result


async def goal_detail(db: AsyncSession, user: users.User, goal_id: uuid.UUID) -> GoalDetail:
    goal = await get_goal(db, user.id, goal_id)
    today = local_today(user.timezone)
    goals = await _all_goals(db, user.id)
    decorated = await _decorate(db, user, goals, today)
    detail = GoalDetail.model_validate(decorated[goal.id].model_dump())

    detail.children = [decorated[g.id] for g in goals if g.parent_goal_id == goal.id]
    by_id = {g.id: g for g in goals}
    if goal.parent_goal_id and goal.parent_goal_id in by_id:
        detail.parent = GoalRef.model_validate(by_id[goal.parent_goal_id])

    dep_rows = await db.execute(
        sa.select(GoalDependency.goal_id, GoalDependency.depends_on_goal_id).where(
            sa.or_(GoalDependency.goal_id == goal.id, GoalDependency.depends_on_goal_id == goal.id)
        )
    )
    for row in dep_rows:
        if row.goal_id == goal.id and row.depends_on_goal_id in by_id:
            detail.dependencies.append(GoalRef.model_validate(by_id[row.depends_on_goal_id]))
        elif row.depends_on_goal_id == goal.id and row.goal_id in by_id:
            detail.dependents.append(GoalRef.model_validate(by_id[row.goal_id]))

    detail.milestones = await list_milestones(db, user, goal.id)
    if stats_hooks.task_counts:
        detail.task_counts = await stats_hooks.task_counts(db, user.id, goal.id, datetime.now(UTC))
    if stats_hooks.minutes_by_goal:
        planned, actual = (await stats_hooks.minutes_by_goal(db, user.id, [goal.id])).get(
            goal.id, (0, 0)
        )
        detail.planned_minutes, detail.actual_minutes = planned, actual
    return detail


# --- goal writes -----------------------------------------------------------------------


async def _check_parent(
    db: AsyncSession, user_id: uuid.UUID, goal_id: uuid.UUID | None, parent_id: uuid.UUID | None
) -> None:
    if parent_id is None:
        return
    await get_goal(db, user_id, parent_id)
    if goal_id is None:
        return
    if parent_id == goal_id or await reaches(
        db, table="goals", from_col="id", to_col="parent_goal_id", start=parent_id, target=goal_id
    ):
        raise Unprocessable(
            "A goal cannot be nested under itself or one of its supporting goals.",
            code="goal_cycle",
        )


def _apply_status(goal: Goal, status: GoalStatus) -> None:
    goal.status = status
    if status == GoalStatus.completed:
        goal.completed_at = goal.completed_at or datetime.now(UTC)
    else:
        goal.completed_at = None


async def create_goal(
    db: AsyncSession, user: users.User, data: GoalCreate, actor: Actor = Actor.user
) -> Goal:
    await _check_parent(db, user.id, None, data.parent_goal_id)
    await users.ensure_area(db, user.id, data.area_id)
    await check_project(db, user.id, data.project_id)
    values = data.model_dump(exclude={"status", "start_date"})
    start = data.start_date or local_today(user.timezone)
    if data.target_date and data.target_date < start:
        raise Unprocessable("Target date is before start date.", code="invalid_dates")
    goal = Goal(user_id=user.id, start_date=start, **values)
    _apply_status(goal, data.status)
    db.add(goal)
    await db.flush()
    await activity.record(
        db,
        user_id=user.id,
        entity_type="goal",
        entity_id=goal.id,
        action=ActivityAction.created,
        actor=actor,
        changes=activity.snapshot(goal, GOAL_FIELDS),
    )
    return goal


async def update_goal(
    db: AsyncSession,
    user: users.User,
    goal_id: uuid.UUID,
    patch: GoalPatch,
    actor: Actor = Actor.user,
) -> Goal:
    goal = await get_goal(db, user.id, goal_id)
    data = patch.model_dump(exclude_unset=True)
    for required in ("title", "horizon", "status", "priority", "start_date", "progress_mode"):
        if required in data and data[required] is None:
            raise Unprocessable(f"{required} cannot be null.", code="null_not_allowed")
    if "parent_goal_id" in data:
        await _check_parent(db, user.id, goal.id, data["parent_goal_id"])
    if "area_id" in data:
        await users.ensure_area(db, user.id, data["area_id"])
    if "project_id" in data:
        await check_project(db, user.id, data["project_id"])

    changes = activity.diff(goal, data)
    status = data.pop("status", None)
    for key, value in data.items():
        setattr(goal, key, value)
    if status is not None:
        _apply_status(goal, status)

    if goal.target_date and goal.target_date < goal.start_date:
        raise Unprocessable("Target date is before start date.", code="invalid_dates")
    if goal.progress_mode == ProgressMode.metric and (
        goal.metric_start is None
        or goal.metric_target is None
        or goal.metric_start == goal.metric_target
    ):
        raise Unprocessable(
            "Metric goals need distinct metric_start and metric_target.", code="metric_required"
        )
    await db.flush()
    if changes:
        await activity.record(
            db,
            user_id=user.id,
            entity_type="goal",
            entity_id=goal.id,
            action=ActivityAction.status_changed
            if set(changes) == {"status"}
            else ActivityAction.updated,
            actor=actor,
            changes=changes,
        )
    return goal


async def delete_goal(
    db: AsyncSession, user: users.User, goal_id: uuid.UUID, actor: Actor = Actor.user
) -> None:
    """Soft delete. Milestones go with it; supporting goals are detached (kept)."""
    goal = await get_goal(db, user.id, goal_id)
    now = datetime.now(UTC)
    goal.deleted_at = now
    await db.execute(
        sa.update(Milestone)
        .where(Milestone.goal_id == goal.id, Milestone.deleted_at.is_(None))
        .values(deleted_at=now)
    )
    await db.execute(
        sa.update(Goal)
        .where(Goal.parent_goal_id == goal.id, Goal.deleted_at.is_(None))
        .values(parent_goal_id=None)
    )
    await db.execute(
        sa.delete(GoalDependency).where(
            sa.or_(GoalDependency.goal_id == goal.id, GoalDependency.depends_on_goal_id == goal.id)
        )
    )
    await db.flush()
    for listener in goal_deleted_listeners:
        await listener(db, user.id, goal.id)
    await activity.record(
        db,
        user_id=user.id,
        entity_type="goal",
        entity_id=goal.id,
        action=ActivityAction.deleted,
        actor=actor,
    )


async def add_dependency(
    db: AsyncSession, user: users.User, goal_id: uuid.UUID, depends_on: uuid.UUID
) -> None:
    goal = await get_goal(db, user.id, goal_id)
    await get_goal(db, user.id, depends_on)
    if goal_id == depends_on:
        raise Unprocessable("A goal cannot depend on itself.", code="goal_dependency_cycle")
    if await db.get(GoalDependency, (goal_id, depends_on)):
        raise Conflict("Dependency already exists.", code="dependency_exists")
    if await reaches(
        db,
        table="goal_dependencies",
        from_col="goal_id",
        to_col="depends_on_goal_id",
        start=depends_on,
        target=goal_id,
    ):
        raise Unprocessable("This dependency would create a cycle.", code="goal_dependency_cycle")
    db.add(GoalDependency(goal_id=goal_id, depends_on_goal_id=depends_on))
    await db.flush()
    await activity.record(
        db,
        user_id=user.id,
        entity_type="goal",
        entity_id=goal.id,
        action=ActivityAction.updated,
        changes={"dependency_added": [None, str(depends_on)]},
    )


async def remove_dependency(
    db: AsyncSession, user: users.User, goal_id: uuid.UUID, depends_on: uuid.UUID
) -> None:
    await get_goal(db, user.id, goal_id)
    dep = await db.get(GoalDependency, (goal_id, depends_on))
    if dep is None:
        raise NotFound("Dependency not found.", code="dependency_not_found")
    await db.delete(dep)
    await db.flush()
    await activity.record(
        db,
        user_id=user.id,
        entity_type="goal",
        entity_id=goal_id,
        action=ActivityAction.updated,
        changes={"dependency_removed": [str(depends_on), None]},
    )


# --- milestones ------------------------------------------------------------------------


async def list_milestones(
    db: AsyncSession, user: users.User, goal_id: uuid.UUID
) -> list[MilestoneOut]:
    rows = list(
        (
            await db.scalars(
                sa.select(Milestone)
                .where(
                    Milestone.user_id == user.id,
                    Milestone.goal_id == goal_id,
                    Milestone.deleted_at.is_(None),
                )
                .order_by(Milestone.sort_order, Milestone.created_at)
            )
        ).all()
    )
    settings = await users.get_settings(db, user.id)
    weights: dict[uuid.UUID, tuple[Weights, int]] = {}
    minutes: dict[uuid.UUID, Minutes] = {}
    if stats_hooks.weights_by_milestone:
        weights = await stats_hooks.weights_by_milestone(
            db, user.id, goal_id, settings.default_task_minutes
        )
    if stats_hooks.minutes_by_milestone:
        minutes = await stats_hooks.minutes_by_milestone(db, user.id, goal_id)
    out = []
    for m in rows:
        item = MilestoneOut.model_validate(m)
        w, count = weights.get(m.id, (Weights(), 0))
        if m.status == MilestoneStatus.completed:
            item.progress = 1.0
        else:
            item.progress = round(w.ratio or 0.0, 4)
        item.task_count = count
        item.planned_minutes, item.actual_minutes = minutes.get(m.id, (0, 0))
        out.append(item)
    return out


def _apply_milestone_status(ms: Milestone, status: MilestoneStatus) -> None:
    ms.status = status
    ms.completed_at = (
        (ms.completed_at or datetime.now(UTC)) if status == MilestoneStatus.completed else None
    )


async def create_milestone(
    db: AsyncSession,
    user: users.User,
    goal_id: uuid.UUID,
    data: MilestoneCreate,
    actor: Actor = Actor.user,
) -> Milestone:
    await get_goal(db, user.id, goal_id)
    max_order = await db.scalar(
        sa.select(sa.func.coalesce(sa.func.max(Milestone.sort_order), -1)).where(
            Milestone.goal_id == goal_id, Milestone.deleted_at.is_(None)
        )
    )
    ms = Milestone(
        user_id=user.id,
        goal_id=goal_id,
        sort_order=int(max_order if max_order is not None else -1) + 1,
        **data.model_dump(exclude={"status"}),
    )
    _apply_milestone_status(ms, data.status)
    db.add(ms)
    await db.flush()
    await activity.record(
        db,
        user_id=user.id,
        entity_type="milestone",
        entity_id=ms.id,
        action=ActivityAction.created,
        actor=actor,
        changes=activity.snapshot(ms, ["title", "goal_id", "status", "target_date"]),
    )
    return ms


async def update_milestone(
    db: AsyncSession,
    user: users.User,
    milestone_id: uuid.UUID,
    patch: MilestonePatch,
    actor: Actor = Actor.user,
) -> Milestone:
    ms = await get_milestone(db, user.id, milestone_id)
    data = patch.model_dump(exclude_unset=True)
    if "title" in data and data["title"] is None:
        raise Unprocessable("title cannot be null.", code="null_not_allowed")
    changes = activity.diff(ms, data)
    status = data.pop("status", None)
    for key, value in data.items():
        setattr(ms, key, value)
    if status is not None:
        _apply_milestone_status(ms, status)
    await db.flush()
    if changes:
        await activity.record(
            db,
            user_id=user.id,
            entity_type="milestone",
            entity_id=ms.id,
            action=ActivityAction.status_changed
            if set(changes) == {"status"}
            else ActivityAction.updated,
            actor=actor,
            changes=changes,
        )
    return ms


async def delete_milestone(
    db: AsyncSession, user: users.User, milestone_id: uuid.UUID, actor: Actor = Actor.user
) -> None:
    ms = await get_milestone(db, user.id, milestone_id)
    ms.deleted_at = datetime.now(UTC)
    await db.flush()
    for listener in milestone_deleted_listeners:
        await listener(db, user.id, ms.id)
    await activity.record(
        db,
        user_id=user.id,
        entity_type="milestone",
        entity_id=ms.id,
        action=ActivityAction.deleted,
        actor=actor,
    )


async def reorder_milestones(
    db: AsyncSession, user: users.User, goal_id: uuid.UUID, ids: list[uuid.UUID]
) -> None:
    await get_goal(db, user.id, goal_id)
    rows = list(
        (
            await db.scalars(
                sa.select(Milestone).where(
                    Milestone.goal_id == goal_id, Milestone.deleted_at.is_(None)
                )
            )
        ).all()
    )
    if len(ids) != len(set(ids)) or {m.id for m in rows} != set(ids):
        raise Unprocessable(
            "ids must list every milestone of this goal exactly once.", code="invalid_order"
        )
    position = {mid: i for i, mid in enumerate(ids)}
    for m in rows:
        m.sort_order = position[m.id]
    await db.flush()


async def quick_find(db: AsyncSession, user_id: uuid.UUID, q: str, limit: int) -> list[Found]:
    s = qf.score(Goal.title, q)
    stmt = sa.select(Goal, s).where(Goal.user_id == user_id, Goal.deleted_at.is_(None))
    if q:
        stmt = stmt.where(qf.matches(Goal.title, q))
    rows = await db.execute(stmt.order_by(s.desc(), Goal.updated_at.desc()).limit(limit))
    return [
        Found("goal", g.id, g.title, g.status.value, f"/goals/{g.id}", int(sc), g.updated_at)
        for g, sc in rows.all()
    ]
