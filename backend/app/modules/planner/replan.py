"""Background re-planning (P2.4).

A periodic job (Celery beat → `run_all`) looks at each user's schedule for two kinds of
trouble:

* **missed** — planned sessions whose block ended a while ago and nobody reviewed;
* **conflicts** — upcoming planned sessions (not fixed) that no longer fit: a busy event now
  overlaps them, or the availability windows changed so they fall outside.

When it finds any, it *prepares* a normal proposal (mark the missed ones, re-plan their time,
move the clashing ones nearby). Nothing touches the calendar until the user approves it.

It stays out of the way: it never replaces a proposal the user asked for and is still
reviewing, and it never proposes the same set of problems twice (a rejected automatic plan
stays rejected until something changes)."""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.time import local_midnight, local_today, utcnow
from app.modules.calendar import service as calendar
from app.modules.planner import engine
from app.modules.planner.changes import Upcoming, upcoming_sessions
from app.modules.planner.models import (
    ItemAction,
    ProposalStatus,
    ScheduleProposal,
    ScheduleProposalItem,
)
from app.modules.planner.schemas import PlanRequest, ReplanCheckOut, Warning_
from app.modules.planner.service import (
    PLANNABLE,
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
from app.modules.tasks.models import Task
from app.modules.users import service as users
from app.shared.enums import ActivityAction, Actor, SessionStatus

log = structlog.get_logger(__name__)

AUTO = "auto"
# A session isn't "missed" the minute it ends: give the user time to review it themselves.
GRACE = timedelta(minutes=30)
HORIZON_DAYS = 14


@dataclass(frozen=True)
class Triggers:
    missed: list[tuple[uuid.UUID, uuid.UUID]]  # (session id, task id)
    conflicts: list[Upcoming]

    def __bool__(self) -> bool:
        return bool(self.missed or self.conflicts)

    @property
    def fingerprint(self) -> str:
        """Identifies this exact set of problems, so the same set is proposed only once."""
        keys = sorted(
            [f"m:{sid}" for sid, _ in self.missed]
            + [f"c:{u.session_id}@{u.start.isoformat()}" for u in self.conflicts]
        )
        return hashlib.sha256("|".join(keys).encode()).hexdigest()[:32]


def _window_end(user: users.User, now: datetime) -> datetime:
    return local_midnight(
        local_today(user.timezone, now) + timedelta(days=HORIZON_DAYS), user.timezone
    )


async def detect(db: AsyncSession, user: users.User, now: datetime) -> Triggers:
    block = calendar.CalendarEvent
    missed = [
        (sid, tid)
        for sid, tid in (
            await db.execute(
                sa.select(WorkSession.id, WorkSession.task_id)
                .join(block, block.id == WorkSession.calendar_event_id)
                .join(Task, Task.id == WorkSession.task_id)
                .where(
                    WorkSession.user_id == user.id,
                    WorkSession.status == SessionStatus.planned,
                    block.deleted_at.is_(None),
                    block.end_at <= now - GRACE,
                    Task.deleted_at.is_(None),
                    Task.status.in_(PLANNABLE),
                )
                .order_by(block.start_at)
            )
        ).all()
        if tid is not None
    ]

    conflicts: list[Upcoming] = []
    # Without availability windows there is nowhere to move anything to.
    if await users.get_availability(db, user.id):
        window_end = _window_end(user, now)
        upcoming = [
            u
            for u in await upcoming_sessions(db, user.id, now, window_end)
            if not u.fixed and u.task.deleted_at is None and u.task.status in PLANNABLE
        ]
        if upcoming:
            # Work blocks don't count against each other here, only real events and
            # availability. No buffer: only genuine clashes are worth a proposal.
            free = await free_time(
                db, user, now, window_end, 0, ignore_events={u.event_id for u in upcoming}
            )
            conflicts = [
                u
                for u in upcoming
                if engine.validate([engine.Block(u.session_id, u.start, u.end)], free)
            ]
    return Triggers(missed, conflicts)


def _title(t: Triggers) -> str:
    parts = []
    if t.missed:
        n = len(t.missed)
        parts.append(f"{n} missed session{'' if n == 1 else 's'}")
    if t.conflicts:
        n = len(t.conflicts)
        parts.append(f"{n} clash{'' if n == 1 else 'es'} with your calendar")
    return "Re-plan: " + " · ".join(parts)


def _fmt(dt: datetime, tz_name: str) -> str:
    return dt.astimezone(ZoneInfo(tz_name)).strftime("%a %d %b %H:%M")


async def _latest(
    db: AsyncSession, user_id: uuid.UUID, *where: sa.ColumnElement[bool]
) -> ScheduleProposal | None:
    return await db.scalar(
        sa.select(ScheduleProposal)
        .where(ScheduleProposal.user_id == user_id, *where)
        .order_by(ScheduleProposal.created_at.desc(), ScheduleProposal.id.desc())
        .limit(1)
    )


def is_automatic(p: ScheduleProposal) -> bool:
    return p.request.get("kind") == AUTO


async def check_user(
    db: AsyncSession, user: users.User, now: datetime | None = None
) -> ReplanCheckOut:
    """Look for trouble in one user's schedule and, if there is new trouble, prepare a
    proposal. Safe to run as often as you like."""
    now = now or utcnow()
    t = await detect(db, user, now)
    out = ReplanCheckOut(missed=len(t.missed), conflicts=len(t.conflicts))
    if not t:
        out.skipped = "nothing_to_do"
        return out

    pending = await _latest(db, user.id, ScheduleProposal.status == ProposalStatus.pending)
    if pending is not None and not is_automatic(pending):
        out.skipped = "user_reviewing"
        return out
    fingerprint = t.fingerprint
    last_auto = await _latest(db, user.id, ScheduleProposal.request["kind"].astext == AUTO)
    if last_auto is not None and last_auto.request.get("fingerprint") == fingerprint:
        out.skipped = "already_proposed"
        return out

    out.proposal_id = (await _propose(db, user, t, fingerprint, now)).id
    return out


async def _propose(
    db: AsyncSession, user: users.User, t: Triggers, fingerprint: str, now: datetime
) -> ScheduleProposal:
    settings = await users.get_settings(db, user.id)
    tz_name = user.timezone
    window_end = _window_end(user, now)

    # Missed work: the same machinery as a manual plan, limited to the affected tasks.
    missed_tasks = list(dict.fromkeys(tid for _, tid in t.missed))[:200]
    wl = (
        await workload(
            db,
            user,
            PlanRequest(task_ids=missed_tasks, include_missed=True, days=HORIZON_DAYS),
            settings,
            now,
        )
        if missed_tasks
        else None
    )
    new_work = wl.plan_tasks if wl else []
    warnings: list[Warning_] = list(wl.warnings) if wl else []

    # Clashing sessions: re-placed as single blocks, as close to their old time as possible.
    moving = t.conflicts
    ignore = {u.event_id for u in moving}
    free = await free_time(db, user, now, window_end, settings.buffer_minutes, ignore_events=ignore)
    plan_tasks = [
        engine.PlanTask(
            id=u.session_id,
            minutes=u.minutes,
            priority=u.task.priority,
            due_at=u.task.due_at,
            single=True,
            preferred=u.start,
        )
        for u in moving
    ] + new_work
    params = engine_settings(
        user, settings, await planned_by_day(db, user, now, window_end, ignore_events=ignore)
    )
    result = await solve(plan_tasks, free, now, window_end, params)

    placed: dict[uuid.UUID, engine.Block] = {}
    for b in result.blocks:
        placed.setdefault(b.task_id, b)
    by_id = wl.by_id if wl else {}
    for u in moving:
        if u.session_id not in placed:
            warnings.append(
                Warning_(
                    kind="unmoved",
                    task_id=u.task.id,
                    message=f"“{u.task.title}” ({_fmt(u.start, tz_name)}) clashes with your "
                    "calendar and there is no other free slot for it.",
                )
            )
    for tid, minutes in result.unplaced.items():
        if tid in by_id:
            warnings.append(
                Warning_(
                    kind="unplaced",
                    task_id=tid,
                    message=f"{minutes} min of “{by_id[tid].title}” didn't fit in the next "
                    f"{HORIZON_DAYS} days.",
                )
            )
    titles = {u.session_id: u.task.title for u in moving} | {k: v.title for k, v in by_id.items()}
    for pid, minutes in result.late.items():
        warnings.append(
            Warning_(
                kind="late",
                message=f"“{titles.get(pid, 'A task')}” finishes about {human(minutes)} after "
                "its deadline.",
            )
        )

    await supersede_pending(db, user.id, now)
    proposal = ScheduleProposal(
        user_id=user.id,
        title=_title(t),
        request={
            "kind": AUTO,
            "fingerprint": fingerprint,
            "missed": len(t.missed),
            "conflicts": len(t.conflicts),
            "days": HORIZON_DAYS,
        },
        window_start=now,
        window_end=window_end,
        warnings=[w.model_dump(mode="json") for w in warnings],
    )
    db.add(proposal)
    await db.flush()

    items: list[ScheduleProposalItem] = []
    for s, lo, hi in sorted(wl.missed if wl else [], key=lambda m: m[1]):
        items.append(
            ScheduleProposalItem(
                action=ItemAction.mark_missed,
                task_id=s.task_id,
                session_id=s.id,
                start_at=lo,
                end_at=hi,
                reason="Past session that was never reviewed; its time is re-planned below.",
            )
        )
    for u in moving:
        to = placed.get(u.session_id)
        if to is None or to.start == u.start:
            continue
        items.append(
            ScheduleProposalItem(
                action=ItemAction.move,
                task_id=u.task.id,
                session_id=u.session_id,
                start_at=to.start,
                end_at=to.end,
                from_start_at=u.start,
                from_end_at=u.end,
                reason=f"Moved from {_fmt(u.start, tz_name)}: it clashes with your calendar "
                "or availability.",
            )
        )
    for b in result.blocks:
        row = by_id.get(b.task_id)
        if row is None:
            continue
        items.append(
            ScheduleProposalItem(
                action=ItemAction.create,
                task_id=row.id,
                start_at=b.start,
                end_at=b.end,
                reason=task_reason(row, tz_name),
            )
        )
    for position, item in enumerate(items):
        item.proposal_id, item.position = proposal.id, position
        db.add(item)
    await db.flush()
    await record(
        db, user.id, proposal, ActivityAction.created, {"status": [None, "pending"]}, Actor.system
    )
    return proposal


async def run_all(sessionmaker: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    """The periodic job: check every user, each in its own transaction, so one failure
    doesn't stop the rest."""
    async with sessionmaker() as db:
        user_ids = await users.list_user_ids(db)
    stats = {"users": len(user_ids), "proposals": 0, "errors": 0}
    for user_id in user_ids:
        try:
            async with sessionmaker() as db, db.begin():
                user = await users.get_user(db, user_id)
                if user is None:
                    continue
                result = await check_user(db, user)
            if result.proposal_id:
                stats["proposals"] += 1
                log.info(
                    "replan.proposed",
                    user_id=str(user_id),
                    proposal_id=str(result.proposal_id),
                    missed=result.missed,
                    conflicts=result.conflicts,
                )
        except Exception:
            stats["errors"] += 1
            log.exception("replan.failed", user_id=str(user_id))
    return stats
