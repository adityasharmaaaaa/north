"""Schedule changes: structured edits ("keep Sunday free", "move this session to tomorrow",
"two hours of maths every morning", "less project work next week", "finish five days early")
turned into a normal proposal.

Each change is validated here (dates in range, sessions and goals that exist and belong to
the user, fixed blocks never moved). Then one engine run decides concrete times. Existing
sessions that have to move are re-placed as single blocks, kept close to their old time.
Nothing is written to the calendar until the proposal is approved."""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Unprocessable
from app.core.time import local_midnight, local_today, localize, utcnow
from app.modules.calendar import service as calendar
from app.modules.goals import service as goals
from app.modules.goals.models import Goal
from app.modules.planner import engine
from app.modules.planner.models import ItemAction, ScheduleProposal, ScheduleProposalItem
from app.modules.planner.schemas import (
    AddTime,
    ChangeRequest,
    FinishEarlier,
    KeepFree,
    LimitLoad,
    MoveSessions,
    PlanRequest,
    Warning_,
)
from app.modules.planner.service import (
    engine_settings,
    free_time,
    human,
    planned_by_day,
    record,
    solve,
    supersede_pending,
    task_reason,
    workload,
)
from app.modules.sessions.models import WorkSession
from app.modules.tasks import service as tasks
from app.modules.tasks.models import Task
from app.modules.users import service as users
from app.shared.enums import ActivityAction, Actor, Flexibility, SessionStatus

MAX_DAYS = 28


@dataclass(frozen=True)
class Upcoming:
    """A planned session ahead of now, with its block and task."""

    session_id: uuid.UUID
    event_id: uuid.UUID
    task: Task
    start: datetime
    end: datetime
    fixed: bool

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


@dataclass
class _Move:
    windows: list[engine.Interval] | None
    preferred: datetime | None
    reason: str
    due_at: datetime | None = None


@dataclass
class _Plan:
    excluded: list[engine.Interval] = field(default_factory=list)
    moves: dict[uuid.UUID, _Move] = field(default_factory=dict)
    new_work: dict[uuid.UUID, engine.PlanTask] = field(default_factory=dict)
    caps: list[engine.GroupCap] = field(default_factory=list)
    # (label, requested minutes, plan-task ids) to compare with what was placed
    asks: list[tuple[str, int, set[uuid.UUID]]] = field(default_factory=list)
    warnings: list[Warning_] = field(default_factory=list)


def _dates_of(change: object) -> list[date]:
    if isinstance(change, KeepFree | AddTime | LimitLoad):
        return list(change.dates)
    if isinstance(change, MoveSessions):
        return [change.to_date]
    return []


def _fmt(dt: datetime, tz_name: str) -> str:
    return dt.astimezone(ZoneInfo(tz_name)).strftime("%a %d %b %H:%M")


def _day(d: date) -> str:
    return d.strftime("%a %d %b")


async def upcoming_sessions(
    db: AsyncSession, user_id: uuid.UUID, start: datetime, end: datetime
) -> list[Upcoming]:
    block = calendar.CalendarEvent
    rows = await db.execute(
        sa.select(WorkSession.id, block.id, block.start_at, block.end_at, block.flexibility, Task)
        .join(block, block.id == WorkSession.calendar_event_id)
        .join(Task, Task.id == WorkSession.task_id)
        .where(
            WorkSession.user_id == user_id,
            WorkSession.status == SessionStatus.planned,
            block.deleted_at.is_(None),
            block.start_at >= start,
            block.start_at < end,
        )
        .order_by(block.start_at)
    )
    return [
        Upcoming(sid, eid, task, lo, hi, flex == Flexibility.fixed)
        for sid, eid, lo, hi, flex, task in rows.all()
        if lo is not None and hi is not None
    ]


