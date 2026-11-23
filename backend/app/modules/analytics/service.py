"""Cross-domain analytics (P6.5): deterministic facts over the weeks you choose.

Weekly series across domains, time and progress by life area, goal pace, how reliably
planned sessions are kept by weekday and hour, and the strongest associations between daily
series (stats.py). Everything comes from the owning modules' read helpers; nothing is
stored."""

import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds, local_today
from app.modules.analytics import stats
from app.modules.analytics.schemas import (
    AnalyticsOut,
    AreaRow,
    GoalPace,
    Relationship,
    ReliabilityCell,
    Series,
    WeekRow,
)
from app.modules.finance import service as finance
from app.modules.fitness import service as fitness
from app.modules.goals import service as goals
from app.modules.journal import service as journal
from app.modules.sessions import service as sessions
from app.modules.tasks import service as tasks
from app.modules.users import service as users
from app.shared.enums import GoalStatus

# Pairs worth asking about: (x, y, lag in days). y on the same day unless lagged.
PAIRS: list[tuple[Series, Series, int]] = [
    ("sleep", "deep_work", 0),
    ("sleep", "mood", 0),
    ("sleep", "energy", 0),
    ("workout", "mood", 0),
    ("workout", "energy", 0),
    ("workout", "deep_work", 1),
    ("deep_work", "mood", 0),
    ("energy", "deep_work", 0),
    ("spending", "mood", 0),
]
# Series counted as zero on a day without data (you did none); the others are only known
# on days you logged them.
COUNTED: set[Series] = {"deep_work", "tasks_done", "workout", "spending"}
MAX_RELATIONSHIPS = 5


async def analytics(db: AsyncSession, user: users.User, weeks: int = 12) -> AnalyticsOut:
    settings = await users.get_settings(db, user.id)
    today = local_today(user.timezone)
    first = stats.week_start(today, settings.week_starts_on) - timedelta(weeks=weeks - 1)
    start, _ = day_bounds(first, user.timezone)
    _, end = day_bounds(today, user.timezone)
    days = [first + timedelta(days=i) for i in range((today - first).days + 1)]

    focus = await sessions.daily_focus(db, user, start, end)
    done = await tasks.daily_completed(db, user, start, end)
    moods = await journal.daily_mood(db, user.id, first, today)
    active, sleep = await fitness.daily_activity(db, user, first, today)
    spend = await finance.daily_spend(db, user.id, first, today)

    daily: dict[Series, dict[date, float]] = {
        "deep_work": {d: float(v) for d, v in focus.items()},
        "tasks_done": {d: float(v) for d, v in done.items()},
        "sleep": {d: float(v) for d, v in sleep.items()},
        "mood": {d: float(m) for d, (m, _) in moods.items() if m is not None},
        "energy": {d: float(e) for d, (_, e) in moods.items() if e is not None},
        "workout": {d: float(v) for d, v in active.items()},
        "spending": {d: float(v) for d, v in spend.items()},
    }
    tracked = {d for series in daily.values() for d in series}
    if tracked:
        # Counted series are zero on tracked days without an entry, from the first day of
        # any data on: a day you logged sleep but did no deep work is a real zero.
        since = min(tracked)
        for name in COUNTED:
            for d in days:
                if d >= since:
                    daily[name].setdefault(d, 0.0)

    return AnalyticsOut(
        weeks=_weeks(daily, days, settings.week_starts_on),
        areas=await _areas(db, user, start, end),
        goals=await _goals(db, user, start, end, weeks),
        reliability=(grid := await _reliability(db, user, start, end)),
        kept_rate=(
            sum(c.kept for c in grid) / planned
            if (planned := sum(c.planned for c in grid))
            else None
        ),
        relationships=_relationships(daily),
        days_with_data=len(tracked),
        min_days=stats.MIN_DAYS,
    )


def _weeks(
    daily: dict[Series, dict[date, float]], days: list[date], starts_on: int
) -> list[WeekRow]:
    buckets: dict[date, list[date]] = defaultdict(list)
    for d in days:
        buckets[stats.week_start(d, starts_on)].append(d)

    def total(name: Series, ds: list[date]) -> float:
        return sum(daily[name].get(d, 0.0) for d in ds)

    def avg(name: Series, ds: list[date]) -> float | None:
        m = stats.mean([daily[name][d] for d in ds if d in daily[name]])
        return round(m, 2) if m is not None else None

    return [
        WeekRow(
            week_start=wk,
            deep_work_minutes=int(total("deep_work", ds)),
            tasks_done=int(total("tasks_done", ds)),
            sleep_minutes_avg=avg("sleep", ds),
            mood_avg=avg("mood", ds),
            energy_avg=avg("energy", ds),
            workouts=int(total("workout", ds)),
            spend_paise=int(total("spending", ds)),
        )
        for wk, ds in sorted(buckets.items())
    ]


