from datetime import date, datetime
from typing import Literal

from pydantic import Field, field_validator

from app.modules.finance.schemas import FinanceToday
from app.modules.fitness.schemas import FitnessToday
from app.modules.goals.schemas import GoalOut
from app.modules.habits.schemas import HabitsToday
from app.modules.journal.schemas import JournalToday
from app.modules.learning.schemas import ReviewSummary
from app.modules.notes.schemas import NoteOut
from app.modules.planner.schemas import PendingPlan
from app.modules.projects.schemas import ProjectOut
from app.modules.sessions.schemas import FeedItem, SessionOut
from app.modules.tasks.schemas import TaskOut
from app.shared.schemas import Schema

WidgetId = Literal[
    "briefing",
    "progress",
    "agenda",
    "overdue",
    "upcoming",
    "free_time",
    "focus",
    "learning",
    "goals",
    "needs_review",
    "review",
    "habits",
    "projects",
    "journal",
    "notes",
    "fitness",
    "finance",
]
WIDGET_IDS: list[WidgetId] = [
    "briefing",
    "progress",
    "agenda",
    "needs_review",
    "overdue",
    "upcoming",
    "free_time",
    "focus",
    "learning",
    "habits",
    "fitness",
    "finance",
    "review",
    "goals",
    "projects",
    "journal",
    "notes",
]


class Widget(Schema):
    id: WidgetId
    visible: bool = True


class Layout(Schema):
    widgets: list[Widget] = Field(max_length=len(WIDGET_IDS))

    @field_validator("widgets")
    @classmethod
    def _unique(cls, v: list[Widget]) -> list[Widget]:
        ids = [w.id for w in v]
        if len(ids) != len(set(ids)):
            raise ValueError("each widget may appear once")
        return v


def default_layout() -> Layout:
    return Layout(widgets=[Widget(id=w) for w in WIDGET_IDS])


class DayProgress(Schema):
    completed: int
    total: int


class TodayOut(Schema):
    date: date
    timezone: str
    now: datetime
    display_name: str
    progress: DayProgress
    agenda: list[FeedItem]
    overdue: list[TaskOut]
    upcoming: list[TaskOut]
    free_minutes_left: int
    planned_minutes: int
    focused_minutes: int
    daily_focus_target_minutes: int | None = None
    # Study minutes this week (sessions on a topic), the "Learning hours" stat.
    learning_week_minutes: int = 0
    active_goals: list[GoalOut]
    needs_review: list[SessionOut]
    # A schedule proposal waiting for review (e.g. prepared by background re-planning).
    pending_plan: PendingPlan | None = None
    # Spaced repetition: cards and topic revisions due today, weak concepts.
    review: ReviewSummary
    # Habits on today's list and how many are done ("Habits completed", SPEC §3).
    habits: HabitsToday
    # Today's training, food, water and weekly targets ("Fitness today" widget).
    fitness: FitnessToday
    # Spending this month against budgets, and payments due ("Spending this month").
    finance: FinanceToday
    # Active projects, for the "Active projects" widget.
    projects: list[ProjectOut] = []
    # Today's journal state and the priorities picked last night ("Journal" widget).
    journal: JournalToday
    # Recently edited notes, under the "Quick capture" box.
    recent_notes: list[NoteOut] = []
    layout: Layout
