import uuid
from datetime import datetime, time
from typing import Any

from pydantic import EmailStr, Field, field_validator, model_validator

from app.core.time import is_valid_timezone
from app.shared.enums import AvailabilityPurpose, Theme
from app.shared.schemas import Schema


class UserOut(Schema):
    id: uuid.UUID
    email: EmailStr
    display_name: str
    timezone: str
    created_at: datetime


class ProfilePatch(Schema):
    display_name: str | None = Field(default=None, max_length=120)
    timezone: str | None = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if v is not None and not is_valid_timezone(v):
            raise ValueError("Unknown IANA timezone")
        return v


class SettingsOut(Schema):
    theme: Theme
    week_starts_on: int
    default_task_minutes: int
    daily_work_limit_minutes: int | None
    weekly_work_limit_minutes: int | None
    min_break_minutes: int
    buffer_minutes: int
    daily_focus_target_minutes: int | None
    weekly_focus_target_minutes: int | None
    pomodoro_work_minutes: int
    pomodoro_short_break_minutes: int
    pomodoro_long_break_minutes: int
    pomodoro_long_break_every: int


class SettingsPatch(Schema):
    theme: Theme | None = None
    week_starts_on: int | None = Field(default=None, ge=0, le=6)
    default_task_minutes: int | None = Field(default=None, gt=0, le=24 * 60)
    daily_work_limit_minutes: int | None = Field(default=None, gt=0, le=24 * 60)
    weekly_work_limit_minutes: int | None = Field(default=None, gt=0, le=7 * 24 * 60)
    min_break_minutes: int | None = Field(default=None, ge=0, le=240)
    buffer_minutes: int | None = Field(default=None, ge=0, le=240)
    daily_focus_target_minutes: int | None = Field(default=None, gt=0, le=24 * 60)
    weekly_focus_target_minutes: int | None = Field(default=None, gt=0, le=7 * 24 * 60)
    pomodoro_work_minutes: int | None = Field(default=None, ge=5, le=180)
    pomodoro_short_break_minutes: int | None = Field(default=None, ge=1, le=60)
    pomodoro_long_break_minutes: int | None = Field(default=None, ge=1, le=120)
    pomodoro_long_break_every: int | None = Field(default=None, ge=2, le=12)


class AvailabilityWindowIn(Schema):
    weekday: int = Field(ge=0, le=6, description="0 = Monday … 6 = Sunday")
    start_time: time
    end_time: time
    purpose: AvailabilityPurpose = AvailabilityPurpose.general

    @model_validator(mode="after")
    def _order(self) -> "AvailabilityWindowIn":
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class AvailabilityWindowOut(AvailabilityWindowIn):
    id: uuid.UUID


class AvailabilityPut(Schema):
    windows: list[AvailabilityWindowIn] = Field(max_length=100)


class AreaIn(Schema):
    name: str = Field(min_length=1, max_length=80)
    color: str | None = Field(default=None, max_length=32)
    icon: str | None = Field(default=None, max_length=64)
    sort_order: int = 0


class AreaPatch(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    color: str | None = Field(default=None, max_length=32)
    icon: str | None = Field(default=None, max_length=64)
    sort_order: int | None = None
    archived: bool | None = None


class AreaOut(Schema):
    id: uuid.UUID
    name: str
    color: str | None
    icon: str | None
    sort_order: int
    archived_at: datetime | None


class TagIn(Schema):
    name: str = Field(min_length=1, max_length=60)
    color: str | None = Field(default=None, max_length=32)


class TagOut(Schema):
    id: uuid.UUID
    name: str
    color: str | None


class DashboardLayout(Schema):
    widgets: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
