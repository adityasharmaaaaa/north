"""Streaks and adherence for habits. Pure functions of local dates (no clock, no DB).

A day is *done* when its count reaches the habit's daily target. Today never counts
against a habit: an unticked today neither breaks a streak nor lowers adherence; it only
helps once ticked.
- daily / weekdays: the streak is consecutive scheduled days done (other days are skipped);
  adherence is scheduled days done / scheduled days.
- weekly (N per week, weeks Mon-Sun): the streak is consecutive weeks with N done days;
  adherence is done days (capped at N per week) / N per week, over whole weeks (the window
  widens to the Monday it falls in). A week cut short by the habit's start asks for
  min(N, days available)."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Protocol

from app.modules.habits.models import HabitSchedule


class RuleLike(Protocol):
    schedule: HabitSchedule
    times_per_week: int | None
    weekdays: list[int] | None
    target_count: int


@dataclass(frozen=True)
class Rule:
    schedule: HabitSchedule
    times_per_week: int | None = None
    weekdays: list[int] | None = None
    target_count: int = 1


Counts = Mapping[date, int]


def _days(start: date, end: date) -> Iterable[date]:
    """Inclusive range; empty when end < start."""
    for i in range((end - start).days + 1):
        yield start + timedelta(days=i)


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def is_done(rule: RuleLike, counts: Counts, d: date) -> bool:
    return counts.get(d, 0) >= rule.target_count


def scheduled_on(rule: RuleLike, d: date) -> bool:
    if rule.schedule == HabitSchedule.weekdays:
        return d.weekday() in (rule.weekdays or [])
    return True


def _weekly_n(rule: RuleLike) -> int:
    return rule.times_per_week or 1


def week_done(rule: RuleLike, counts: Counts, d: date, until: date | None = None) -> int:
    """Done days in d's Mon-Sun week, up to `until` (inclusive) when given."""
    ws = week_start(d)
    end = ws + timedelta(days=6) if until is None else min(ws + timedelta(days=6), until)
    return sum(1 for x in _days(ws, end) if is_done(rule, counts, x))


def streak(rule: RuleLike, counts: Counts, start: date, today: date) -> int:
    """Current streak: days for daily/weekday habits, weeks for weekly ones."""
    if rule.schedule == HabitSchedule.weekly:
        n = _weekly_n(rule)
        w = week_start(today)
        run = 0
        # The current week counts once met; until then it doesn't break the streak.
        if week_done(rule, counts, w, today) >= n:
            run = 1
        w -= timedelta(days=7)
        while w + timedelta(days=6) >= start:
            available = (w + timedelta(days=6) - max(w, start)).days + 1
            if week_done(rule, counts, w) >= min(n, available):
                run += 1
                w -= timedelta(days=7)
            else:
                break
        return run

    run = 0
    d = today
    if not is_done(rule, counts, d):
        d -= timedelta(days=1)
    while d >= start:
        if scheduled_on(rule, d):
            if not is_done(rule, counts, d):
                break
            run += 1
        d -= timedelta(days=1)
    return run


def adherence(
    rule: RuleLike,
    counts: Counts,
    start: date,
    today: date,
    days: int,
    now: date | None = None,
) -> float | None:
    """Share of the last `days` days (from the habit's start) kept. None when nothing was
    due yet in the window. `today` ends the window; `now` (default: `today`) is the real
    today, so a past window's last week and last day count as closed."""
    now = now or today
    lo = max(start, today - timedelta(days=days - 1))
    if lo > today:
        return None
    done = due = 0
    if rule.schedule == HabitSchedule.weekly:
        n = _weekly_n(rule)
        lo = max(start, week_start(lo))
        ws = week_start(lo)
        while ws <= today:
            first, last = max(ws, lo), min(ws + timedelta(days=6), today)
            hit = sum(1 for x in _days(first, last) if is_done(rule, counts, x))
            # The current week is still open: only what's been done counts.
            open_week = ws == week_start(now)
            need = min(n, hit) if open_week else min(n, (last - first).days + 1)
            done += min(hit, need)
            due += need
            ws += timedelta(days=7)
    else:
        for d in _days(lo, today):
            if not scheduled_on(rule, d):
                continue
            hit = is_done(rule, counts, d)
            if d == now and not hit:
                continue
            due += 1
            done += hit
    return done / due if due else None


def on_today_list(rule: RuleLike, counts: Counts, today: date) -> bool:
    """Whether the habit belongs on today's list: scheduled today, or a weekly habit whose
    quota for this week wasn't met before today."""
    if rule.schedule == HabitSchedule.weekly:
        met_before = week_done(rule, counts, today, today - timedelta(days=1))  # 0 on Mondays
        return met_before < _weekly_n(rule) or is_done(rule, counts, today)
    return scheduled_on(rule, today)
