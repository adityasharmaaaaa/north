import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.modules.goals.schemas import GoalRef
from app.modules.learning.models import ResourceKind, ResourceStatus, SubjectColor, TopicStatus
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
