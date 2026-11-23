"""Daily journal (P4.2). One entry per local day with the SPEC §16 reflection fields, mood
and energy (Phase 4 decision 4), and up to three of the next day's priorities, which are
real tasks. The day's summary (tasks done, focus minutes, habits, workouts) is read from those
modules' tables and never copied. Streaks and trends are computed on read."""

import uuid
from dataclasses import dataclass
from datetime import date, timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFound, Unprocessable
from app.core.time import day_bounds, local_today
from app.modules.activity import service as activity
from app.modules.fitness import service as fitness
from app.modules.habits import service as habits
from app.modules.habits.models import Habit, HabitLog
from app.modules.journal.models import JournalEntry, JournalPriority
from app.modules.journal.schemas import (
    INSIGHT_DAYS,
    TEXT_FIELDS,
    DaySummary,
    DoneTask,
    JournalDay,
    JournalEntryOut,
    JournalIn,
    JournalInsights,
    JournalListItem,
    JournalToday,
    MoodPoint,
)
from app.modules.sessions import service as sessions
from app.modules.tasks import service as tasks
from app.modules.tasks.schemas import TaskOut
from app.modules.users import service as users
from app.shared import indexing
from app.shared.enums import ActivityAction, Actor
from app.shared.indexing import IndexSource, SourceKind

__all__ = ["streaks"]

ENTRY_FIELDS = [*TEXT_FIELDS, "mood", "energy"]


# --- pure helpers ----------------------------------------------------------------------


def streaks(days: set[date], today: date) -> tuple[int, int]:
    """(current, longest). The current streak ends today, or yesterday while today has no
    entry yet."""
    current = 0
    d = today if today in days else today - timedelta(days=1)
    while d in days:
        current += 1
        d -= timedelta(days=1)
    longest = run = 0
    prev: date | None = None
    for d in sorted(days):
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        longest = max(longest, run)
        prev = d
    return current, longest


def _preview(e: JournalEntry) -> str:
    for field in ("accomplished", "thoughts", "learned", "challenges", "grateful"):
        text = getattr(e, field)
        if text:
            text = " ".join(text.split())
            return text if len(text) <= 140 else text[:139].rstrip() + "…"
    return ""


# --- reads -----------------------------------------------------------------------------


async def _entry(db: AsyncSession, user_id: uuid.UUID, day: date) -> JournalEntry | None:
    return await db.scalar(
        sa.select(JournalEntry).where(JournalEntry.user_id == user_id, JournalEntry.day == day)
    )


async def _priorities(db: AsyncSession, user: users.User, entry_id: uuid.UUID) -> list[TaskOut]:
    ids = list(
        (
            await db.scalars(
                sa.select(JournalPriority.task_id)
                .where(JournalPriority.entry_id == entry_id)
                .order_by(JournalPriority.position)
            )
        ).all()
    )
    found = await tasks.get_tasks(db, user.id, set(ids))
    return await tasks.decorate(db, user, [found[i] for i in ids if i in found])


async def _entry_out(
    db: AsyncSession, user: users.User, day: date, e: JournalEntry | None
) -> JournalEntryOut:
    if e is None:
        return JournalEntryOut(day=day)
    out = JournalEntryOut.model_validate(e)
    out.exists = True
    out.priorities = await _priorities(db, user, e.id)
    return out


async def _summary(db: AsyncSession, user: users.User, day: date) -> DaySummary:
    start, end = day_bounds(day, user.timezone)
    done = await tasks.completed_between(db, user.id, start, end)
    done.sort(key=lambda t: t.completed_at or start)
    habit_rows = await db.scalars(
        sa.select(Habit.name)
        .join(HabitLog, HabitLog.habit_id == Habit.id)
        .where(
            Habit.user_id == user.id,
            HabitLog.day == day,
            HabitLog.count >= Habit.target_count,
        )
        .order_by(Habit.position)
    )
    total = None
    if day == local_today(user.timezone):
        total = (await habits.today(db, user)).total
    workouts, run_km = await fitness.day_facts(db, user, day)
    return DaySummary(
        tasks_completed=[DoneTask(id=t.id, title=t.title, kind=t.kind) for t in done],
        focus_minutes=await sessions.focused_minutes(db, user.id, start, end),
        habits_done=list(habit_rows.all()),
        habits_total=total,
        workouts=workouts,
        run_km=run_km,
    )


