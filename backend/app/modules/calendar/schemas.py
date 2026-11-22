import uuid
from datetime import date, datetime

from pydantic import Field, field_validator, model_validator

from app.core.time import ensure_aware, is_valid_timezone
from app.shared.enums import AvailabilityPurpose, EventKind, EventSource, Flexibility
from app.shared.schemas import Schema


def _aware(v: datetime | None) -> datetime | None:
    return ensure_aware(v) if v is not None else None


class EventCreate(Schema):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    location: str | None = Field(default=None, max_length=300)
    area_id: uuid.UUID | None = None
    color: str | None = Field(default=None, max_length=32)
    flexibility: Flexibility = Flexibility.fixed
    busy: bool = True
    all_day: bool = False
    start_at: datetime | None = None
    end_at: datetime | None = None
    start_date: date | None = None
    end_date: date | None = Field(default=None, description="Exclusive")
    timezone: str | None = Field(default=None, description="Defaults to the user's timezone")
    recurrence_rule: str | None = Field(default=None, max_length=500)
    source: EventSource = EventSource.user

    @field_validator("start_at", "end_at")
    @classmethod
    def _aware_times(cls, v: datetime | None) -> datetime | None:
        return _aware(v)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if v is not None and not is_valid_timezone(v):
            raise ValueError("Unknown IANA timezone")
        return v

    @model_validator(mode="after")
    def _times(self) -> "EventCreate":
        if self.all_day:
            if self.start_date is None:
                raise ValueError("all-day events need start_date")
            if self.end_date is None:
                self.end_date = date.fromordinal(self.start_date.toordinal() + 1)
            if self.end_date <= self.start_date:
                raise ValueError("end_date must be after start_date")
            self.start_at = self.end_at = None
        else:
            if self.start_at is None or self.end_at is None:
                raise ValueError("timed events need start_at and end_at")
            if self.end_at <= self.start_at:
                raise ValueError("end_at must be after start_at")
            self.start_date = self.end_date = None
        return self


class EventPatch(Schema):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    location: str | None = Field(default=None, max_length=300)
    area_id: uuid.UUID | None = None
    color: str | None = Field(default=None, max_length=32)
    flexibility: Flexibility | None = None
    busy: bool | None = None
    all_day: bool | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    timezone: str | None = None
    recurrence_rule: str | None = Field(default=None, max_length=500)
    # Invariant 6: moving a fixed event must be confirmed explicitly.
    confirm_fixed: bool = False

    @field_validator("start_at", "end_at")
    @classmethod
    def _aware_times(cls, v: datetime | None) -> datetime | None:
        return _aware(v)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if v is not None and not is_valid_timezone(v):
            raise ValueError("Unknown IANA timezone")
        return v


class EventOut(Schema):
    id: uuid.UUID
    kind: EventKind
    title: str | None
    description: str | None
    location: str | None
    area_id: uuid.UUID | None
    color: str | None
    flexibility: Flexibility
    busy: bool
    all_day: bool
    start_at: datetime | None
    end_at: datetime | None
    start_date: date | None
    end_date: date | None
    timezone: str
    recurrence_rule: str | None
    recurrence_until: datetime | None
    recurrence_parent_id: uuid.UUID | None
    original_start_at: datetime | None
    is_cancelled: bool
    source: EventSource
    created_at: datetime
    updated_at: datetime


class FreeSlotOut(Schema):
    start: datetime
    end: datetime
    minutes: int
    purpose: AvailabilityPurpose


class FreeTimeOut(Schema):
    slots: list[FreeSlotOut]
    total_minutes: int
