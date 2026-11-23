"""Habits (P3.4). Owns habits and their per-day logs. Tick-boxes only, never calendar
blocks (Phase 3 decision 3). Streaks and adherence are computed from the logs in the
user's timezone (`stats.py`), never stored.

A habit linked to a goal counts toward that goal's health through
`goals.stats_hooks.habit_adherence_by_goal`, registered at startup (ADR 0001)."""

import uuid
from collections import defaultdict
from datetime import date, timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import local_today, utcnow
from app.modules.activity import service as activity
from app.modules.goals import service as goals
from app.modules.habits import stats
from app.modules.habits.models import Habit, HabitLog, HabitSchedule
from app.modules.habits.schemas import (
    EDIT_WINDOW_DAYS,
    HabitCreate,
    HabitDay,
    HabitMove,
    HabitOut,
    HabitPatch,
    HabitsToday,
)
from app.modules.users import service as users
from app.shared import quickfind as qf
from app.shared.enums import ActivityAction, Actor
from app.shared.ordering import key_between
from app.shared.quickfind import Found

__all__ = ["register_hooks", "today"]

HABIT_FIELDS = [
    "name",
    "area_id",
    "goal_id",
    "schedule",
    "times_per_week",
    "weekdays",
    "target_count",
]
# The window a goal's health looks at.
GOAL_ADHERENCE_DAYS = 30
MAX_GRID_DAYS = 182

Logs = dict[uuid.UUID, dict[date, int]]


# --- lookups ---------------------------------------------------------------------------


async def get_habit(db: AsyncSession, user_id: uuid.UUID, habit_id: uuid.UUID) -> Habit:
    h = await db.get(Habit, habit_id)
    if h is None or h.user_id != user_id:
        raise NotFound("Habit not found.", code="habit_not_found")
    return h


async def _habits(
    db: AsyncSession, user_id: uuid.UUID, *, include_archived: bool = False
) -> list[Habit]:
    stmt = sa.select(Habit).where(Habit.user_id == user_id)
    if not include_archived:
        stmt = stmt.where(Habit.archived_at.is_(None))
    return list((await db.scalars(stmt.order_by(Habit.position, Habit.id))).all())


async def _logs(db: AsyncSession, habit_ids: list[uuid.UUID]) -> Logs:
    """Every log of these habits. A habit has at most one row per day, so this stays
    small for a personal app; streaks may reach back arbitrarily far."""
    out: Logs = defaultdict(dict)
    if not habit_ids:
        return out
    rows = await db.execute(
        sa.select(HabitLog.habit_id, HabitLog.day, HabitLog.count).where(
            HabitLog.habit_id.in_(habit_ids)
        )
    )
    for habit_id, day, count in rows.tuples():
        out[habit_id][day] = count
    return out


def _start(h: Habit, counts: dict[date, int], tz_name: str) -> date:
    """The habit's first day: when it was created, or the earliest back-filled day."""
    created = local_today(tz_name, h.created_at)
    return min([created, *counts.keys()])


# --- read model ------------------------------------------------------------------------


async def _decorate(
    db: AsyncSession, user: users.User, habits: list[Habit], today: date, days: int
) -> list[HabitOut]:
    logs = await _logs(db, [h.id for h in habits])
    goal_refs = await goals.refs(db, user.id, {h.goal_id for h in habits if h.goal_id})
    lo = today - timedelta(days=days - 1)
    out = []
    for h in habits:
        counts = logs.get(h.id, {})
        start = _start(h, counts, user.timezone)
        item = HabitOut.model_validate(
            {
                **{f: getattr(h, f) for f in HabitOut.model_fields if hasattr(h, f)},
                "goal": goal_refs.get(h.goal_id) if h.goal_id else None,
                "start_date": start,
            }
        )
        item.today_count = counts.get(today, 0)
        item.done_today = stats.is_done(h, counts, today)
        item.on_today_list = h.archived_at is None and stats.on_today_list(h, counts, today)
        item.week_done = stats.week_done(h, counts, today, today)
        item.streak = stats.streak(h, counts, start, today)
        item.adherence_30 = _round(stats.adherence(h, counts, start, today, 30))
        item.adherence_90 = _round(stats.adherence(h, counts, start, today, 90))
        item.days = [
            HabitDay(day=d, count=c) for d, c in sorted(counts.items()) if lo <= d <= today
        ]
        out.append(item)
    return out


def _round(x: float | None) -> float | None:
    return round(x, 4) if x is not None else None


async def list_habits(
    db: AsyncSession, user: users.User, *, include_archived: bool = False, days: int = 28
) -> list[HabitOut]:
    today_ = local_today(user.timezone)
    habits = await _habits(db, user.id, include_archived=include_archived)
    return await _decorate(db, user, habits, today_, min(max(days, 1), MAX_GRID_DAYS))


