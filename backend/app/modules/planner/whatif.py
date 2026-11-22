"""What-if planning: run the engine on today's open work, then again on a hypothetical
(days off, extra weekly work, deadlines brought forward) and compare per goal. Read-only:
nothing is stored and the calendar is never touched."""

import math
import uuid
from collections import defaultdict
from dataclasses import replace
from datetime import datetime, time, timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import local_midnight, local_today, localize, utcnow
from app.modules.goals import service as goals
from app.modules.goals.models import Goal
from app.modules.planner import engine
from app.modules.planner.changes import upcoming_sessions
from app.modules.planner.schemas import (
    ExtraOutlook,
    GoalOutlook,
    GoalTime,
    Outlook,
    PlanRequest,
    WhatIfOut,
    WhatIfRequest,
)
from app.modules.planner.service import engine_settings, free_time, planned_by_day, solve, workload
from app.modules.sessions.models import WorkSession
from app.modules.tasks.models import Task
from app.modules.users import service as users
from app.shared.enums import Priority, SessionStatus

LOOKBACK_DAYS = 28
EXTRA_NAMESPACE = uuid.UUID("6f1c5c1e-0000-4000-8000-000000000000")


def _minutes(intervals: list[engine.Interval]) -> int:
    return sum(int((hi - lo).total_seconds() // 60) for lo, hi in intervals)


def _round_up(minutes: float) -> int:
    return int(math.ceil(minutes / 15) * 15) if minutes > 0 else 0


async def what_if(db: AsyncSession, user: users.User, req: WhatIfRequest) -> WhatIfOut:
    settings = await users.get_settings(db, user.id)
    tz_name = user.timezone
    now = utcnow()
    today = local_today(tz_name, now)
    window_end = local_midnight(today + timedelta(days=req.days), tz_name)

    wl = await workload(db, user, PlanRequest(days=req.days), settings, now)
    task_goal = {t.id: t.goal_id for t in wl.by_id.values()}
    params = engine_settings(user, settings, await planned_by_day(db, user, now, window_end))
    free = await free_time(db, user, now, window_end, settings.buffer_minutes)

    upcoming = await upcoming_sessions(db, user.id, now, window_end)
    planned_end: dict[uuid.UUID, datetime] = {}
    for u in upcoming:
        if u.task.goal_id:
            planned_end[u.task.goal_id] = max(planned_end.get(u.task.goal_id, u.end), u.end)

    goal_ids = set(req.goal_ids or []) or {
        gid for gid in [*task_goal.values(), *planned_end] if gid is not None
    }
    goal_rows = {
        g.id: g
        for g in (
            await db.scalars(
                sa.select(Goal).where(
                    Goal.user_id == user.id,
                    Goal.id.in_(goal_ids),
                    Goal.deleted_at.is_(None),
                )
            )
        ).all()
    }
    refs = await goals.refs(db, user.id, set(goal_rows))

    def outlook(
        result: engine.PlanResult,
        plan_tasks: list[engine.PlanTask],
        free_now: list[engine.Interval],
        shift: int,
        extra: dict[uuid.UUID, tuple[str, int]],
    ) -> Outlook:
        placed: dict[uuid.UUID, int] = defaultdict(int)
        last: dict[uuid.UUID, datetime] = {}
        for b in result.blocks:
            placed[b.task_id] += b.minutes
            gid = task_goal.get(b.task_id)
            if gid is not None:
                last[gid] = max(last.get(gid, b.end), b.end)
        out: list[GoalOutlook] = []
        for gid, g in goal_rows.items():
            mine = [t for t in plan_tasks if task_goal.get(t.id) == gid]
            remaining = sum(t.minutes for t in mine)
            got = sum(placed[t.id] for t in mine)
            ends = [x for x in (last.get(gid), planned_end.get(gid)) if x is not None]
            finish = max(ends) if ends else None
            target = g.target_date - timedelta(days=shift) if g.target_date else None
            on_track = None
            if target is not None:
                deadline = local_midnight(target + timedelta(days=1), tz_name)
                on_track = got >= remaining and (finish is None or finish <= deadline)
            out.append(
                GoalOutlook(
                    goal=refs[gid],
                    target_date=target,
                    remaining_minutes=remaining,
                    placed_minutes=got,
                    unplaced_minutes=remaining - got,
                    finish_at=finish if remaining or gid in planned_end else None,
                    on_track=on_track,
                    late_tasks=sum(1 for t in mine if t.id in result.late),
                )
            )
        out.sort(key=lambda o: (-o.unplaced_minutes, -o.remaining_minutes, o.goal.title))
        total = sum(t.minutes for t in plan_tasks if t.id not in extra)
        got_total = sum(v for k, v in placed.items() if k not in extra)
        return Outlook(
            placed_minutes=got_total,
            unplaced_minutes=total - got_total,
            free_minutes=_minutes(free_now),
            goals=out,
            extra=[
                ExtraOutlook(label=label, requested_minutes=minutes, placed_minutes=placed[i])
                for i, (label, minutes) in extra.items()
            ],
        )

    base_result = await solve(wl.plan_tasks, free, now, window_end, params)
    baseline = outlook(base_result, wl.plan_tasks, free, 0, {})

    scenario: Outlook | None = None
    changed = req.days_off or req.extra_work or req.finish_earlier_days
    if changed:
        off = [
            (
                max(now, localize(datetime.combine(d, time.min), tz_name)),
                local_midnight(d + timedelta(days=1), tz_name),
            )
            for d in req.days_off
        ]
        s_free = (
            await free_time(db, user, now, window_end, settings.buffer_minutes, exclude=off)
            if off
            else free
        )
        shift = timedelta(days=req.finish_earlier_days)
        s_tasks = [
            replace(t, due_at=t.due_at - shift)
            if shift and t.due_at and (not req.goal_ids or task_goal.get(t.id) in goal_ids)
            else t
            for t in wl.plan_tasks
        ]
        extra: dict[uuid.UUID, tuple[str, int]] = {}
        for n, item in enumerate(req.extra_work):
            # One synthetic task per week of the window, sized to the days it covers.
            week_start = today
            while week_start < today + timedelta(days=req.days):
                week_end = min(week_start + timedelta(days=7), today + timedelta(days=req.days))
                share = item.minutes_per_week * (week_end - week_start).days / 7
                minutes = _round_up(share)
                if minutes:
                    tid = uuid.uuid5(EXTRA_NAMESPACE, f"{n}:{week_start.isoformat()}")
                    window = (
                        max(now, local_midnight(week_start, tz_name)),
                        local_midnight(week_end, tz_name),
                    )
                    s_tasks.append(engine.PlanTask(tid, minutes, Priority.high, windows=(window,)))
                    extra[tid] = (item.label, minutes)
                week_start = week_end
        s_result = await solve(s_tasks, s_free, now, window_end, params)
        scenario = outlook(s_result, s_tasks, s_free, req.finish_earlier_days, extra)
        # Extra work that didn't fit counts toward the shortfall too.
        scenario_short = scenario.unplaced_minutes + sum(
            e.requested_minutes - e.placed_minutes for e in scenario.extra
        )
    else:
        scenario_short = baseline.unplaced_minutes

    return WhatIfOut(
        window_start=now,
        window_end=window_end,
        baseline=baseline,
        scenario=scenario,
        additional_minutes_needed=_round_up(scenario_short * 7 / req.days),
        time_by_goal=await time_by_goal(db, user, now, window_end),
    )


async def time_by_goal(
    db: AsyncSession, user: users.User, now: datetime, window_end: datetime
) -> list[GoalTime]:
    """Where the time goes: minutes logged per goal over the last four weeks, and minutes
    already planned for it in the window."""
    since = now - timedelta(days=LOOKBACK_DAYS)
    logged_rows = await db.execute(
        sa.select(Task.goal_id, sa.func.coalesce(sa.func.sum(WorkSession.actual_minutes), 0))
        .join(Task, Task.id == WorkSession.task_id)
        .where(
            WorkSession.user_id == user.id,
            WorkSession.status.in_((SessionStatus.completed, SessionStatus.partial)),
            WorkSession.actual_start_at >= since,
            Task.goal_id.is_not(None),
        )
        .group_by(Task.goal_id)
    )
    logged: dict[uuid.UUID, int] = {gid: int(m or 0) for gid, m in logged_rows.all() if gid}
    planned: dict[uuid.UUID, int] = defaultdict(int)
    for u in await upcoming_sessions(db, user.id, now, window_end):
        if u.task.goal_id:
            planned[u.task.goal_id] += u.minutes
    ids = set(logged) | set(planned)
    refs = await goals.refs(db, user.id, ids)
    out = [
        GoalTime(goal=refs[g], logged_minutes=logged.get(g, 0), planned_minutes=planned.get(g, 0))
        for g in ids
        if g in refs
    ]
    out.sort(key=lambda x: (-(x.logged_minutes + x.planned_minutes), x.goal.title))
    return out
