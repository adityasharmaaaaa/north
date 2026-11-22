"""Briefings and reviews (P5.1). Facts are computed by deterministic code; the narrative is
the only AI part, and it only ever points at places to act (never changes anything)."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import Field

from app.modules.insights.models import BriefingKind
from app.shared.enums import Priority
from app.shared.schemas import Schema

PriorityReason = Literal["picked", "overdue", "due_today", "scheduled", "goal_at_risk", "due_soon"]
SuggestionAction = Literal["none", "plan", "what_if", "review_cards", "goal", "journal"]


class FactTask(Schema):
    id: uuid.UUID
    title: str
    priority: Priority
    due_date: date | None = None
    goal_id: uuid.UUID | None = None
    goal: str | None = None
    estimated_minutes: int | None = None
    reason: PriorityReason


class FactGoal(Schema):
    id: uuid.UUID
    title: str
    health: str | None
    progress: float
    expected_progress: float | None = None
    target_date: date | None = None
    forecast_date: date | None = None


class FactEvent(Schema):
    title: str
    type: str
    all_day: bool
    start_at: datetime | None = None
    end_at: datetime | None = None


class NameMinutes(Schema):
    name: str
    minutes: int


class NameAmount(Schema):
    name: str
    paise: int


class HabitFact(Schema):
    name: str
    adherence: float


class DailyFacts(Schema):
    date: date
    # At most five, most important first: picked last night, overdue, due today, scheduled
    # today, then work on goals that are behind.
    priorities: list[FactTask]
    agenda: list[FactEvent]
    # Due in the next 7 days (after today).
    deadlines: list[FactTask]
    overdue: list[FactTask]
    overdue_count: int
    # Active goals at risk or off track, worst first.
    goals_attention: list[FactGoal]
    cards_due: int
    revisions_due: list[str]
    habits_left: list[str]
    payments_due: list[str]
    free_minutes_left: int
    planned_minutes: int
    focused_minutes: int
    focus_target_minutes: int | None
    sessions_to_review: int
    plan_waiting: bool


class PeriodFacts(Schema):
    kind: BriefingKind
    start: date
    end: date  # inclusive
    # The period hasn't ended yet: numbers are "so far".
    in_progress: bool
    tasks_completed: int
    completed_highlights: list[str]
    goals_completed: list[str]
    milestones_completed: list[str]
    focus_minutes: int
    focus_minutes_previous: int
    focus_sessions: int
    avg_focus_rating: float | None
    planned_minutes: int
    blocks_kept: int
    blocks_missed: int
    missed: list[str]
    learning_minutes: int
    learning_by_subject: list[NameMinutes]
    topics_completed: list[str]
    card_reviews: int
    habits: list[HabitFact]
    workouts: int
    workout_target: int | None
    run_km: float
    run_km_target: float | None
    income_paise: int
    expense_paise: int
    top_spending: list[NameAmount]
    journal_entries: int
    avg_mood: float | None
    avg_energy: float | None
    challenges: list[str]
    # Now, not for the period: what is still open.
    overdue: list[FactTask]
    overdue_count: int
    goals: list[FactGoal]


class Suggestion(Schema):
    text: str
    action: SuggestionAction
    goal_id: uuid.UUID | None = None


class Narrative(Schema):
    headline: str
    body: str
    suggestions: list[Suggestion]
    generated_at: datetime
    ai_run_id: uuid.UUID | None = None


class DailyBriefing(Schema):
    facts: DailyFacts
    narrative: Narrative | None
    ai_available: bool


class Review(Schema):
    facts: PeriodFacts
    narrative: Narrative | None
    ai_available: bool
    previous_start: date
    # None while this is the current period.
    next_start: date | None


class ReviewRequest(Schema):
    kind: Literal["weekly", "monthly"]
    start: date | None = Field(
        default=None, description="Any day in the period; default: the latest finished one"
    )


class ReviewListItem(Schema):
    kind: BriefingKind
    start: date
    end: date
    headline: str
    generated_at: datetime
