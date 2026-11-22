"""Focus analytics (P3.5): read models over work sessions, computed in the user's timezone.
Nothing is stored. The window is whole weeks (`week_starts_on`) ending with the current one.

- **Heatmap:** focused minutes and the minutes-weighted focus rating per local weekday by hour.
  A session's minutes are spread over the wall-clock hours it spanned (pauses spread evenly),
  so a three-hour morning session doesn't all land on its first hour.
- **Planned vs actual:** per week, work-block minutes planned vs minutes actually focused, and
  how many resolved blocks were kept (completed or partial, vs missed or skipped).
- **Attention:** focused minutes per goal (through the session's task); the rest is "no goal".
  Minutes per subject live in `learning.analytics`, which owns subjects."""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds, local_today, utcnow
from app.modules.calendar import service as calendar
from app.modules.goals import service as goals
from app.modules.sessions.models import WorkSession
from app.modules.sessions.schemas import (
    AttentionSlice,
    FocusAnalytics,
    FocusWeek,
    HeatCell,
)
from app.modules.sessions.service import DONE
from app.modules.tasks import service as tasks
from app.modules.users import service as users
from app.shared.enums import SessionStatus

# A best hour needs at least this much rated focus behind it to mean anything.
BEST_HOUR_MIN_MINUTES = 60
RESOLVED = (*DONE, SessionStatus.missed, SessionStatus.skipped)


@dataclass(frozen=True)
class Span:
    """One finished session: when it ran and how much of it was focus."""

    start: datetime
    end: datetime | None
    minutes: int
    rating: int | None


def started_at() -> sa.ColumnElement[datetime]:
    """When a finished session happened: its actual start, or its block's start when it was
    marked done with minutes only. Queries using it outer-join the session's block."""
    return sa.func.coalesce(WorkSession.actual_start_at, calendar.CalendarEvent.start_at)


def week_start(day: date, week_starts_on: int) -> date:
    return day - timedelta(days=(day.weekday() - week_starts_on) % 7)


def window(today: date, weeks: int, week_starts_on: int) -> list[date]:
    """First day of each week in the window, oldest first, ending with today's week."""
    last = week_start(today, week_starts_on)
    return [last - timedelta(days=7 * (weeks - 1 - i)) for i in range(weeks)]


def _hour_pieces(span: Span, zone: ZoneInfo) -> list[tuple[datetime, float]]:
    """(local hour start, share of the session) for each wall-clock hour the session touched."""
    start = span.start.astimezone(zone)
    end = (span.end or span.start + timedelta(minutes=span.minutes)).astimezone(zone)
    total = (end - start).total_seconds()
    if total <= 0:
        return [(start.replace(minute=0, second=0, microsecond=0), 1.0)]
    pieces: list[tuple[datetime, float]] = []
    cursor = start
    while cursor < end:
        hour = cursor.replace(minute=0, second=0, microsecond=0)
        # Wall-clock +1h, then normalised through UTC (zone offsets can be half-hours).
        nxt = (hour + timedelta(hours=1)).astimezone(UTC).astimezone(zone)
        stop = min(nxt, end)
        pieces.append((hour, (stop - cursor).total_seconds() / total))
        cursor = stop
    return pieces


def heatmap(spans: Iterable[Span], tz_name: str) -> list[HeatCell]:
    zone = ZoneInfo(tz_name)
    minutes: dict[tuple[int, int], float] = defaultdict(float)
    rated: dict[tuple[int, int], float] = defaultdict(float)
    rating_sum: dict[tuple[int, int], float] = defaultdict(float)
    sessions: dict[tuple[int, int], int] = defaultdict(int)
    for s in spans:
        if s.minutes <= 0:
            continue
        for hour, share in _hour_pieces(s, zone):
            key = (hour.weekday(), hour.hour)
            m = s.minutes * share
            minutes[key] += m
            sessions[key] += 1
            if s.rating is not None:
                rated[key] += m
                rating_sum[key] += m * s.rating
    cells = []
    for key in sorted(minutes):
        if round(minutes[key]) <= 0:
            continue
        cells.append(
            HeatCell(
                weekday=key[0],
                hour=key[1],
                minutes=round(minutes[key]),
                sessions=sessions[key],
                avg_rating=round(rating_sum[key] / rated[key], 1) if rated[key] else None,
                rated_minutes=round(rated[key]),
            )
        )
    return cells


