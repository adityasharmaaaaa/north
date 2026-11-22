import uuid
from datetime import date, datetime
from typing import Self

from pydantic import Field, field_validator, model_validator

from app.modules.goals.schemas import GoalRef
from app.modules.habits.models import HabitSchedule
from app.shared.schemas import Schema

# How far back a past day can still be ticked or corrected.
EDIT_WINDOW_DAYS = 7


def _clean_weekdays(v: list[int] | None) -> list[int] | None:
    if v is None:
        return None
    if any(d < 0 or d > 6 for d in v):
        raise ValueError("weekdays are 0 (Monday) to 6 (Sunday)")
    return sorted(set(v)) or None


class _ScheduleFields(Schema):
    schedule: HabitSchedule | None = None
    times_per_week: int | None = Field(default=None, ge=1, le=7)
    weekdays: list[int] | None = Field(default=None, max_length=7)

    @field_validator("weekdays")
    @classmethod
    def _weekdays(cls, v: list[int] | None) -> list[int] | None:
        return _clean_weekdays(v)


class HabitCreate(_ScheduleFields):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    area_id: uuid.UUID | None = None
    goal_id: uuid.UUID | None = None
    schedule: HabitSchedule = HabitSchedule.daily
    target_count: int = Field(default=1, ge=1, le=100)

    @model_validator(mode="after")
    def _schedule_shape(self) -> Self:
        if self.schedule == HabitSchedule.weekly and self.times_per_week is None:
            raise ValueError("a weekly habit needs times_per_week")
        if self.schedule == HabitSchedule.weekdays and not self.weekdays:
            raise ValueError("a weekday habit needs at least one weekday")
        return self


class HabitPatch(_ScheduleFields):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    area_id: uuid.UUID | None = None
    goal_id: uuid.UUID | None = None
    target_count: int | None = Field(default=None, ge=1, le=100)
    archived: bool | None = None


class HabitMove(Schema):
    after_id: uuid.UUID | None = None
    before_id: uuid.UUID | None = None


class LogSet(Schema):
    """Set the count for one day; 0 clears it."""

    count: int = Field(ge=0, le=1000)


class HabitDay(Schema):
    day: date
    count: int


class HabitOut(Schema):
    id: uuid.UUID
    name: str
    description: str | None
    area_id: uuid.UUID | None
    goal_id: uuid.UUID | None
    goal: GoalRef | None = None
    schedule: HabitSchedule
    times_per_week: int | None
    weekdays: list[int] | None
    target_count: int
    archived_at: datetime | None
    created_at: datetime
    # Computed in the user's timezone, never stored.
    start_date: date
    today_count: int = 0
    done_today: bool = False
    on_today_list: bool = False
    # Done days so far this Mon-Sun week (useful for weekly habits).
    week_done: int = 0
    streak: int = 0
    adherence_30: float | None = None
    adherence_90: float | None = None
    # Days with a count in the requested window, oldest first.
    days: list[HabitDay] = []


class HabitsToday(Schema):
    """The dashboard's "Habits today": habits on today's list and how many are done."""

    date: date
    habits: list[HabitOut]
    done: int
    total: int