async def habit_out(
    db: AsyncSession, user: users.User, habit_id: uuid.UUID, days: int = 28
) -> HabitOut:
    h = await get_habit(db, user.id, habit_id)
    return (await _decorate(db, user, [h], local_today(user.timezone), days))[0]


async def today(db: AsyncSession, user: users.User) -> HabitsToday:
    day = local_today(user.timezone)
    habits = [h for h in await list_habits(db, user, days=7) if h.on_today_list]
    return HabitsToday(
        date=day,
        habits=habits,
        done=sum(1 for h in habits if h.done_today),
        total=len(habits),
    )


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
        entity_type="habit",
        entity_id=entity_id,
        action=action,
        actor=actor,
        changes=changes,
    )


async def _unique_name(
    db: AsyncSession, user_id: uuid.UUID, name: str, exclude: uuid.UUID | None = None
) -> None:
    stmt = sa.select(Habit.id).where(
        Habit.user_id == user_id, sa.func.lower(Habit.name) == name.lower()
    )
    if exclude is not None:
        stmt = stmt.where(Habit.id != exclude)
    if await db.scalar(stmt):
        raise Conflict("You already have a habit with that name.", code="habit_name_taken")


async def _check_links(
    db: AsyncSession, user_id: uuid.UUID, area_id: uuid.UUID | None, goal_id: uuid.UUID | None
) -> None:
    await users.ensure_area(db, user_id, area_id)
    if goal_id:
        await goals.get_goal(db, user_id, goal_id)


def _normalize_schedule(
    schedule: HabitSchedule, times_per_week: int | None, weekdays: list[int] | None
) -> tuple[int | None, list[int] | None]:
    """Keep only the field the schedule uses; reject a schedule missing its field."""
    if schedule == HabitSchedule.weekly:
        if times_per_week is None:
            raise Unprocessable(
                "A weekly habit needs times per week.", code="habit_schedule_invalid"
            )
        return times_per_week, None
    if schedule == HabitSchedule.weekdays:
        if not weekdays:
            raise Unprocessable("Pick at least one weekday.", code="habit_schedule_invalid")
        return None, weekdays
    return None, None


async def create_habit(
    db: AsyncSession, user: users.User, data: HabitCreate, actor: Actor = Actor.user
) -> Habit:
    name = data.name.strip()
    await _unique_name(db, user.id, name)
    await _check_links(db, user.id, data.area_id, data.goal_id)
    tpw, wd = _normalize_schedule(data.schedule, data.times_per_week, data.weekdays)
    last = await db.scalar(
        sa.select(Habit.position)
        .where(Habit.user_id == user.id)
        .order_by(Habit.position.desc())
        .limit(1)
    )
    h = Habit(
        user_id=user.id,
        **{
            **data.model_dump(),
            "name": name,
            "times_per_week": tpw,
            "weekdays": wd,
        },
        position=key_between(last, None),
    )
    db.add(h)
    await db.flush()
    await _record(
        db, user.id, h.id, ActivityAction.created, activity.snapshot(h, HABIT_FIELDS), actor
    )
    return h


async def update_habit(
    db: AsyncSession,
    user: users.User,
    habit_id: uuid.UUID,
    patch: HabitPatch,
    actor: Actor = Actor.user,
) -> Habit:
    h = await get_habit(db, user.id, habit_id)
    data = patch.model_dump(exclude_unset=True)
    for required in ("name", "schedule", "target_count", "archived"):
        if required in data and data[required] is None:
            raise Unprocessable(f"{required} cannot be null.", code="null_not_allowed")
    if "name" in data:
        data["name"] = data["name"].strip()
        await _unique_name(db, user.id, data["name"], exclude=h.id)
    await _check_links(db, user.id, data.get("area_id"), data.get("goal_id"))
    if {"schedule", "times_per_week", "weekdays"} & data.keys():
        schedule = data.get("schedule", h.schedule)
        data["schedule"] = schedule
        data["times_per_week"], data["weekdays"] = _normalize_schedule(
            schedule,
            data.get("times_per_week", h.times_per_week),
            data.get("weekdays", h.weekdays),
        )
    archived = data.pop("archived", None)
    changes = activity.diff(h, data)
    for key, value in data.items():
        setattr(h, key, value)
    if archived is not None and archived != (h.archived_at is not None):
        h.archived_at = utcnow() if archived else None
        changes["archived"] = [not archived, archived]
    await db.flush()
    if changes:
        await _record(db, user.id, h.id, ActivityAction.updated, changes, actor)
    return h


