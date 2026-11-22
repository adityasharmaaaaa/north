import uuid
from datetime import date, datetime

from pydantic import Field, field_validator

from app.modules.tasks.schemas import TaskOut
from app.shared.enums import TaskKind
from app.shared.schemas import Schema

MAX_PRIORITIES = 3
TEXT_FIELDS = ("accomplished", "learned", "challenges", "grateful", "thoughts")
INSIGHT_DAYS = 90


class JournalIn(Schema):
    """The whole entry for a day (an absolute PUT, like habit logs). An entry with no text,
    mood, energy or priorities is removed."""

    accomplished: str | None = Field(default=None, max_length=10000)
    learned: str | None = Field(default=None, max_length=10000)
    challenges: str | None = Field(default=None, max_length=10000)
    grateful: str | None = Field(default=None, max_length=10000)
    thoughts: str | None = Field(default=None, max_length=20000)
    mood: int | None = Field(default=None, ge=1, le=5)
    energy: int | None = Field(default=None, ge=1, le=5)
    # Tomorrow's priorities, in order: real tasks (Phase 4 decision 4).
    priority_task_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_PRIORITIES)

    @field_validator(*TEXT_FIELDS)
    @classmethod
    def _blank_is_none(cls, v: str | None) -> str | None:
        return v if v and v.strip() else None

    @field_validator("priority_task_ids")
    @classmethod
    def _distinct(cls, v: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(v)) != len(v):
            raise ValueError("each task may be picked once")
        return v


class JournalEntryOut(Schema):
    day: date
    # False until something is saved for the day.
    exists: bool = False
    accomplished: str | None = None
    learned: str | None = None
    challenges: str | None = None
    grateful: str | None = None
    thoughts: str | None = None
    mood: int | None = None
    energy: int | None = None
    # Picked for the next day.
    priorities: list[TaskOut] = []
    updated_at: datetime | None = None


class DoneTask(Schema):
    id: uuid.UUID
    title: str
    kind: TaskKind


class DaySummary(Schema):
    """Read-only facts about the day, from their own tables."""

    tasks_completed: list[DoneTask] = []
    focus_minutes: int = 0
    habits_done: list[str] = []
    # Only known for today (which habits were due on a past day isn't kept).
    habits_total: int | None = None
    # Workouts (by name) and kilometres run that day.
    workouts: list[str] = []
    run_km: float = 0


class JournalDay(Schema):
    entry: JournalEntryOut
    summary: DaySummary
    # Picked the evening before, in that entry.
    todays_priorities: list[TaskOut] = []


class JournalListItem(Schema):
    day: date
    mood: int | None
    energy: int | None
    preview: str
    priority_count: int


class MoodPoint(Schema):
    day: date
    mood: int | None
    energy: int | None


class JournalInsights(Schema):
    # Consecutive days with an entry, ending today (or yesterday, while today is open).
    streak: int
    longest_streak: int
    entries: int
    days: int
    avg_mood_7d: float | None
    avg_energy_7d: float | None
    # Days with an entry in the window, oldest first.
    series: list[MoodPoint]


class JournalToday(Schema):
    """The dashboard's "Journal" widget."""

    date: date
    written: bool
    mood: int | None = None
    streak: int = 0
    # Picked in yesterday's entry.
    priorities: list[TaskOut] = []
