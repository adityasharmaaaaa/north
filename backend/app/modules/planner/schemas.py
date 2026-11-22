import uuid
from datetime import date, datetime, time
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from app.modules.goals.schemas import GoalRef
from app.modules.planner.models import ItemAction, ProposalStatus
from app.modules.tasks.schemas import TaskRef
from app.shared.schemas import Schema


class PlanRequest(Schema):
    """Ask the scheduler for a plan. Nothing is written to the calendar until approval."""

    days: int = Field(default=7, ge=1, le=28)
    goal_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    task_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    # Past planned sessions that were never reviewed: mark them missed and re-plan their time.
    include_missed: bool = True
    max_block_minutes: int = Field(default=90, ge=30, le=240)
    min_block_minutes: int = Field(default=30, ge=15, le=120)


class Warning_(Schema):
    kind: str
    message: str
    task_id: uuid.UUID | None = None


class ProposalItemOut(Schema):
    id: uuid.UUID
    position: int
    action: ItemAction
    task_id: uuid.UUID | None
    session_id: uuid.UUID | None
    start_at: datetime | None
    end_at: datetime | None
    from_start_at: datetime | None = None
    from_end_at: datetime | None = None
    reason: str
    accepted: bool
    created_session_id: uuid.UUID | None
    task: TaskRef | None = None
    goal: GoalRef | None = None


class ProposalOut(Schema):
    id: uuid.UUID
    status: ProposalStatus
    title: str
    request: dict[str, Any]
    window_start: datetime
    window_end: datetime
    warnings: list[Warning_]
    created_at: datetime
    decided_at: datetime | None
    items: list[ProposalItemOut] = []
    total_minutes: int = 0


class ProposalSummary(Schema):
    id: uuid.UUID
    status: ProposalStatus
    title: str
    created_at: datetime
    decided_at: datetime | None
    item_count: int
    total_minutes: int


class ItemsPatch(Schema):
    """Untick (or re-tick) items before approving."""

    accepted: dict[uuid.UUID, bool]


# --- schedule changes (P2.3) -----------------------------------------------------------
# Structured edits that the planner turns into a normal proposal. They come from the UI or
# from GoalPilot's reading of a natural-language command; either way the validators and the
# engine decide what actually goes on the calendar.


class _Times(Schema):
    """An optional time-of-day range (local time) applied to each listed date."""

    start_time: time | None = None
    end_time: time | None = None

    @model_validator(mode="after")
    def _order(self) -> "_Times":
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class KeepFree(_Times):
    """Keep these days (or part of them) free: nothing new goes there, and planned sessions
    already there are moved elsewhere."""

    kind: Literal["keep_free"] = "keep_free"
    dates: list[date] = Field(min_length=1, max_length=28)


class MoveSessions(_Times):
    """Move specific planned sessions to another day (and optionally time range)."""

    kind: Literal["move_sessions"] = "move_sessions"
    session_ids: list[uuid.UUID] = Field(min_length=1, max_length=20)
    to_date: date


class AddTime(_Times):
    """Give a goal (or some tasks) `minutes_per_day` on each listed date."""

    kind: Literal["add_time"] = "add_time"
    goal_id: uuid.UUID | None = None
    task_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    minutes_per_day: int = Field(ge=15, le=720)
    dates: list[date] = Field(min_length=1, max_length=28)

    @model_validator(mode="after")
    def _target(self) -> "AddTime":
        if not self.goal_id and not self.task_ids:
            raise ValueError("give goal_id or task_ids")
        return self


class LimitLoad(Schema):
    """At most `max_minutes_per_day` of a goal's work on the listed dates; the excess is
    moved to other days."""

    kind: Literal["limit_load"] = "limit_load"
    goal_id: uuid.UUID
    max_minutes_per_day: int = Field(ge=0, le=720)
    dates: list[date] = Field(min_length=1, max_length=28)


class FinishEarlier(Schema):
    """Aim to finish a goal `days` earlier than its target date (or its tasks' deadlines)."""

    kind: Literal["finish_earlier"] = "finish_earlier"
    goal_id: uuid.UUID
    days: int = Field(ge=1, le=90)


ScheduleChange = Annotated[
    KeepFree | MoveSessions | AddTime | LimitLoad | FinishEarlier, Field(discriminator="kind")
]


class ChangeRequest(Schema):
    changes: list[ScheduleChange] = Field(min_length=1, max_length=10)
    days: int = Field(default=14, ge=1, le=28)
    title: str | None = Field(default=None, max_length=200)


# --- what-if (P2.3) --------------------------------------------------------------------


class ExtraWork(Schema):
    label: str = Field(min_length=1, max_length=120)
    minutes_per_week: int = Field(ge=15, le=60 * 60)


class WhatIfRequest(Schema):
    """A hypothetical: run the planner with these changes and compare with today's reality.
    Nothing is stored."""

    days: int = Field(default=14, ge=1, le=28)
    goal_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)
    days_off: list[date] = Field(default_factory=list, max_length=28)
    extra_work: list[ExtraWork] = Field(default_factory=list, max_length=5)
    finish_earlier_days: int = Field(default=0, ge=0, le=90)


class GoalOutlook(Schema):
    goal: GoalRef
    target_date: date | None
    remaining_minutes: int
    placed_minutes: int
    unplaced_minutes: int
    # When its last block (new or already planned) ends; None when nothing is left.
    finish_at: datetime | None
    # True/False against the (possibly shifted) target date; None without one.
    on_track: bool | None
    late_tasks: int


class ExtraOutlook(Schema):
    label: str
    requested_minutes: int
    placed_minutes: int


class Outlook(Schema):
    placed_minutes: int
    unplaced_minutes: int
    free_minutes: int
    goals: list[GoalOutlook]
    extra: list[ExtraOutlook] = []


class GoalTime(Schema):
    goal: GoalRef
    logged_minutes: int  # last 28 days
    planned_minutes: int  # upcoming, in the window


class WhatIfOut(Schema):
    window_start: datetime
    window_end: datetime
    baseline: Outlook
    scenario: Outlook | None
    # Extra free time per week the scenario would need for everything to fit.
    additional_minutes_needed: int
    time_by_goal: list[GoalTime]


# --- background re-planning (P2.4) -----------------------------------------------------


class ReplanCheckOut(Schema):
    """Result of a re-planning check: what was found, and the proposal it prepared (if any).
    `skipped` says why no proposal was made: `nothing_to_do`, `already_proposed` (the same
    problems were proposed before) or `user_reviewing` (a plan you asked for is pending)."""

    missed: int
    conflicts: int
    proposal_id: uuid.UUID | None = None
    skipped: Literal["nothing_to_do", "already_proposed", "user_reviewing"] | None = None


class PendingPlan(Schema):
    """The proposal waiting for review, for the dashboard badge."""

    id: uuid.UUID
    title: str
    automatic: bool
    item_count: int
    created_at: datetime