async def journal_day(db: AsyncSession, user: users.User, day: date) -> JournalDay:
    e = await _entry(db, user.id, day)
    before = await _entry(db, user.id, day - timedelta(days=1))
    return JournalDay(
        entry=await _entry_out(db, user, day, e),
        summary=await _summary(db, user, day),
        todays_priorities=await _priorities(db, user, before.id) if before else [],
    )


async def list_entries(
    db: AsyncSession, user: users.User, *, before: date | None = None, limit: int = 30
) -> list[JournalListItem]:
    stmt = sa.select(JournalEntry).where(JournalEntry.user_id == user.id)
    if before is not None:
        stmt = stmt.where(JournalEntry.day < before)
    rows = list((await db.scalars(stmt.order_by(JournalEntry.day.desc()).limit(limit))).all())
    counts: dict[uuid.UUID, int] = {}
    if rows:
        count_rows = await db.execute(
            sa.select(JournalPriority.entry_id, sa.func.count())
            .where(JournalPriority.entry_id.in_([e.id for e in rows]))
            .group_by(JournalPriority.entry_id)
        )
        counts = {r[0]: int(r[1]) for r in count_rows}
    return [
        JournalListItem(
            day=e.day,
            mood=e.mood,
            energy=e.energy,
            preview=_preview(e),
            priority_count=counts.get(e.id, 0),
        )
        for e in rows
    ]


async def _all_days(db: AsyncSession, user_id: uuid.UUID) -> set[date]:
    rows = await db.scalars(sa.select(JournalEntry.day).where(JournalEntry.user_id == user_id))
    return set(rows.all())


