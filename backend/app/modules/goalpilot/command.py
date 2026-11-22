"""Pure code: turn the model's reading of a scheduling command (`LlmCommand`) into a planner
request. Unknown keys, dates outside the planning range, bad times and out-of-range numbers
are dropped or clamped, with a note for each, so a slightly-off answer still yields a usable,
validated request, and a wrong one yields nothing rather than a bad change."""

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, time, timedelta

from pydantic import ValidationError

from app.modules.goalpilot.schemas import CommandIntent, LlmChange, LlmChangeKind, LlmCommand
from app.modules.planner.schemas import (
    AddTime,
    ChangeRequest,
    ExtraWork,
    FinishEarlier,
    KeepFree,
    LimitLoad,
    MoveSessions,
    ScheduleChange,
    WhatIfRequest,
)

MAX_DAYS = 28
_TIME = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*$")


@dataclass
class Keys:
    """Short keys shown to the model → real ids. Never sent to the model the other way."""

    goals: dict[str, uuid.UUID] = field(default_factory=dict)
    tasks: dict[str, uuid.UUID] = field(default_factory=dict)
    sessions: dict[str, uuid.UUID] = field(default_factory=dict)


@dataclass
class Normalized:
    request: ChangeRequest | WhatIfRequest | None
    notes: list[str]


def _clamp(v: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, v))


def parse_time(v: str | None) -> time | None:
    if not v:
        return None
    m = _TIME.match(v)
    if not m:
        raise ValueError(v)
    h, mi = int(m.group(1)), int(m.group(2))
    if h == 24 and mi == 0:
        return time(23, 59)
    return time(h, mi)


def normalize_command(
    cmd: LlmCommand, keys: Keys, today: date, days: int, title: str
) -> Normalized:
    notes: list[str] = []
    if cmd.note:
        notes.append(cmd.note.strip())
    last = today + timedelta(days=MAX_DAYS - 1)

    def in_range(ds: list[date]) -> list[date]:
        ok = sorted({d for d in ds if today <= d <= last})
        if len(ok) < len(set(ds)):
            notes.append(f"Ignored dates outside today … {last.isoformat()}.")
        return ok

    if cmd.intent == CommandIntent.what_if:
        w = cmd.what_if
        if w is None:
            return Normalized(WhatIfRequest(days=days), notes)
        goal_ids = [keys.goals[k] for k in w.goal_keys if k in keys.goals]
        if len(goal_ids) < len(w.goal_keys):
            notes.append("Some goals in the question weren't recognised.")
        extra = [
            ExtraWork(
                label=e.label.strip()[:120] or "Extra work",
                minutes_per_week=_clamp(e.minutes_per_week, 15, 3600),
            )
            for e in w.extra_work[:5]
            if e.minutes_per_week > 0
        ]
        return Normalized(
            WhatIfRequest(
                days=days,
                goal_ids=goal_ids or None,
                days_off=in_range(w.days_off),
                extra_work=extra,
                finish_earlier_days=_clamp(w.finish_earlier_days or 0, 0, 90),
            ),
            notes,
        )

    if cmd.intent != CommandIntent.change:
        return Normalized(None, notes)

    changes: list[ScheduleChange] = []
    for c in cmd.changes[:10]:
        try:
            change = _change(c, keys, in_range, notes)
        except (ValidationError, ValueError):
            notes.append(f"Couldn't use one {c.kind.value.replace('_', ' ')} change.")
            continue
        if change is not None:
            changes.append(change)
    if not changes:
        return Normalized(None, notes)
    return Normalized(ChangeRequest(changes=changes, days=days, title=title[:200]), notes)


def _change(
    c: LlmChange,
    keys: Keys,
    in_range: Callable[[list[date]], list[date]],
    notes: list[str],
) -> ScheduleChange | None:
    start, end = parse_time(c.start_time), parse_time(c.end_time)
    if start and end and end <= start:
        notes.append("Ignored a time range that ends before it starts.")
        start = end = None
    times = {"start_time": start, "end_time": end}
    goal = keys.goals.get(c.goal_key) if c.goal_key else None

    if c.kind == LlmChangeKind.keep_free:
        dates = in_range(c.dates)
        return KeepFree(dates=dates, **times) if dates else None

    if c.kind == LlmChangeKind.move_sessions:
        sessions = [keys.sessions[k] for k in c.session_keys if k in keys.sessions]
        dates = in_range(c.dates)
        if not sessions:
            notes.append("Couldn't tell which session to move.")
            return None
        if not dates:
            notes.append("Couldn't tell where to move it.")
            return None
        return MoveSessions(session_ids=sessions[:20], to_date=dates[0], **times)

    if c.kind == LlmChangeKind.add_time:
        tasks = [keys.tasks[k] for k in c.task_keys if k in keys.tasks]
        dates = in_range(c.dates)
        if goal is None and not tasks:
            notes.append("Couldn't tell which goal or task to add time for.")
            return None
        if not dates or not c.minutes_per_day:
            return None
        return AddTime(
            goal_id=None if tasks else goal,
            task_ids=tasks or None,
            minutes_per_day=_clamp(c.minutes_per_day, 15, 720),
            dates=dates,
            **times,
        )

    if goal is None:
        notes.append("Couldn't tell which goal the change is about.")
        return None

    if c.kind == LlmChangeKind.limit_load:
        dates = in_range(c.dates)
        if not dates:
            return None
        return LimitLoad(
            goal_id=goal,
            max_minutes_per_day=_clamp(c.minutes_per_day or 0, 0, 720),
            dates=dates,
        )

    # finish_earlier
    if not c.days:
        return None
    return FinishEarlier(goal_id=goal, days=_clamp(c.days, 1, 90))
