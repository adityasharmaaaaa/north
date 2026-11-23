import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel

Series = Literal["deep_work", "tasks_done", "sleep", "mood", "energy", "workout", "spending"]


class WeekRow(BaseModel):
    week_start: date
    deep_work_minutes: int
    tasks_done: int
    sleep_minutes_avg: float | None
    mood_avg: float | None
    energy_avg: float | None
    workouts: int
    spend_paise: int


class AreaRow(BaseModel):
    area_id: uuid.UUID | None
    name: str
    minutes: int
    active_goals: int
    progress_avg: float | None


class GoalPace(BaseModel):
    id: uuid.UUID
    title: str
    progress: float
    expected_progress: float | None
    target_date: date | None
    forecast_date: date | None
    # Forecast minus target, in days (positive = late).
    days_late: int | None
    tasks_done: int
    tasks_per_week: float


class ReliabilityCell(BaseModel):
    weekday: int
    hour: int
    planned: int
    kept: int


class Relationship(BaseModel):
    x: Series
    y: Series
    # y is measured this many days after x.
    lag_days: int
    rho: float
    days: int
    strength: Literal["weak", "moderate", "strong"]


class AnalyticsOut(BaseModel):
    weeks: list[WeekRow]
    areas: list[AreaRow]
    goals: list[GoalPace]
    reliability: list[ReliabilityCell]
    kept_rate: float | None
    relationships: list[Relationship]
    # How many days had any tracked data; relationships need MIN_DAYS paired days.
    days_with_data: int
    min_days: int