async def propose_changes(
    db: AsyncSession,
    user: users.User,
    req: ChangeRequest,
    actor: Actor = Actor.user,
) -> ScheduleProposal:
    settings = await users.get_settings(db, user.id)
    tz_name = user.timezone
    now = utcnow()
    today = local_today(tz_name, now)

    all_dates = [d for c in req.changes for d in _dates_of(c)]
    if any(d < today or d >= today + timedelta(days=MAX_DAYS) for d in all_dates):
        raise Unprocessable(
            f"Changes can only cover today and the next {MAX_DAYS - 1} days.",
            code="change_out_of_range",
        )
    days = max([req.days] + [(d - today).days + 1 for d in all_dates])
    window_end = local_midnight(today + timedelta(days=days), tz_name)

    def span(d: date, start: time | None, end: time | None) -> engine.Interval | None:
        lo = localize(datetime.combine(d, start or time.min), tz_name)
        hi = (
            localize(datetime.combine(d, end), tz_name)
            if end
            else local_midnight(d + timedelta(days=1), tz_name)
        )
        lo, hi = max(lo, now), min(hi, window_end)
        return (lo, hi) if lo < hi else None

    upcoming = await upcoming_sessions(db, user.id, now, window_end)
    by_session = {u.session_id: u for u in upcoming}
    plan = _Plan()

    def move(u: Upcoming, spec: _Move) -> None:
        if u.fixed:
            plan.warnings.append(
                Warning_(
                    kind="fixed",
                    task_id=u.task.id,
                    message=f"“{u.task.title}” on {_fmt(u.start, tz_name)} is fixed, so it "
                    "was left where it is.",
                )
            )
            return
        plan.moves.setdefault(u.session_id, spec)

    async def goal_of(goal_id: uuid.UUID) -> Goal:
        return await goals.get_goal(db, user.id, goal_id)

    async def open_work(req_: PlanRequest) -> list[engine.PlanTask]:
        return (await workload(db, user, req_, settings, now)).plan_tasks

    for change in req.changes:
        if isinstance(change, KeepFree):
            spans = [s for d in change.dates if (s := span(d, change.start_time, change.end_time))]
            plan.excluded += spans
            label = ", ".join(_day(d) for d in sorted(change.dates))
            for u in upcoming:
                if any(u.start < hi and u.end > lo for lo, hi in spans):
                    move(
                        u,
                        _Move(
                            None,
                            u.start,
                            f"Moved from {_fmt(u.start, tz_name)} to keep {label} free.",
                        ),
                    )

        elif isinstance(change, MoveSessions):
            target = span(change.to_date, change.start_time, change.end_time)
            for sid in change.session_ids:
                sel = by_session.get(sid)
                if sel is None:
                    raise Unprocessable(
                        "Only upcoming planned sessions can be moved.", code="session_not_movable"
                    )
                if target is None:
                    raise Unprocessable(
                        "There is no time left on that day to move it to.",
                        code="change_out_of_range",
                    )
                # Same time of day on the new date, unless a time range was given.
                same_time = localize(
                    datetime.combine(
                        change.to_date, sel.start.astimezone(ZoneInfo(tz_name)).time()
                    ),
                    tz_name,
                )
                preferred = same_time if change.start_time is None else target[0]
                move(
                    sel,
                    _Move([target], preferred, f"Moved from {_fmt(sel.start, tz_name)} as asked."),
                )

        elif isinstance(change, LimitLoad):
            goal = await goal_of(change.goal_id)
            dates = frozenset(change.dates)
            ids: set[uuid.UUID] = set()
            for u in upcoming:
                if (
                    u.task.goal_id == goal.id
                    and u.start.astimezone(ZoneInfo(tz_name)).date() in dates
                ):
                    move(
                        u,
                        _Move(
                            None,
                            u.start,
                            f"Moved from {_fmt(u.start, tz_name)} to keep "
                            f"“{goal.title}” under {human(change.max_minutes_per_day)} a "
                            "day.",
                        ),
                    )
                    ids.add(u.session_id)
            if ids:
                plan.caps.append(engine.GroupCap(frozenset(ids), change.max_minutes_per_day, dates))

        elif isinstance(change, FinishEarlier):
            goal = await goal_of(change.goal_id)
            shift = timedelta(days=change.days)
            goal_due = (
                local_midnight(goal.target_date + timedelta(days=1), tz_name) - shift
                if goal.target_date
                else None
            )
            work = await open_work(PlanRequest(goal_id=goal.id, include_missed=False))
            deadlines = {t.id: t.due_at for t in work}
            if goal_due is None and not any(deadlines.values()):
                plan.warnings.append(
                    Warning_(
                        kind="no_deadline",
                        message=f"“{goal.title}” has no target date or task deadlines to bring "
                        "forward. Set a target date on the goal first.",
                    )
                )
                continue

            for t in work:
                plan.new_work.setdefault(
                    t.id, replace(t, due_at=t.due_at - shift if t.due_at else goal_due)
                )
            for u in upcoming:
                if u.task.goal_id == goal.id:
                    move(
                        u,
                        _Move(
                            None,
                            u.start,
                            f"Moved earlier so “{goal.title}” finishes {change.days} days sooner.",
                            u.task.due_at - shift if u.task.due_at else goal_due,
                        ),
                    )

        elif isinstance(change, AddTime):
            if change.task_ids:
                found = await tasks.get_tasks(db, user.id, set(change.task_ids))
                if len(found) != len(set(change.task_ids)):
                    raise Unprocessable("Unknown tasks in the change.", code="task_not_found")
                label = ", ".join(f"“{t.title}”" for t in found.values())
                work = await open_work(PlanRequest(task_ids=change.task_ids, include_missed=False))
            else:
                assert change.goal_id
                goal = await goal_of(change.goal_id)
                label = f"“{goal.title}”"
                work = await open_work(PlanRequest(goal_id=goal.id, include_missed=False))
            spans = [s for d in change.dates if (s := span(d, change.start_time, change.end_time))]
            requested = change.minutes_per_day * len(spans)
            if not work or not spans:
                plan.warnings.append(
                    Warning_(
                        kind="nothing_to_add",
                        message=f"{label} has no open work left to schedule."
                        if not work
                        else "Those times have already passed.",
                    )
                )
                continue
            block = min(change.minutes_per_day, 240)
            ids = set()
            for t in work:
                if t.id in plan.new_work:
                    continue
                plan.new_work[t.id] = replace(
                    t, minutes=min(t.minutes, requested), windows=tuple(spans), max_block=block
                )
                ids.add(t.id)
            if ids:
                plan.caps.append(
                    engine.GroupCap(frozenset(ids), change.minutes_per_day, frozenset(change.dates))
                )
                plan.asks.append((label, requested, ids))

    # --- one engine run over everything ---------------------------------------------------
    moving = [by_session[sid] for sid in plan.moves]
    ignore = {u.event_id for u in moving}
    free = await free_time(
        db,
        user,
        now,
        window_end,
        settings.buffer_minutes,
        ignore_events=ignore,
        exclude=plan.excluded,
    )
    plan_tasks = [
        engine.PlanTask(
            id=u.session_id,
            minutes=u.minutes,
            priority=u.task.priority,
            due_at=plan.moves[u.session_id].due_at or u.task.due_at,
            windows=tuple(w) if (w := plan.moves[u.session_id].windows) is not None else None,
            single=True,
            preferred=plan.moves[u.session_id].preferred,
        )
        for u in moving
    ] + list(plan.new_work.values())
    params = engine_settings(
        user,
        settings,
        await planned_by_day(db, user, now, window_end, ignore_events=ignore),
        group_caps=tuple(plan.caps),
    )
    result = await solve(plan_tasks, free, now, window_end, params)

    placed: dict[uuid.UUID, list[engine.Block]] = defaultdict(list)
    for b in result.blocks:
        placed[b.task_id].append(b)
    task_rows = await tasks.get_tasks(db, user.id, set(plan.new_work))
    warnings = plan.warnings

    for u in moving:
        if not placed.get(u.session_id):
            warnings.append(
                Warning_(
                    kind="unmoved",
                    task_id=u.task.id,
                    message=f"No other free slot for “{u.task.title}” ({_fmt(u.start, tz_name)}); "
                    "it stays where it is.",
                )
            )
    for label, requested, ids in plan.asks:
        got = sum(b.minutes for i in ids for b in placed.get(i, []))
        if got < requested:
            warnings.append(
                Warning_(
                    kind="partial",
                    message=f"Found {human(got)} of the {human(requested)} asked for {label}."
                    if got
                    else f"No free time matched the request for {label}.",
                )
            )
    titles = {u.session_id: u.task.title for u in moving} | {
        t.id: t.title for t in task_rows.values()
    }
    for pid, minutes in result.late.items():
        warnings.append(
            Warning_(
                kind="late",
                task_id=by_session[pid].task.id if pid in by_session else pid,
                message=f"“{titles.get(pid, 'A task')}” still ends about {human(minutes)} after "
                "its (new) deadline.",
            )
        )

    await supersede_pending(db, user.id, now)
    proposal = ScheduleProposal(
        user_id=user.id,
        title=req.title or "Schedule changes",
        request={"kind": "changes", **req.model_dump(mode="json")},
        window_start=now,
        window_end=window_end,
        warnings=[w.model_dump(mode="json") for w in warnings],
    )
    db.add(proposal)
    await db.flush()

    position = 0
    for u in moving:
        for b in placed.get(u.session_id, []):
            if b.start == u.start:
                continue  # already in the right place
            db.add(
                ScheduleProposalItem(
                    proposal_id=proposal.id,
                    position=position,
                    action=ItemAction.move,
                    task_id=u.task.id,
                    session_id=u.session_id,
                    start_at=b.start,
                    end_at=b.end,
                    from_start_at=u.start,
                    from_end_at=u.end,
                    reason=plan.moves[u.session_id].reason,
                )
            )
            position += 1
    for b in result.blocks:
        row = task_rows.get(b.task_id)
        if row is None:
            continue
        db.add(
            ScheduleProposalItem(
                proposal_id=proposal.id,
                position=position,
                action=ItemAction.create,
                task_id=row.id,
                start_at=b.start,
                end_at=b.end,
                reason=task_reason(row, tz_name),
            )
        )
        position += 1
    await db.flush()
    await record(
        db, user.id, proposal, ActivityAction.created, {"status": [None, "pending"]}, actor
    )
    return proposal
