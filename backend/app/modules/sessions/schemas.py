import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.core.time import ensure_aware
from app.modules.goals.schemas import GoalRef
from app.modules.sessions.models import FocusMode
from app.modules.tasks.schemas import TaskRef, TopicLink
from app.shared.enums import EventKind, Flexibility, SessionStatus, TaskStatus
from app.shared.schemas import Schema


def _aware(v: datetime | None) -> datetime | None:
    return ensure_aware(v) if v is not None else None


class ScheduleIn(Schema):
    start_at: datetime
    end_at: datetime
    flexibility: Flexibility = Flexibility.flexible
    notes: str | None = None

    @field_validator("start_at", "end_at")
    @classmethod
    def _aware_times(cls, v: datetime) -> datetime:
        return ensure_aware(v)

    @model_validator(mode="after")
    def _order(self) -> "ScheduleIn":
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class LogIn(Schema):
    actual_start_at: datetime | None = None
    actual_end_at: datetime | None = None
    actual_minutes: int | None = Field(default=None, ge=0, le=24 * 60)
    status: Literal[SessionStatus.completed, SessionStatus.partial] = SessionStatus.completed
    notes: str | None = None

    @field_validator("actual_start_at", "actual_end_at")
    @classmethod
    def _aware_times(cls, v: datetime | None) -> datetime | None:
        return _aware(v)

    @model_validator(mode="after")
    def _enough(self) -> "LogIn":
        if self.actual_minutes is None and (
            self.actual_start_at is None or self.actual_end_at is None
        ):
            raise ValueError("give actual_minutes, or both actual_start_at and actual_end_at")
        if (
            self.actual_start_at
            and self.actual_end_at
            and self.actual_end_at <= self.actual_start_at
        ):
            raise ValueError("actual_end_at must be after actual_start_at")
        return self


class SessionPatch(Schema):
    status: SessionStatus | None = None
    actual_start_at: datetime | None = None
    actual_end_at: datetime | None = None
    actual_minutes: int | None = Field(default=None, ge=0, le=24 * 60)
    notes: str | None = None

    @field_validator("actual_start_at", "actual_end_at")
    @classmethod
    def _aware_times(cls, v: datetime | None) -> datetime | None:
        return _aware(v)


class SessionOut(Schema):
    id: uuid.UUID
    task_id: uuid.UUID | None
    topic_id: uuid.UUID | None = None
    calendar_event_id: uuid.UUID | None
    status: SessionStatus
    planned_start_at: datetime | None = None
    planned_end_at: datetime | None = None
    actual_start_at: datetime | None
    actual_end_at: datetime | None
    actual_minutes: int | None
    notes: str | None
    created_at: datetime
    needs_review: bool = False
    task: TaskRef | None = None
    goal: GoalRef | None = None
    # The session's own topic (ad-hoc study) or its task's topic.
    topic: TopicLink | None = None
    # Focus timer and reflection (Phase 3)
    mode: FocusMode | None = None
    target_minutes: int | None = None
    paused_at: datetime | None = None
    paused_seconds: int = 0
    interval_started_at: datetime | None = None
    cycles: int = 0
    focus_rating: int | None = None
    distractions: int | None = None
    distraction_notes: str | None = None
    difficulty: int | None = None
    productivity: int | None = None
    work_done: str | None = None


FeedType = Literal["event", "work_block", "due"]


class FeedItem(Schema):
    """One item in the unified calendar feed. `virtual` items (task due dates) are not
    calendar events and cannot be moved on the calendar (invariant 3)."""

    id: str
    type: FeedType
    virtual: bool = False
    title: str
    all_day: bool
    start_at: datetime | None = None
    end_at: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    # Event fields
    event_id: uuid.UUID | None = None
    kind: EventKind | None = None
    series_id: uuid.UUID | None = None
    occurrence_start: datetime | None = None
    is_recurring: bool = False
    is_exception: bool = False
    flexibility: Flexibility | None = None
    busy: bool = False
    color: str | None = None
    area_id: uuid.UUID | None = None
    location: str | None = None
    synced_with: str | None = None
    sync_pending: bool = False
    # Work block / due fields
    session_id: uuid.UUID | None = None
    session_status: SessionStatus | None = None
    needs_review: bool = False
    task_id: uuid.UUID | None = None
    task_status: TaskStatus | None = None
    goal: GoalRef | None = None
    overdue: bool = False


# --- focus timer (Phase 3) -------------------------------------------------------------


class FocusStart(Schema):
    """Start the timer: on a planned session, on a task (adopting its planned block if one
    is running now) or on nothing (an ad-hoc focus session)."""

    session_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    # Ad-hoc study of a topic, without a task. With a task, the topic comes from the task.
    topic_id: uuid.UUID | None = None
    mode: FocusMode = FocusMode.pomodoro
    # Countdown length; for pomodoro the work-interval length (defaults to your settings).
    target_minutes: int | None = Field(default=None, ge=1, le=12 * 60)
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _one_target(self) -> "FocusStart":
        if self.session_id and self.task_id:
            raise ValueError("give session_id or task_id, not both")
        if self.topic_id and (self.session_id or self.task_id):
            raise ValueError("topic_id is only for a session without a task")
        if self.mode == FocusMode.countdown and self.target_minutes is None:
            raise ValueError("a countdown needs target_minutes")
        return self


class FocusStop(Schema):
    """Stop the timer and reflect. Focused time excludes pauses (and pomodoro breaks)."""

    status: Literal[SessionStatus.completed, SessionStatus.partial] = SessionStatus.completed
    focus_rating: int | None = Field(default=None, ge=1, le=10)
    distractions: int | None = Field(default=None, ge=0, le=500)
    distraction_notes: str | None = Field(default=None, max_length=2000)
    difficulty: int | None = Field(default=None, ge=1, le=5)
    productivity: int | None = Field(default=None, ge=1, le=5)
    work_done: str | None = Field(default=None, max_length=4000)
    notes: str | None = Field(default=None, max_length=4000)


class FocusSummary(Schema):
    """Focused minutes from finished sessions (the running one is added by the client)."""

    today_minutes: int
    week_minutes: int
    daily_target_minutes: int | None
    weekly_target_minutes: int | None
    sessions_today: int
    avg_focus_rating_7d: float | None


# --- focus analytics (P3.5) ------------------------------------------------------------


class HeatCell(Schema):
    """Focus in one local weekday (0 = Monday) by hour cell of the window."""

    weekday: int
    hour: int
    minutes: int
    sessions: int
    # Minutes-weighted focus rating of the rated sessions in this cell.
    avg_rating: float | None
    rated_minutes: int


class FocusWeek(Schema):
    week_start: date
    planned_minutes: int
    actual_minutes: int
    # Work blocks that have ended and been resolved, and how many of them were kept.
    blocks_resolved: int
    blocks_kept: int


class AttentionSlice(Schema):
    goal: GoalRef | None  # None: sessions with no goal (ad-hoc, or a task without one)
    minutes: int


class FocusAnalytics(Schema):
    start: date
    end: date
    weeks: int
    total_minutes: int
    sessions: int
    avg_rating: float | None
    best_hour: int | None
    heatmap: list[HeatCell]
    weekly: list[FocusWeek]
    by_goal: list[AttentionSlice]
