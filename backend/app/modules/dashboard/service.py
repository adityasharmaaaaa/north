"""Read-only "today" model, computed in the user's timezone. Owns no data."""

import uuid
from datetime import timedelta

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds, local_today, utcnow
from app.modules.calendar import service as calendar
from app.modules.dashboard.schemas import (
    WIDGET_IDS,
    DayProgress,
    Layout,
    TodayOut,
    Widget,
    default_layout,
)
from app.modules.finance import service as finance
from app.modules.fitness import service as fitness
from app.modules.goals import service as goals
from app.modules.habits import service as habits
from app.modules.journal import service as journal
from app.modules.learning import analytics as learning_analytics
from app.modules.learning import review
from app.modules.notes import service as notes
from app.modules.planner import service as planner
from app.modules.projects import service as projects
from app.modules.sessions import service as sessions
from app.modules.tasks import service as tasks
from app.modules.users import service as users
from app.shared.enums import GoalStatus, Priority, ProjectStatus, TaskStatus

_PRIORITY_RANK = {p: i for i, p in enumerate(Priority)}


async def get_layout(db: AsyncSession, user_id: uuid.UUID) -> Layout:
    raw = await users.get_dashboard_layout(db, user_id)
    if not raw:
        return default_layout()
    try:
        layout = Layout.model_validate(raw)
    except ValidationError:
        return default_layout()
    # Widgets added in later releases show up at the end, visible.
    known = {w.id for w in layout.widgets}
    layout.widgets += [Widget(id=w) for w in WIDGET_IDS if w not in known]
    return layout


async def set_layout(db: AsyncSession, user_id: uuid.UUID, layout: Layout) -> Layout:
    await users.set_dashboard_layout(db, user_id, layout.model_dump())
    return await get_layout(db, user_id)


async def today(db: AsyncSession, user: users.User) -> TodayOut:
    now = utcnow()
    day = local_today(user.timezone, now)
    start, end = day_bounds(day, user.timezone)
    # First: it creates Revise tasks coming due, which then show up in the lists below.
    review_summary = await review.summary(db, user)

    agenda = await sessions.feed(db, user, start, end)
    agenda.sort(key=lambda i: (not i.all_day, i.start_at or start))

    # Daily progress: tasks due today or with a work block today.
    due_today = await tasks.due_between(db, user.id, start, end)
    scheduled_ids = {i.task_id for i in agenda if i.type == "work_block" and i.task_id}
    scheduled = await tasks.get_tasks(db, user.id, scheduled_ids)
    today_tasks = {t.id: t for t in [*due_today, *scheduled.values()]}
    counted = [t for t in today_tasks.values() if t.status != TaskStatus.archived]

    overdue = await tasks.decorate(db, user, await tasks.overdue_tasks(db, user, limit=20))
    upcoming, _ = await tasks.list_tasks(
        db,
        user,
        due_from=day,
        due_to=day + timedelta(days=7),
        overdue=False,
        order="due",
        limit=20,
    )

    free = await calendar.free_time(db, user, max(now, start), end) if now < end else []
    planned = sum(
        int(((i.end_at - i.start_at).total_seconds()) // 60)
        for i in agenda
        if i.type == "work_block" and i.start_at and i.end_at
    )
    active = await goals.list_goals(db, user, status=[GoalStatus.active])
    active.sort(key=lambda g: (_PRIORITY_RANK[g.priority], g.target_date or day.max))

    return TodayOut(
        date=day,
        timezone=user.timezone,
        now=now,
        display_name=user.display_name,
        progress=DayProgress(
            completed=sum(1 for t in counted if t.status == TaskStatus.completed),
            total=len(counted),
        ),
        agenda=agenda,
        overdue=overdue,
        upcoming=upcoming,
        free_minutes_left=sum(s.minutes for s in free),
        planned_minutes=planned,
        focused_minutes=await sessions.focused_minutes(db, user.id, start, end),
        daily_focus_target_minutes=(
            await users.get_settings(db, user.id)
        ).daily_focus_target_minutes,
        learning_week_minutes=await learning_analytics.week_minutes(db, user),
        active_goals=active,
        needs_review=await sessions.list_sessions(db, user, review_only=True, limit=50),
        pending_plan=await planner.pending_plan(db, user.id),
        review=review_summary,
        habits=await habits.today(db, user),
        fitness=await fitness.today(db, user),
        finance=await finance.today(db, user),
        projects=await projects.list_projects(db, user, status=[ProjectStatus.active]),
        journal=await journal.today(db, user),
        recent_notes=await notes.recent_notes(db, user, limit=4),
        layout=await get_layout(db, user.id),
    )
