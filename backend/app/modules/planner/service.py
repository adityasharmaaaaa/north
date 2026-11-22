"""Planner: turns open tasks + free time into a schedule *proposal*, and applies a proposal
only when the user approves it.

The flow is propose → review (untick items) → approve or reject. Approval re-reads the
calendar and re-validates every block (`engine.validate`); if anything changed underneath,
it refuses with `proposal_stale` instead of double-booking. Only one proposal is pending at a
time: asking for a new plan supersedes the old one."""

import asyncio
import uuid
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import local_midnight, local_today, utcnow
from app.modules.activity import service as activity
from app.modules.calendar import service as calendar
from app.modules.calendar.expand import free_slots, merge, subtract
from app.modules.calendar.schemas import EventPatch
from app.modules.goals import service as goals
from app.modules.planner import engine
from app.modules.planner.models import (
    ItemAction,
    ProposalStatus,
    ScheduleProposal,
    ScheduleProposalItem,
)
from app.modules.planner.schemas import (
    ItemsPatch,
    PendingPlan,
    PlanRequest,
    ProposalItemOut,
    ProposalOut,
    ProposalSummary,
    Warning_,
)
from app.modules.projects import service as projects
from app.modules.sessions import service as sessions
from app.modules.sessions.models import WorkSession
from app.modules.sessions.schemas import ScheduleIn, SessionPatch
from app.modules.tasks import service as tasks
from app.modules.tasks.models import Task, TaskDependency
from app.modules.tasks.schemas import TaskRef
from app.modules.users import service as users
from app.modules.users.models import UserSettings
from app.shared.enums import ActivityAction, Actor, SessionStatus, TaskStatus

PLANNABLE = (TaskStatus.todo, TaskStatus.in_progress, TaskStatus.backlog)
DONE = (SessionStatus.completed, SessionStatus.partial)


# --- gathering the inputs --------------------------------------------------------------


async def _candidate_tasks(db: AsyncSession, user_id: uuid.UUID, req: PlanRequest) -> list[Task]:
    stmt = sa.select(Task).where(
        Task.user_id == user_id, Task.deleted_at.is_(None), Task.status.in_(PLANNABLE)
    )
    if req.task_ids:
        stmt = stmt.where(Task.id.in_(req.task_ids))
    elif req.goal_id:
        await goals.get_goal(db, user_id, req.goal_id)
        stmt = stmt.where(Task.goal_id == req.goal_id)
    elif req.project_id:
        project = await projects.get_project(db, user_id, req.project_id)
        stmt = stmt.where(Task.project_id == project.id)
    else:
        # A general plan covers committed work; backlog only when asked for explicitly.
        stmt = stmt.where(Task.status != TaskStatus.backlog)
    rows = list((await db.scalars(stmt.order_by(Task.sort_key))).all())
    # Parents with open subtasks are planned through their subtasks.
    parents = set(
        (
            await db.scalars(
                sa.select(Task.parent_task_id).where(
                    Task.user_id == user_id,
                    Task.parent_task_id.in_([t.id for t in rows]),
                    Task.deleted_at.is_(None),
                    Task.status.not_in((TaskStatus.completed, TaskStatus.archived)),
                )
            )
        ).all()
    )
    return [t for t in rows if t.id not in parents]


async def _session_rows(
    db: AsyncSession, user_id: uuid.UUID, task_ids: list[uuid.UUID]
) -> list[tuple[WorkSession, datetime | None, datetime | None]]:
    if not task_ids:
        return []
    block = calendar.CalendarEvent
    rows = await db.execute(
        sa.select(WorkSession, block.start_at, block.end_at)
        .outerjoin(
            block, sa.and_(block.id == WorkSession.calendar_event_id, block.deleted_at.is_(None))
        )
        .where(WorkSession.user_id == user_id, WorkSession.task_id.in_(task_ids))
    )
    return [(s, lo, hi) for s, lo, hi in rows.all()]


async def free_time(
    db: AsyncSession,
    user: users.User,
    start: datetime,
    end: datetime,
    buffer: int,
    ignore_events: Collection[uuid.UUID] = (),
    exclude: Sequence[engine.Interval] = (),
) -> list[engine.Interval]:
    """Availability minus busy time, with `buffer` minutes kept clear around every busy item.
    `ignore_events` are treated as free (blocks being moved); `exclude` is never free."""
    windows = await users.get_availability(db, user.id)
    pad = timedelta(minutes=buffer)
    busy = [
        (o.span[0] - pad, o.span[1] + pad)
        for o in await calendar.occurrences(db, user.id, start - pad, end + pad)
        if o.row.busy and o.row.id not in ignore_events
    ]
    slots = [(s.start, s.end) for s in free_slots(windows, busy, user.timezone, start, end, 15)]
    if not exclude:
        return slots
    blocked = merge(exclude)
    return [piece for slot in slots for piece in subtract(slot, blocked) if piece[1] > piece[0]]