def _relationships(daily: dict[Series, dict[date, float]]) -> list[Relationship]:
    found = []
    for x, y, lag in PAIRS:
        xs, ys = stats.paired(daily[x], daily[y], lag)
        if len(xs) < stats.MIN_DAYS:
            continue
        rho = stats.spearman(xs, ys)
        if rho is None or abs(rho) < stats.SHOW_AT:
            continue
        found.append(
            Relationship(
                x=x,
                y=y,
                lag_days=lag,
                rho=round(rho, 2),
                days=len(xs),
                strength=stats.strength(rho),
            )
        )
    found.sort(key=lambda r: -abs(r.rho))
    return found[:MAX_RELATIONSHIPS]


async def _areas(
    db: AsyncSession, user: users.User, start: datetime, end: datetime
) -> list[AreaRow]:
    by_task = await sessions.minutes_by_task_between(db, user.id, start, end)
    task_rows = await tasks.get_tasks(db, user.id, set(by_task), include_deleted=True)
    goal_list = await goals.list_goals(db, user, status=[GoalStatus.active])
    goal_area = {g.id: g.area_id for g in goal_list}
    minutes: dict[uuid.UUID | None, int] = defaultdict(int)
    for task_id, m in by_task.items():
        t = task_rows.get(task_id)
        area: uuid.UUID | None = None
        if t is not None:
            area = t.area_id or (goal_area.get(t.goal_id) if t.goal_id else None)
        minutes[area] += m
    progress: dict[uuid.UUID | None, list[float]] = defaultdict(list)
    for g in goal_list:
        progress[g.area_id].append(g.progress)
    names = {a.id: a.name for a in await users.list_areas(db, user.id)}
    keys = set(minutes) | set(progress)
    rows = [
        AreaRow(
            area_id=k,
            name=names.get(k, "No area") if k else "No area",
            minutes=minutes.get(k, 0),
            active_goals=len(progress.get(k, [])),
            progress_avg=round(p, 3)
            if (p := stats.mean(progress.get(k, []))) is not None
            else None,
        )
        for k in keys
    ]
    rows.sort(key=lambda r: (-r.minutes, r.name))
    return rows


async def _goals(
    db: AsyncSession, user: users.User, start: datetime, end: datetime, weeks: int
) -> list[GoalPace]:
    active = await goals.list_goals(db, user, status=[GoalStatus.active])
    completed = await tasks.completed_between(db, user.id, start, end)
    per_goal: dict[uuid.UUID, int] = defaultdict(int)
    for t in completed:
        if t.goal_id:
            per_goal[t.goal_id] += 1
    out = [
        GoalPace(
            id=g.id,
            title=g.title,
            progress=g.progress,
            expected_progress=g.expected_progress,
            target_date=g.target_date,
            forecast_date=g.forecast_date,
            days_late=(g.forecast_date - g.target_date).days
            if g.forecast_date and g.target_date
            else None,
            tasks_done=per_goal.get(g.id, 0),
            tasks_per_week=round(per_goal.get(g.id, 0) / weeks, 2),
        )
        for g in active
    ]
    out.sort(key=lambda g: (-(g.days_late or 0), g.title))
    return out


async def _reliability(
    db: AsyncSession, user: users.User, start: datetime, end: datetime
) -> list[ReliabilityCell]:
    zone = ZoneInfo(user.timezone)
    cells: dict[tuple[int, int], list[int]] = defaultdict(lambda: [0, 0])
    for when, kept in await sessions.planned_outcomes(db, user.id, start, end):
        local = when.astimezone(zone)
        cell = cells[(local.weekday(), local.hour)]
        cell[0] += 1
        cell[1] += int(kept)
    return [
        ReliabilityCell(weekday=w, hour=h, planned=p, kept=k)
        for (w, h), (p, k) in sorted(cells.items())
    ]
