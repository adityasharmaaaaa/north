import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import Field, field_validator

from app.modules.goals.schemas import GoalRef
from app.modules.learning.models import (
    CardSource,
    CardState,
    ResourceKind,
    ResourceStatus,
    SubjectColor,
    TopicStatus,
)
from app.modules.tasks.schemas import TaskRef
from app.shared.schemas import Schema

# locked: a prerequisite is not completed yet; ready: can be studied now; done: completed.
TopicState = Literal["locked", "ready", "done"]


def _clean_url(v: str | None) -> str | None:
    if v is None or not v.strip():
        return None
    v = v.strip()
    if not v.lower().startswith(("http://", "https://")):
        raise ValueError("url must start with http:// or https://")
    return v


# --- subjects --------------------------------------------------------------------------


class SubjectCreate(Schema):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    color: SubjectColor = SubjectColor.amber
    area_id: uuid.UUID | None = None
    goal_id: uuid.UUID | None = None


class SubjectPatch(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    color: SubjectColor | None = None
    area_id: uuid.UUID | None = None
    goal_id: uuid.UUID | None = None
    archived: bool | None = None


class Move(Schema):
    """Place an item between two siblings (both optional: at the start / end)."""

    after_id: uuid.UUID | None = None
    before_id: uuid.UUID | None = None


class TopicCounts(Schema):
    total: int = 0
    not_started: int = 0
    learning: int = 0
    completed: int = 0


class SubjectOut(Schema):
    id: uuid.UUID
    name: str
    description: str | None
    color: SubjectColor
    area_id: uuid.UUID | None
    goal_id: uuid.UUID | None
    position: str
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # Computed, never stored.
    goal: GoalRef | None = None
    topics: TopicCounts = TopicCounts()
    progress: float = 0.0
    avg_confidence: float | None = None
    study_minutes: int = 0
    last_studied_at: datetime | None = None


class SubjectRef(Schema):
    id: uuid.UUID
    name: str
    color: SubjectColor


# --- topics ----------------------------------------------------------------------------


class TopicCreate(Schema):
    title: str = Field(min_length=1, max_length=300)
    parent_topic_id: uuid.UUID | None = None
    status: TopicStatus = TopicStatus.not_started
    confidence: int | None = Field(default=None, ge=1, le=5)
    notes: str | None = Field(default=None, max_length=100_000)


class TopicPatch(Schema):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    status: TopicStatus | None = None
    confidence: int | None = Field(default=None, ge=1, le=5)
    notes: str | None = Field(default=None, max_length=100_000)


class TopicMove(Move):
    """Move within the subject's tree: under `parent_topic_id` (None = top level), between
    the given siblings."""

    parent_topic_id: uuid.UUID | None = None


class PrerequisiteIn(Schema):
    prerequisite_id: uuid.UUID


class TopicRef(Schema):
    id: uuid.UUID
    title: str
    status: TopicStatus
    subject_id: uuid.UUID
    subject_name: str = ""


class TopicOut(Schema):
    id: uuid.UUID
    subject_id: uuid.UUID
    parent_topic_id: uuid.UUID | None
    title: str
    status: TopicStatus
    confidence: int | None
    position: str
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # Computed, never stored.
    state: TopicState = "ready"
    prerequisite_ids: list[uuid.UUID] = []
    study_minutes: int = 0
    last_studied_at: datetime | None = None
    resource_count: int = 0
    has_notes: bool = False


class ResourceCreate(Schema):
    kind: ResourceKind
    title: str = Field(min_length=1, max_length=300)
    url: str | None = Field(default=None, max_length=2000)
    topic_id: uuid.UUID | None = None
    status: ResourceStatus = ResourceStatus.not_started
    progress: int = Field(default=0, ge=0, le=100)
    problems_solved: int = Field(default=0, ge=0, le=100_000)
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return _clean_url(v)


class ResourcePatch(Schema):
    kind: ResourceKind | None = None
    title: str | None = Field(default=None, min_length=1, max_length=300)
    url: str | None = Field(default=None, max_length=2000)
    topic_id: uuid.UUID | None = None
    status: ResourceStatus | None = None
    progress: int | None = Field(default=None, ge=0, le=100)
    problems_solved: int | None = Field(default=None, ge=0, le=100_000)
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return _clean_url(v)


class ResourceOut(Schema):
    id: uuid.UUID
    subject_id: uuid.UUID
    topic_id: uuid.UUID | None
    kind: ResourceKind
    title: str
    url: str | None
    status: ResourceStatus
    progress: int
    problems_solved: int
    notes: str | None
    created_at: datetime
    updated_at: datetime


class TopicDetail(TopicOut):
    notes: str | None = None
    subject: SubjectRef
    parent: TopicRef | None = None
    prerequisites: list[TopicRef] = []
    dependents: list[TopicRef] = []
    resources: list[ResourceOut] = []
    tasks: list[TaskRef] = []
    cards: list["CardOut"] = []
    # Newest first; the open one (done_at null), if any, is the next revision.
    revisions: list["RevisionOut"] = []


class SubjectDetail(SubjectOut):
    # The whole tree, flat, in display order (parents before children, siblings by position).
    topic_list: list[TopicOut] = []
    resources: list[ResourceOut] = []
    # Prerequisites in other subjects, for the dependency graph.
    external_prerequisites: list[TopicRef] = []


class NextTopic(Schema):
    topic: TopicOut
    subject: SubjectRef
    # Why it is suggested, e.g. "Prerequisites done · confidence 2/5 · not studied in 9 days".
    reason: str


# --- spaced repetition (P3.3) ----------------------------------------------------------


class CardCreate(Schema):
    prompt: str = Field(min_length=1, max_length=2000)
    answer: str = Field(min_length=1, max_length=4000)


class CardPatch(Schema):
    prompt: str | None = Field(default=None, min_length=1, max_length=2000)
    answer: str | None = Field(default=None, min_length=1, max_length=4000)


class CardBatch(Schema):
    """Several cards at once, e.g. approved AI drafts (`source: ai` with the run's id)."""

    cards: list[CardCreate] = Field(min_length=1, max_length=50)
    source: CardSource = CardSource.user
    ai_run_id: uuid.UUID | None = None


class CardOut(Schema):
    id: uuid.UUID
    topic_id: uuid.UUID
    prompt: str
    answer: str
    source: CardSource
    state: CardState
    due: datetime
    last_review_at: datetime | None
    reps: int
    lapses: int
    created_at: datetime


class NextDue(Schema):
    """When the card comes back for each rating."""

    again: datetime
    hard: datetime
    good: datetime
    easy: datetime


class QueueCard(CardOut):
    topic: TopicRef
    next_due: NextDue


class ReviewQueue(Schema):
    cards: list[QueueCard]
    # End of today in the user's timezone: a card due before this is reviewed today.
    until: datetime


class ReviewIn(Schema):
    rating: int = Field(ge=1, le=4, description="1 Again · 2 Hard · 3 Good · 4 Easy")


class RevisionOut(Schema):
    id: uuid.UUID
    topic: TopicRef
    step: int
    interval_days: int
    due_on: date
    done_at: datetime | None
    recall: int | None
    task_id: uuid.UUID | None


class RevisionComplete(Schema):
    recall: int = Field(ge=1, le=5, description="1 forgot … 5 perfect")


class WeakTopic(Schema):
    topic: TopicRef
    # e.g. "4 of 10 card reviews forgotten" or "last revision recall 2/5"
    reason: str


class ReviewSummary(Schema):
    today: date
    cards_due: int
    revisions_due: list[RevisionOut]
    revisions_upcoming: list[RevisionOut]
    weak_topics: list[WeakTopic]


# --- analytics (P3.5) -----------------------------------------------------------------


class SubjectMinutes(Schema):
    subject_id: uuid.UUID
    minutes: int


class LearningWeek(Schema):
    week_start: date
    minutes: int
    by_subject: list[SubjectMinutes]
    topics_completed: int
    card_reviews: int
    # Share of recall attempts on review-state cards rated Hard or better.
    retention: float | None


class StudyDay(Schema):
    day: date
    minutes: int


class ConfidenceBucket(Schema):
    confidence: int | None  # None: not rated yet
    topics: int


class Adherence(Schema):
    """Reviews done by the day they were due, out of those done in the window."""

    on_time: int
    total: int


class LearningAnalytics(Schema):
    start: date
    end: date
    weeks: int
    subjects: list[SubjectRef]
    weekly: list[LearningWeek]
    total_minutes: int
    week_minutes: int
    topics_total: int
    topics_completed: int
    topics_completed_before: int
    confidence: list[ConfidenceBucket]
    card_reviews: int
    retention: float | None
    card_adherence: Adherence
    revision_adherence: Adherence
    overdue_cards: int
    overdue_revisions: int
    days: list[StudyDay]
    study_days: int
    current_streak: int
    longest_streak: int


TopicDetail.model_rebuild()