async def move_habit(
    db: AsyncSession, user: users.User, habit_id: uuid.UUID, body: HabitMove
) -> Habit:
    h = await get_habit(db, user.id, habit_id)
    after = await get_habit(db, user.id, body.after_id) if body.after_id else None
    before = await get_habit(db, user.id, body.before_id) if body.before_id else None
    if after is None and before is None:
        raise Unprocessable("Give after_id or before_id.", code="move_target_required")
    h.position = key_between(after.position if after else None, before.position if before else None)
    await db.flush()
    return h


async def delete_habit(
    db: AsyncSession, user: users.User, habit_id: uuid.UUID, actor: Actor = Actor.user
) -> None:
    """Deletes the habit and its history. Archive it instead to keep the history."""
    h = await get_habit(db, user.id, habit_id)
    await _record(db, user.id, h.id, ActivityAction.deleted, {"name": [h.name, None]}, actor)
    await db.delete(h)
    await db.flush()


async def set_log(
    db: AsyncSession,
    user: users.User,
    habit_id: uuid.UUID,
    day: date,
    count: int,
    actor: Actor = Actor.user,
) -> None:
    """Set the count for a local day: today or up to EDIT_WINDOW_DAYS back. 0 clears it."""
    h = await get_habit(db, user.id, habit_id)
    today_ = local_today(user.timezone)
    if day > today_ or day < today_ - timedelta(days=EDIT_WINDOW_DAYS):
        raise Unprocessable(
            f"You can tick today or the last {EDIT_WINDOW_DAYS} days.",
            code="habit_day_out_of_range",
        )
    if h.archived_at is not None:
        raise Conflict("Unarchive the habit to tick it.", code="habit_archived")
    row = await db.scalar(sa.select(HabitLog).where(HabitLog.habit_id == h.id, HabitLog.day == day))
    old = row.count if row else 0
    if old == count:
        return
    if count == 0:
        assert row is not None
        await db.delete(row)
    elif row is None:
        db.add(HabitLog(user_id=user.id, habit_id=h.id, day=day, count=count))
    else:
        row.count = count
    await db.flush()
    await _record(
        db, user.id, h.id, ActivityAction.updated, {f"count@{day.isoformat()}": [old, count]}, actor
    )


async def period_adherence(
    db: AsyncSession, user: users.User, first: date, last: date
) -> list[tuple[str, float]]:
    """Each live habit's adherence over the local days [first, last] (weekly reviews).
    Habits with nothing due in the period are left out."""
    now = local_today(user.timezone)
    last = min(last, now)
    if last < first:
        return []
    habits = await _habits(db, user.id)
    logs = await _logs(db, [h.id for h in habits])
    out = []
    for h in habits:
        counts = logs.get(h.id, {})
        a = stats.adherence(
            h, counts, _start(h, counts, user.timezone), last, (last - first).days + 1, now
        )
        if a is not None:
            out.append((h.name, round(a, 4)))
    return out


# --- hooks -----------------------------------------------------------------------------


async def _adherence_by_goal(
    db: AsyncSession, user_id: uuid.UUID, tz_name: str, today_: date
) -> dict[uuid.UUID, float]:
    """Mean 30-day adherence of each goal's active habits (habits with nothing due yet
    don't count)."""
    rows = await db.scalars(
        sa.select(Habit).where(
            Habit.user_id == user_id, Habit.goal_id.is_not(None), Habit.archived_at.is_(None)
        )
    )
    habits = list(rows.all())
    logs = await _logs(db, [h.id for h in habits])
    per_goal: dict[uuid.UUID, list[float]] = defaultdict(list)
    for h in habits:
        counts = logs.get(h.id, {})
        a = stats.adherence(h, counts, _start(h, counts, tz_name), today_, GOAL_ADHERENCE_DAYS)
        if a is not None and h.goal_id is not None:
            per_goal[h.goal_id].append(a)
    return {g: sum(v) / len(v) for g, v in per_goal.items()}


async def _on_goal_deleted(db: AsyncSession, user_id: uuid.UUID, goal_id: uuid.UUID) -> None:
    await db.execute(
        sa.update(Habit)
        .where(Habit.user_id == user_id, Habit.goal_id == goal_id)
        .values(goal_id=None)
    )


def register_hooks() -> None:
    goals.stats_hooks.habit_adherence_by_goal = _adherence_by_goal
    goals.add_listener(goals.goal_deleted_listeners, _on_goal_deleted)


async def quick_find(db: AsyncSession, user_id: uuid.UUID, q: str, limit: int) -> list[Found]:
    s = qf.score(Habit.name, q)
    stmt = sa.select(Habit, s).where(Habit.user_id == user_id, Habit.archived_at.is_(None))
    if q:
        stmt = stmt.where(qf.matches(Habit.name, q))
    rows = await db.execute(stmt.order_by(s.desc(), Habit.updated_at.desc()).limit(limit))
    return [
        Found("habit", h.id, h.name, None, "/habits", int(sc), h.updated_at) for h, sc in rows.all()
    ]
