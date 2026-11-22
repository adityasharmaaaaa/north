"""Pure fact builders: module read models in, briefing facts out. No database, no AI, so
every rule here is unit-tested directly.

- **Periods.** A week starts on the user's `week_starts_on`; a month is the calendar month.
  The default review is the latest *finished* period, except on its last day, when the
  current one is nearly done and is the one worth reviewing.
- **Priorities.** At most five tasks: the ones you picked last night, then overdue, due
  today, scheduled today, and finally the next task of a goal that is behind. Ties go to the
  higher task priority, then the earlier due date."""

from collections.abc import Iterable
from datetime import date, timedelta

from app.core.time import to_local_naive
from app.modules.dashboard.schemas import TodayOut
from app.modules.finance import money
from app.modules.goals.schemas import GoalOut
from app.modules.insights.models import BriefingKind
from app.modules.insights.schemas import (
    DailyFacts,
    FactEvent,
    FactGoal,
    FactTask,
    PriorityReason,
)
from app.modules.sessions.schemas import SessionOut
from app.modules.tasks.schemas import TaskOut
from app.shared.enums import Priority, SessionStatus, TaskStatus

MAX_PRIORITIES = 5
MAX_LIST = 8
_PRIORITY_RANK = {p: i for i, p in enumerate(Priority)}
_REASON_RANK: dict[PriorityReason, int] = {
    "picked": 0,
    "overdue": 1,
    "due_today": 2,
    "scheduled": 3,
    "goal_at_risk": 4,
    "due_soon": 5,
}
HEALTH_RANK = {"off_track": 0, "at_risk": 1}
KEPT = (SessionStatus.completed, SessionStatus.partial)
_MISSED = (SessionStatus.missed, SessionStatus.skipped)


# --- periods -----------------------------------------------------------------------------


def week_start(day: date, week_starts_on: int) -> date:
    return day - timedelta(days=(day.weekday() - week_starts_on) % 7)


def period_bounds(kind: BriefingKind, day: date, week_starts_on: int) -> tuple[date, date]:
    """First and last local day of the week or month containing `day`."""
    if kind == BriefingKind.weekly:
        first = week_start(day, week_starts_on)
        return first, first + timedelta(days=6)
    if kind == BriefingKind.monthly:
        first = money.month_start(day)
        return first, money.add_months(first, 1) - timedelta(days=1)
    return day, day


def default_period(kind: BriefingKind, today: date, week_starts_on: int) -> tuple[date, date]:
    first, last = period_bounds(kind, today, week_starts_on)
    if today == last:
        return first, last
    return period_bounds(kind, first - timedelta(days=1), week_starts_on)


def previous_start(kind: BriefingKind, first: date, week_starts_on: int) -> date:
    return period_bounds(kind, first - timedelta(days=1), week_starts_on)[0]


# --- tasks and goals ---------------------------------------------------------------------


def due_date(task: TaskOut, tz_name: str) -> date | None:
    return to_local_naive(task.due_at, tz_name).date() if task.due_at else None


def fact_task(task: TaskOut, reason: PriorityReason, tz_name: str) -> FactTask:
    return FactTask(
        id=task.id,
        title=task.title,
        priority=task.priority,
        due_date=due_date(task, tz_name),
        goal_id=task.goal_id,
        goal=task.goal.title if task.goal else None,
        estimated_minutes=task.estimated_minutes,
        reason=reason,
    )


def goals_needing_attention(goals: Iterable[GoalOut]) -> list[FactGoal]:
    behind = [g for g in goals if g.health in HEALTH_RANK]
    behind.sort(key=lambda g: (HEALTH_RANK[g.health or ""], g.target_date or date.max))
    return [fact_goal(g) for g in behind]


def fact_goal(g: GoalOut) -> FactGoal:
    return FactGoal(
        id=g.id,
        title=g.title,
        health=g.health,
        progress=round(g.progress, 3),
        expected_progress=(
            round(g.expected_progress, 3) if g.expected_progress is not None else None
        ),
        target_date=g.target_date,
        forecast_date=g.forecast_date,
    )