def _avg(values: list[int | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return round(sum(vals) / len(vals), 2) if vals else None


@dataclass(frozen=True)
class PeriodJournal:
    entries: int
    avg_mood: float | None
    avg_energy: float | None
    # The "challenges" field of each entry that has one, oldest first.
    challenges: list[str]


async def period(db: AsyncSession, user_id: uuid.UUID, first: date, last: date) -> PeriodJournal:
    """Entries, mood and energy over the local days [first, last] (weekly reviews)."""
    rows = list(
        (
            await db.scalars(
                sa.select(JournalEntry)
                .where(
                    JournalEntry.user_id == user_id,
                    JournalEntry.day >= first,
                    JournalEntry.day <= last,
                )
                .order_by(JournalEntry.day)
            )
        ).all()
    )
    return PeriodJournal(
        entries=len(rows),
        avg_mood=_avg([e.mood for e in rows]),
        avg_energy=_avg([e.energy for e in rows]),
        challenges=[e.challenges.strip() for e in rows if e.challenges and e.challenges.strip()],
    )


async def insights(db: AsyncSession, user: users.User, days: int = INSIGHT_DAYS) -> JournalInsights:
    today = local_today(user.timezone)
    first = today - timedelta(days=days - 1)
    current, longest = streaks(await _all_days(db, user.id), today)
    rows = list(
        (
            await db.scalars(
                sa.select(JournalEntry)
                .where(
                    JournalEntry.user_id == user.id,
                    JournalEntry.day >= first,
                    JournalEntry.day <= today,
                )
                .order_by(JournalEntry.day)
            )
        ).all()
    )
    week = [e for e in rows if e.day > today - timedelta(days=7)]
    return JournalInsights(
        streak=current,
        longest_streak=longest,
        entries=len(rows),
        days=days,
        avg_mood_7d=_avg([e.mood for e in week]),
        avg_energy_7d=_avg([e.energy for e in week]),
        series=[MoodPoint(day=e.day, mood=e.mood, energy=e.energy) for e in rows],
    )


async def today(db: AsyncSession, user: users.User) -> JournalToday:
    day = local_today(user.timezone)
    e = await _entry(db, user.id, day)
    yesterday = await _entry(db, user.id, day - timedelta(days=1))
    current, _ = streaks(await _all_days(db, user.id), day)
    return JournalToday(
        date=day,
        written=e is not None,
        mood=e.mood if e else None,
        streak=current,
        priorities=await _priorities(db, user, yesterday.id) if yesterday else [],
    )


# --- writes ----------------------------------------------------------------------------


async def _record(
    db: AsyncSession,
    user_id: uuid.UUID,
    entry_id: uuid.UUID,
    action: ActivityAction,
    changes: dict[str, list[object]] | None,
    actor: Actor,
) -> None:
    await activity.record(
        db,
        user_id=user_id,
        entity_type="journal_entry",
        entity_id=entry_id,
        action=action,
        actor=actor,
        changes=changes,
    )


def _index_source(e: JournalEntry) -> IndexSource:
    """The entry's reflection as markdown, one heading per field, for the knowledge index."""
    parts = [
        f"## {field.capitalize()}\n\n{text.strip()}"
        for field in TEXT_FIELDS
        if (text := getattr(e, field)) and text.strip()
    ]
    return IndexSource(
        kind=SourceKind.journal,
        id=e.id,
        user_id=e.user_id,
        title=f"Journal {e.day:%d %b %Y}",
        text="\n\n".join(parts),
        day=e.day,
        active=bool(parts),
    )


async def index_sources(db: AsyncSession, user_id: uuid.UUID) -> list[IndexSource]:
    rows = await db.scalars(sa.select(JournalEntry).where(JournalEntry.user_id == user_id))
    return [_index_source(e) for e in rows.all()]


def _is_empty(data: JournalIn) -> bool:
    return all(getattr(data, f) is None for f in ENTRY_FIELDS) and not data.priority_task_ids


async def put_entry(
    db: AsyncSession, user: users.User, day: date, data: JournalIn, actor: Actor = Actor.user
) -> None:
    if day > local_today(user.timezone):
        raise Unprocessable("You can't write a future day's journal.", code="journal_future_day")
    e = await _entry(db, user.id, day)
    if _is_empty(data):
        if e is not None:
            await delete_entry(db, user, day, actor)
        return

    found = await tasks.get_tasks(db, user.id, set(data.priority_task_ids))
    if len(found) != len(data.priority_task_ids):
        raise NotFound("One or more tasks do not exist.", code="task_not_found")

    values = data.model_dump(include=set(ENTRY_FIELDS))
    if e is None:
        e = JournalEntry(user_id=user.id, day=day, **values)
        db.add(e)
        await db.flush()
        changes = activity.snapshot(e, ["day", *ENTRY_FIELDS])
        action = ActivityAction.created
    else:
        changes = activity.diff(e, values)
        for key, value in values.items():
            setattr(e, key, value)
        action = ActivityAction.updated

    old = [
        p.task_id
        for p in (
            await db.scalars(
                sa.select(JournalPriority)
                .where(JournalPriority.entry_id == e.id)
                .order_by(JournalPriority.position)
            )
        ).all()
    ]
    if old != data.priority_task_ids:
        await db.execute(sa.delete(JournalPriority).where(JournalPriority.entry_id == e.id))
        for i, task_id in enumerate(data.priority_task_ids):
            db.add(JournalPriority(entry_id=e.id, task_id=task_id, position=i))
        changes["priorities"] = [
            [str(t) for t in old],
            [str(t) for t in data.priority_task_ids],
        ]
    await db.flush()
    if action == ActivityAction.created or {*TEXT_FIELDS} & changes.keys():
        await indexing.changed(db, _index_source(e))
    if changes:
        # Reflection text stays out of the log; only which fields changed.
        logged: dict[str, list[object]] = {
            k: ([None, None] if k in TEXT_FIELDS else v) for k, v in changes.items()
        }
        await _record(db, user.id, e.id, action, logged, actor)


async def delete_entry(
    db: AsyncSession, user: users.User, day: date, actor: Actor = Actor.user
) -> None:
    e = await _entry(db, user.id, day)
    if e is None:
        raise NotFound("No journal entry for that day.", code="journal_entry_not_found")
    await _record(
        db, user.id, e.id, ActivityAction.deleted, {"day": [e.day.isoformat(), None]}, actor
    )
    await indexing.removed(db, user.id, SourceKind.journal, e.id)
    await db.delete(e)
    await db.flush()


async def daily_mood(
    db: AsyncSession, user_id: uuid.UUID, first: date, last: date
) -> dict[date, tuple[int | None, int | None]]:
    """(mood, energy) per day with an entry (P6.5)."""
    rows = await db.execute(
        sa.select(JournalEntry.day, JournalEntry.mood, JournalEntry.energy).where(
            JournalEntry.user_id == user_id, JournalEntry.day >= first, JournalEntry.day <= last
        )
    )
    return {d: (m, e) for d, m, e in rows.all()}