def best_hour(cells: Iterable[HeatCell]) -> int | None:
    """The hour of day (all weekdays together) with the highest minutes-weighted focus
    rating, among hours with enough rated focus. Ties go to the hour with more focus."""
    rated: dict[int, float] = defaultdict(float)
    weighted: dict[int, float] = defaultdict(float)
    for c in cells:
        if c.avg_rating is not None:
            rated[c.hour] += c.rated_minutes
            weighted[c.hour] += c.rated_minutes * c.avg_rating
    candidates = [h for h, m in rated.items() if m >= BEST_HOUR_MIN_MINUTES]
    if not candidates:
        return None
    return max(candidates, key=lambda h: (weighted[h] / rated[h], rated[h], -h))


async def analytics(db: AsyncSession, user: users.User, weeks: int) -> FocusAnalytics:
    settings = await users.get_settings(db, user.id)
    now = utcnow()
    today = local_today(user.timezone, now)
    firsts = window(today, weeks, settings.week_starts_on)
    start, _ = day_bounds(firsts[0], user.timezone)
    _, end = day_bounds(today, user.timezone)

    zone = ZoneInfo(user.timezone)

    def week_of(instant: datetime) -> date:
        return week_start(instant.astimezone(zone).date(), settings.week_starts_on)

    at = started_at()
    rows = (
        await db.execute(
            sa.select(
                at,
                WorkSession.actual_end_at,
                WorkSession.actual_minutes,
                WorkSession.focus_rating,
                tasks.Task.goal_id,
            )
            .select_from(WorkSession)
            .outerjoin(tasks.Task, tasks.Task.id == WorkSession.task_id)
            .outerjoin(
                calendar.CalendarEvent, calendar.CalendarEvent.id == WorkSession.calendar_event_id
            )
            .where(
                WorkSession.user_id == user.id,
                WorkSession.status.in_(DONE),
                at >= start,
                at < end,
            )
        )
    ).all()
    spans: list[Span] = []
    actual: dict[date, int] = defaultdict(int)
    by_goal: dict[uuid.UUID | None, int] = defaultdict(int)
    ratings: list[int] = []
    for began, ended, minutes, rating, goal_id in rows:
        if began is None:  # excluded by the query; narrows the type
            continue
        spans.append(Span(began, ended, minutes or 0, rating))
        actual[week_of(began)] += minutes or 0
        by_goal[goal_id] += minutes or 0
        if rating is not None:
            ratings.append(rating)

    # Planned: work blocks that start in the window, whatever became of them.
    block = calendar.CalendarEvent
    blocks = (
        await db.execute(
            sa.select(block.start_at, block.end_at, WorkSession.status)
            .join(WorkSession, WorkSession.calendar_event_id == block.id)
            .where(
                WorkSession.user_id == user.id,
                block.deleted_at.is_(None),
                block.start_at >= start,
                block.start_at < end,
            )
        )
    ).all()
    planned: dict[date, int] = defaultdict(int)
    resolved: dict[date, int] = defaultdict(int)
    kept: dict[date, int] = defaultdict(int)
    for b_start, b_end, status in blocks:
        if b_start is None or b_end is None:
            continue
        wk = week_of(b_start)
        planned[wk] += int((b_end - b_start).total_seconds() // 60)
        if status in RESOLVED and b_end <= now:
            resolved[wk] += 1
            kept[wk] += status in DONE

    goal_refs = await goals.refs(db, user.id, {g for g in by_goal if g is not None})
    slices = [
        AttentionSlice(goal=goal_refs.get(g) if g else None, minutes=m)
        for g, m in by_goal.items()
        if m > 0
    ]
    # A deleted goal's time counts as "no goal".
    merged: dict[uuid.UUID | None, AttentionSlice] = {}
    for s in slices:
        key = s.goal.id if s.goal else None
        if key in merged:
            merged[key].minutes += s.minutes
        else:
            merged[key] = s
    cells = heatmap(spans, user.timezone)
    return FocusAnalytics(
        start=firsts[0],
        end=today,
        weeks=weeks,
        total_minutes=sum(s.minutes for s in spans),
        sessions=len(spans),
        avg_rating=round(sum(ratings) / len(ratings), 1) if ratings else None,
        best_hour=best_hour(cells),
        heatmap=cells,
        weekly=[
            FocusWeek(
                week_start=wk,
                planned_minutes=planned[wk],
                actual_minutes=actual[wk],
                blocks_resolved=resolved[wk],
                blocks_kept=kept[wk],
            )
            for wk in firsts
        ],
        by_goal=sorted(merged.values(), key=lambda s: -s.minutes),
    )