def rank_priorities(
    *,
    today: date,
    tz_name: str,
    picked: Iterable[TaskOut],
    overdue: Iterable[TaskOut],
    upcoming: Iterable[TaskOut],
    scheduled_task_ids: set[object],
    behind_goal_ids: set[object],
    limit: int = MAX_PRIORITIES,
) -> list[FactTask]:
    """Today's most important tasks, each with the reason it is on the list."""
    best: dict[object, tuple[PriorityReason, TaskOut]] = {}

    def offer(task: TaskOut, reason: PriorityReason) -> None:
        if task.status in (TaskStatus.completed, TaskStatus.archived):
            return
        held = best.get(task.id)
        if held is None or _REASON_RANK[reason] < _REASON_RANK[held[0]]:
            best[task.id] = (reason, task)

    for t in picked:
        offer(t, "picked")
    for t in overdue:
        offer(t, "overdue")
    for t in upcoming:
        due = due_date(t, tz_name)
        if due == today:
            offer(t, "due_today")
        elif t.id in scheduled_task_ids:
            offer(t, "scheduled")
        elif t.goal_id in behind_goal_ids:
            offer(t, "goal_at_risk")
        else:
            offer(t, "due_soon")

    def key(item: tuple[PriorityReason, TaskOut]) -> tuple[int, int, date]:
        reason, task = item
        return (
            _REASON_RANK[reason],
            _PRIORITY_RANK[task.priority],
            due_date(task, tz_name) or date.max,
        )

    ranked = sorted(best.values(), key=key)
    # "Due soon" only pads the list when nothing more pressing fills it.
    return [fact_task(t, r, tz_name) for r, t in ranked[:limit]]


def daily_facts(t: TodayOut) -> DailyFacts:
    tz_name = t.timezone
    goals_behind = goals_needing_attention(t.active_goals)
    behind_ids: set[object] = {g.id for g in goals_behind}
    scheduled: set[object] = {
        i.task_id for i in t.agenda if i.type == "work_block" and i.task_id is not None
    }
    upcoming = [u for u in t.upcoming if (due_date(u, tz_name) or t.date) > t.date]
    return DailyFacts(
        date=t.date,
        priorities=rank_priorities(
            today=t.date,
            tz_name=tz_name,
            picked=t.journal.priorities,
            overdue=t.overdue,
            upcoming=t.upcoming,
            scheduled_task_ids=scheduled,
            behind_goal_ids=behind_ids,
        ),
        agenda=[
            FactEvent(
                title=i.title,
                type=str(i.type),
                all_day=i.all_day,
                start_at=i.start_at,
                end_at=i.end_at,
            )
            for i in t.agenda
            if i.type != "due"
        ],
        deadlines=[fact_task(u, "due_soon", tz_name) for u in upcoming[:MAX_LIST]],
        overdue=[fact_task(o, "overdue", tz_name) for o in t.overdue[:MAX_LIST]],
        overdue_count=len(t.overdue),
        goals_attention=goals_behind[:MAX_LIST],
        cards_due=t.review.cards_due,
        revisions_due=[r.topic.title for r in t.review.revisions_due],
        habits_left=[h.name for h in t.habits.habits if h.on_today_list and not h.done_today],
        payments_due=[r.name for r in t.finance.due if r.state in ("overdue", "due")],
        free_minutes_left=t.free_minutes_left,
        planned_minutes=t.planned_minutes,
        focused_minutes=t.focused_minutes,
        focus_target_minutes=t.daily_focus_target_minutes,
        sessions_to_review=len(t.needs_review),
        plan_waiting=t.pending_plan is not None,
    )


# --- sessions over a period --------------------------------------------------------------


def block_stats(items: Iterable[SessionOut]) -> tuple[int, int, int, list[str]]:
    """(planned minutes, blocks kept, blocks missed, titles of what was missed) for the
    scheduled sessions in a period. Ad-hoc sessions (no block) were never planned."""
    planned = kept = missed = 0
    titles: list[str] = []
    for s in items:
        if s.planned_start_at is None or s.planned_end_at is None:
            continue
        planned += int((s.planned_end_at - s.planned_start_at).total_seconds() // 60)
        if s.status in KEPT:
            kept += 1
        elif s.status in _MISSED:
            missed += 1
            title = s.task.title if s.task else (s.topic.title if s.topic else None)
            if title and title not in titles:
                titles.append(title)
    return planned, kept, missed, titles[:MAX_LIST]


def avg_rating(items: Iterable[SessionOut]) -> float | None:
    """Minutes-weighted focus rating of the rated, finished sessions."""
    total = weight = 0
    for s in items:
        if s.status in KEPT and s.focus_rating is not None and s.actual_minutes:
            total += s.focus_rating * s.actual_minutes
            weight += s.actual_minutes
    return round(total / weight, 1) if weight else None
