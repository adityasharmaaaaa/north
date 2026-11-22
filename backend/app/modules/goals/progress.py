"""Deterministic progress, health and forecast rules (PLAN §3.1). Pure functions."""

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal, Protocol

from app.shared.enums import GoalStatus, ProgressMode

HealthStatus = Literal["on_track", "at_risk", "off_track"]

ON_TRACK_SLACK = 0.10
AT_RISK_SLACK = 0.25


@dataclass
class Weights:
    total: float = 0.0
    done: float = 0.0

    @property
    def ratio(self) -> float | None:
        return self.done / self.total if self.total > 0 else None


class GoalLike(Protocol):
    id: uuid.UUID
    parent_goal_id: uuid.UUID | None
    status: GoalStatus
    progress_mode: ProgressMode
    manual_progress: Decimal | None
    metric_start: Decimal | None
    metric_target: Decimal | None
    metric_current: Decimal | None


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def metric_progress(
    start: Decimal | None, target: Decimal | None, current: Decimal | None
) -> float:
    if start is None or target is None or target == start:
        return 0.0
    cur = current if current is not None else start
    return _clamp(float((cur - start) / (target - start)))


def compute_progress(
    goals: list[GoalLike], task_weights: dict[uuid.UUID, Weights]
) -> dict[uuid.UUID, float]:
    """Progress for every goal in `goals` (which must contain the whole tree)."""
    children: dict[uuid.UUID, list[GoalLike]] = {}
    by_id = {g.id: g for g in goals}
    for g in goals:
        if g.parent_goal_id in by_id and g.status != GoalStatus.abandoned:
            children.setdefault(g.parent_goal_id, []).append(g)

    memo: dict[uuid.UUID, float] = {}

    def visit(g: GoalLike, seen: frozenset[uuid.UUID]) -> float:
        if g.id in memo:
            return memo[g.id]
        if g.status == GoalStatus.completed:
            value = 1.0
        elif g.progress_mode == ProgressMode.manual:
            value = _clamp(float(g.manual_progress or 0))
        elif g.progress_mode == ProgressMode.metric:
            value = metric_progress(g.metric_start, g.metric_target, g.metric_current)
        else:
            parts: list[float] = []
            own = task_weights.get(g.id, Weights()).ratio
            if own is not None:
                parts.append(own)
            kids = [c for c in children.get(g.id, []) if c.id not in seen]
            if kids:
                parts.append(sum(visit(c, seen | {g.id}) for c in kids) / len(kids))
            value = sum(parts) / len(parts) if parts else 0.0
        memo[g.id] = value
        return value

    return {g.id: visit(g, frozenset()) for g in goals}


@dataclass
class Health:
    status: HealthStatus
    expected: float


def compute_health(
    progress: float,
    start_date: date,
    target_date: date | None,
    today: date,
    status: GoalStatus,
) -> Health | None:
    """Naive linear heuristic: compare progress with elapsed share of [start, target]."""
    if target_date is None or status in (GoalStatus.completed, GoalStatus.abandoned):
        return None
    total = (target_date - start_date).days
    elapsed = (today - start_date).days
    expected = 1.0 if total <= 0 else _clamp(elapsed / total)
    if today > target_date and progress < 1.0:
        return Health("off_track", expected)
    gap = expected - progress
    if gap <= ON_TRACK_SLACK + 1e-9:
        return Health("on_track", expected)
    if gap <= AT_RISK_SLACK + 1e-9:
        return Health("at_risk", expected)
    return Health("off_track", expected)


HABIT_ON_TRACK = 0.80
HABIT_AT_RISK = 0.60
_HEALTH_RANK: dict[HealthStatus, int] = {"on_track": 0, "at_risk": 1, "off_track": 2}


def habit_health(adherence: float) -> HealthStatus:
    if adherence >= HABIT_ON_TRACK - 1e-9:
        return "on_track"
    if adherence >= HABIT_AT_RISK - 1e-9:
        return "at_risk"
    return "off_track"


def combine_health(
    timeline: HealthStatus | None, habit_adherence: float | None, status: GoalStatus
) -> HealthStatus | None:
    """A goal's health is the worse of its timeline health and its linked habits' health
    (30-day adherence). Habits alone give a goal without a target date a health."""
    if status in (GoalStatus.completed, GoalStatus.abandoned) or habit_adherence is None:
        return timeline
    habits = habit_health(habit_adherence)
    if timeline is None:
        return habits
    return max(timeline, habits, key=_HEALTH_RANK.__getitem__)


def worse_health(a: HealthStatus | None, b: HealthStatus | None) -> HealthStatus | None:
    if a is None or b is None:
        return a or b
    return max(a, b, key=_HEALTH_RANK.__getitem__)


def forecast_completion(progress: float, start_date: date, today: date) -> date | None:
    """Linear extrapolation of the progress rate so far. None until there is a rate."""
    elapsed = (today - start_date).days
    if progress <= 0 or progress >= 1 or elapsed <= 0:
        return None
    return start_date + timedelta(days=round(elapsed / progress))