async def planned_by_day(
    db: AsyncSession,
    user: users.User,
    start: datetime,
    end: datetime,
    ignore_events: Collection[uuid.UUID] = (),
) -> dict[date, int]:
    """Minutes of planned work blocks already on the calendar, per local day (blocks in
    `ignore_events` are being moved, so they don't count)."""
    block = calendar.CalendarEvent
    rows = await db.execute(
        sa.select(block.start_at, block.end_at)
        .join(WorkSession, WorkSession.calendar_event_id == block.id)
        .where(
            WorkSession.user_id == user.id,
            WorkSession.status == SessionStatus.planned,
            block.deleted_at.is_(None),
            block.start_at < end,
            block.end_at > start,
            block.id.not_in(list(ignore_events)) if ignore_events else sa.true(),
        )
    )
    zone = ZoneInfo(user.timezone)
    out: dict[date, int] = defaultdict(int)
    for lo, hi in rows.all():
        if lo is None or hi is None:
            continue
        out[lo.astimezone(zone).date()] += int((hi - lo).total_seconds() // 60)
    return dict(out)


def task_reason(t: Task, tz_name: str) -> str:
    parts = [f"{t.priority.value.capitalize()} priority"]
    if t.due_at is not None:
        parts.append("due " + t.due_at.astimezone(ZoneInfo(tz_name)).strftime("%a %d %b"))
    return " · ".join(parts)


# --- proposing -------------------------------------------------------------------------


@dataclass
class Workload:
    """Open work still to place: the remaining minutes of each candidate task, minus what is
    done or already planned ahead, with dependencies resolved."""

    by_id: dict[uuid.UUID, Task]
    plan_tasks: list[engine.PlanTask]
    missed: list[tuple[WorkSession, datetime, datetime]]
    warnings: list[Warning_]


async def workload(
    db: AsyncSession,
    user: users.User,
    req: PlanRequest,
    settings: UserSettings,
    now: datetime,
) -> Workload:
    candidates = await _candidate_tasks(db, user.id, req)
    by_id = {t.id: t for t in candidates}
    warnings: list[Warning_] = []

    # Remaining work per task: estimate - time done - time still planned ahead.
    covered: dict[uuid.UUID, int] = defaultdict(int)
    missed: list[tuple[WorkSession, datetime, datetime]] = []
    for s, lo, hi in await _session_rows(db, user.id, list(by_id)):
        assert s.task_id is not None
        if s.status in DONE:
            covered[s.task_id] += s.actual_minutes or 0
        elif s.status == SessionStatus.planned and lo is not None and hi is not None:
            if hi > now:
                covered[s.task_id] += int((hi - max(lo, now)).total_seconds() // 60)
            elif req.include_missed:
                missed.append((s, lo, hi))
            else:
                covered[s.task_id] += int((hi - lo).total_seconds() // 60)

    # Dependencies: prerequisites outside the plan must already be done.
    dep_rows = (
        await db.execute(
            sa.select(TaskDependency.task_id, TaskDependency.depends_on_task_id).where(
                TaskDependency.task_id.in_(list(by_id))
            )
        )
    ).all()
    deps: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for a, b in dep_rows:
        deps[a].append(b)
    outside = {b for _, b in dep_rows if b not in by_id}
    outside_rows = await tasks.get_tasks(db, user.id, outside)
    blocked = {
        tid
        for tid, ds in deps.items()
        if any(d in outside_rows and outside_rows[d].status != TaskStatus.completed for d in ds)
    }

    plan_tasks: list[engine.PlanTask] = []
    for t in candidates:
        estimate = t.estimated_minutes or settings.default_task_minutes
        remaining = estimate - covered[t.id]
        if remaining <= 0:
            continue
        if t.id in blocked or t.status == TaskStatus.blocked:
            warnings.append(
                Warning_(
                    kind="blocked",
                    task_id=t.id,
                    message=f"“{t.title}” waits on a task that isn't done or planned.",
                )
            )
            continue
        plan_tasks.append(
            engine.PlanTask(
                id=t.id,
                minutes=remaining,
                priority=t.priority,
                due_at=t.due_at,
                depends_on=tuple(d for d in deps[t.id] if d in by_id),
            )
        )
    # A task whose prerequisite was dropped can't go ahead either.
    planned_ids = {p.id for p in plan_tasks}
    plan_tasks = [
        p for p in plan_tasks if all(d in planned_ids or covered[d] > 0 for d in p.depends_on)
    ]
    return Workload(by_id, plan_tasks, missed, warnings)


def engine_settings(
    user: users.User,
    settings: UserSettings,
    planned_by_day: dict[date, int],
    max_block: int = 90,
    min_block: int = 30,
    group_caps: tuple[engine.GroupCap, ...] = (),
) -> engine.PlanSettings:
    return engine.PlanSettings(
        timezone=user.timezone,
        daily_limit=settings.daily_work_limit_minutes,
        weekly_limit=settings.weekly_work_limit_minutes,
        break_minutes=settings.min_break_minutes,
        max_block=max_block,
        min_block=min(min_block, max_block),
        week_starts_on=settings.week_starts_on,
        planned_by_day=planned_by_day,
        group_caps=group_caps,
    )


async def solve(
    plan_tasks: list[engine.PlanTask],
    free: list[engine.Interval],
    start: datetime,
    end: datetime,
    params: engine.PlanSettings,
) -> engine.PlanResult:
    if not plan_tasks:
        return engine.PlanResult([], {}, {}, True)
    return await asyncio.to_thread(engine.plan, plan_tasks, free, start, end, params)


async def propose(db: AsyncSession, user: users.User, req: PlanRequest) -> ScheduleProposal:
    settings = await users.get_settings(db, user.id)
    now = utcnow()
    window_end = local_midnight(
        local_today(user.timezone, now) + timedelta(days=req.days), user.timezone
    )
    wl = await workload(db, user, req, settings, now)
    by_id, plan_tasks, missed, warnings = wl.by_id, wl.plan_tasks, wl.missed, wl.warnings

    free = await free_time(db, user, now, window_end, settings.buffer_minutes)
    if not free and plan_tasks:
        raise Unprocessable(
            "There is no free time in your availability for this period. Add availability "
            "windows in Settings.",
            code="no_availability",
        )
    params = engine_settings(
        user,
        settings,
        await planned_by_day(db, user, now, window_end),
        req.max_block_minutes,
        req.min_block_minutes,
    )
    result = await solve(plan_tasks, free, now, window_end, params)

    for tid, minutes in result.unplaced.items():
        warnings.append(
            Warning_(
                kind="unplaced",
                task_id=tid,
                message=f"{minutes} min of “{by_id[tid].title}” didn't fit in the next "
                f"{req.days} days.",
            )
        )
    for tid, minutes in result.late.items():
        due = by_id[tid].due_at
        overdue = due is not None and due <= now
        message = (
            f"“{by_id[tid].title}” is already past its deadline; it's planned as soon as possible."
            if overdue
            else f"“{by_id[tid].title}” finishes about {human(minutes)} after its deadline."
        )
        warnings.append(
            Warning_(kind="overdue" if overdue else "late", task_id=tid, message=message)
        )

    await supersede_pending(db, user.id, now)
    title = f"Plan for the next {req.days} day{'' if req.days == 1 else 's'}"
    if req.goal_id:
        title = f"Plan for “{(await goals.get_goal(db, user.id, req.goal_id)).title}”"
    elif req.project_id:
        title = f"Plan for “{(await projects.get_project(db, user.id, req.project_id)).name}”"
    proposal = ScheduleProposal(
        user_id=user.id,
        title=title,
        request=req.model_dump(mode="json"),
        window_start=now,
        window_end=window_end,
        warnings=[w.model_dump(mode="json") for w in warnings],
    )
    db.add(proposal)
    await db.flush()

    position = 0
    for s, lo, hi in sorted(missed, key=lambda m: m[1]):
        assert s.task_id is not None
        db.add(
            ScheduleProposalItem(
                proposal_id=proposal.id,
                position=position,
                action=ItemAction.mark_missed,
                task_id=s.task_id,
                session_id=s.id,
                start_at=lo,
                end_at=hi,
                reason="Past session that was never reviewed; its time is re-planned below.",
            )
        )
        position += 1
    for blk in result.blocks:
        db.add(
            ScheduleProposalItem(
                proposal_id=proposal.id,
                position=position,
                action=ItemAction.create,
                task_id=blk.task_id,
                start_at=blk.start,
                end_at=blk.end,
                reason=task_reason(by_id[blk.task_id], user.timezone),
            )
        )
        position += 1
    await db.flush()
    await record(db, user.id, proposal, ActivityAction.created, {"status": [None, "pending"]})
    return proposal


async def supersede_pending(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> None:
    """Only one pending proposal at a time: a new one replaces it."""
    await db.execute(
        sa.update(ScheduleProposal)
        .where(
            ScheduleProposal.user_id == user_id,
            ScheduleProposal.status == ProposalStatus.pending,
        )
        .values(status=ProposalStatus.superseded, decided_at=now)
    )


def human(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 24 * 60:
        return f"{round(minutes / 60)} h"
    return f"{round(minutes / 1440)} days"


async def record(
    db: AsyncSession,
    user_id: uuid.UUID,
    p: ScheduleProposal,
    action: ActivityAction,
    changes: dict[str, list[object]] | None,
    actor: Actor = Actor.user,
) -> None:
    await activity.record(
        db,
        user_id=user_id,
        entity_type="schedule_proposal",
        entity_id=p.id,
        action=action,
        actor=actor,
        changes=changes,
    )


# --- reading ---------------------------------------------------------------------------


async def get_proposal(
    db: AsyncSession, user_id: uuid.UUID, proposal_id: uuid.UUID
) -> ScheduleProposal:
    p = await db.get(ScheduleProposal, proposal_id)
    if p is None or p.user_id != user_id:
        raise NotFound("Proposal not found.", code="proposal_not_found")
    return p


async def _items(db: AsyncSession, proposal_id: uuid.UUID) -> list[ScheduleProposalItem]:
    rows = await db.scalars(
        sa.select(ScheduleProposalItem)
        .where(ScheduleProposalItem.proposal_id == proposal_id)
        .order_by(ScheduleProposalItem.position)
    )
    return list(rows.all())


def _minutes(items: list[ScheduleProposalItem]) -> int:
    return sum(
        int((i.end_at - i.start_at).total_seconds() // 60)
        for i in items
        if i.action == ItemAction.create and i.accepted and i.start_at and i.end_at
    )


async def proposal_out(db: AsyncSession, user: users.User, proposal_id: uuid.UUID) -> ProposalOut:
    p = await get_proposal(db, user.id, proposal_id)
    items = await _items(db, p.id)
    task_rows = await tasks.get_tasks(
        db, user.id, {i.task_id for i in items if i.task_id}, include_deleted=True
    )
    goal_refs = await goals.refs(db, user.id, {t.goal_id for t in task_rows.values() if t.goal_id})
    out = ProposalOut.model_validate(p)
    for i in items:
        item = ProposalItemOut.model_validate(i)
        t = task_rows.get(i.task_id) if i.task_id else None
        if t is not None:
            item.task = TaskRef.model_validate(t)
            item.goal = goal_refs.get(t.goal_id) if t.goal_id else None
        out.items.append(item)
    out.total_minutes = _minutes(items)
    return out


async def list_proposals(
    db: AsyncSession, user: users.User, limit: int = 20
) -> list[ProposalSummary]:
    rows = list(
        (
            await db.scalars(
                sa.select(ScheduleProposal)
                .where(ScheduleProposal.user_id == user.id)
                .order_by(ScheduleProposal.created_at.desc(), ScheduleProposal.id.desc())
                .limit(limit)
            )
        ).all()
    )
    out = []
    for p in rows:
        items = await _items(db, p.id)
        out.append(
            ProposalSummary(
                id=p.id,
                status=p.status,
                title=p.title,
                created_at=p.created_at,
                decided_at=p.decided_at,
                item_count=len(items),
                total_minutes=_minutes(items),
            )
        )
    return out


async def pending_plan(db: AsyncSession, user_id: uuid.UUID) -> PendingPlan | None:
    """The proposal waiting for review (at most one), for the dashboard badge."""
    p = await db.scalar(
        sa.select(ScheduleProposal)
        .where(
            ScheduleProposal.user_id == user_id,
            ScheduleProposal.status == ProposalStatus.pending,
        )
        .order_by(ScheduleProposal.created_at.desc())
        .limit(1)
    )
    if p is None:
        return None
    return PendingPlan(
        id=p.id,
        title=p.title,
        automatic=p.request.get("kind") == "auto",
        item_count=len(await _items(db, p.id)),
        created_at=p.created_at,
    )


# --- deciding --------------------------------------------------------------------------


def _require_pending(p: ScheduleProposal) -> None:
    if p.status != ProposalStatus.pending:
        raise Conflict(f"This proposal is already {p.status.value}.", code="proposal_not_pending")


async def set_accepted(
    db: AsyncSession, user: users.User, proposal_id: uuid.UUID, patch: ItemsPatch
) -> None:
    p = await get_proposal(db, user.id, proposal_id)
    _require_pending(p)
    items = {i.id: i for i in await _items(db, p.id)}
    unknown = set(patch.accepted) - set(items)
    if unknown:
        raise Unprocessable("Unknown proposal items.", code="proposal_item_not_found")
    for item_id, accepted in patch.accepted.items():
        items[item_id].accepted = accepted
    await db.flush()


async def reject(db: AsyncSession, user: users.User, proposal_id: uuid.UUID) -> None:
    p = await get_proposal(db, user.id, proposal_id)
    _require_pending(p)
    p.status, p.decided_at = ProposalStatus.rejected, utcnow()
    await db.flush()
    await record(db, user.id, p, ActivityAction.status_changed, {"status": ["pending", "rejected"]})


async def approve(db: AsyncSession, user: users.User, proposal_id: uuid.UUID) -> None:
    """Apply the accepted items in one transaction, after re-validating them against the
    calendar as it is *now*."""
    p = await get_proposal(db, user.id, proposal_id)
    _require_pending(p)
    now = utcnow()
    items = [i for i in await _items(db, p.id) if i.accepted]
    creates = [i for i in items if i.action == ItemAction.create]
    moves = [i for i in items if i.action == ItemAction.move]

    problems: list[str] = []
    blocks = []
    for i in creates:
        assert i.task_id and i.start_at and i.end_at
        if i.start_at < now:
            problems.append(f"The block at {i.start_at.isoformat()} is already in the past.")
        blocks.append(engine.Block(i.task_id, i.start_at, i.end_at))

    # A move is only safe if the session is still planned exactly where it was proposed from.
    moving: dict[uuid.UUID, uuid.UUID] = {}  # item id -> calendar event id
    for i in moves:
        assert i.session_id and i.start_at and i.end_at
        s = await db.get(WorkSession, i.session_id)
        ev = (
            (await calendar.events_by_ids(db, user.id, {s.calendar_event_id})).get(
                s.calendar_event_id
            )
            if s is not None and s.calendar_event_id
            else None
        )
        if (
            s is None
            or ev is None
            or s.status != SessionStatus.planned
            or ev.start_at != i.from_start_at
            or ev.end_at != i.from_end_at
        ):
            problems.append("A session in this plan was moved, reviewed or deleted.")
            continue
        if i.start_at < now:
            problems.append(f"The new slot at {i.start_at.isoformat()} is already in the past.")
        moving[i.id] = ev.id
        blocks.append(engine.Block(i.session_id, i.start_at, i.end_at))

    if blocks:
        settings = await users.get_settings(db, user.id)
        lo = min(b.start for b in blocks)
        hi = max(b.end for b in blocks)
        free = await free_time(
            db, user, lo, hi, settings.buffer_minutes, ignore_events=set(moving.values())
        )
        problems += engine.validate(blocks, free)
        open_tasks = await tasks.get_tasks(db, user.id, {i.task_id for i in creates if i.task_id})
        for i in creates:
            t = open_tasks.get(i.task_id) if i.task_id else None
            if t is None or t.status in (TaskStatus.completed, TaskStatus.archived):
                problems.append("A task in this plan was completed or deleted.")
                break
    if problems:
        raise Conflict(
            "Your calendar changed since this plan was made. Ask for a fresh plan.",
            code="proposal_stale",
            extra={"problems": problems},
        )

    for i in items:
        if i.action == ItemAction.mark_missed and i.session_id:
            s = await db.get(WorkSession, i.session_id)
            if s is not None and s.status == SessionStatus.planned:
                await sessions.update_session(
                    db, user, s.id, SessionPatch(status=SessionStatus.missed), Actor.user
                )
    for i in moves:
        await calendar.update_event(
            db,
            user,
            moving[i.id],
            EventPatch(start_at=i.start_at, end_at=i.end_at),
            actor=Actor.ai,
        )
    for i in creates:
        assert i.task_id and i.start_at and i.end_at
        s = await sessions.schedule_task(
            db,
            user,
            i.task_id,
            ScheduleIn(start_at=i.start_at, end_at=i.end_at, notes="Planned by GoalPilot"),
            actor=Actor.ai,
        )
        i.created_session_id = s.id
    p.status, p.decided_at = ProposalStatus.approved, now
    await db.flush()
    await record(db, user.id, p, ActivityAction.status_changed, {"status": ["pending", "approved"]})
