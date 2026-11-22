import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.core.time import ensure_aware
from app.modules.goals.schemas import GoalRef, ProjectRef
from app.modules.users.schemas import TagOut
from app.shared.enums import Energy, Priority, SessionStatus, Source, TaskKind, TaskStatus
from app.shared.schemas import Schema

TaskOrder = Literal["sort", "due", "priority", "created"]


def _aware(v: datetime | None) -> datetime | None:
    return ensure_aware(v) if v is not None else None


class TaskCreate(Schema):
    title: str = Field(min_length=1, max_length=500)
    description: str | None = None
    status: TaskStatus = TaskStatus.todo
    priority: Priority = Priority.medium
    blocked_reason: str | None = None
    goal_id: uuid.UUID | None = None
    milestone_id: uuid.UUID | None = None
    parent_task_id: uuid.UUID | None = None
    area_id: uuid.UUID | None = None
    topic_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    kind: TaskKind = TaskKind.task
    due_at: datetime | None = None
    due_all_day: bool = False
    estimated_minutes: int | None = Field(default=None, gt=0, le=100 * 60)
    difficulty: int | None = Field(default=None, ge=1, le=5)
    energy: Energy | None = None
    recurrence_rule: str | None = Field(default=None, max_length=500)
    tag_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    source: Source = Source.user

    @field_validator("due_at")
    @classmethod
    def _due(cls, v: datetime | None) -> datetime | None:
        return _aware(v)


class TaskPatch(Schema):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = None
    status: TaskStatus | None = None
    priority: Priority | None = None
    blocked_reason: str | None = None
    goal_id: uuid.UUID | None = None
    milestone_id: uuid.UUID | None = None
    parent_task_id: uuid.UUID | None = None
    area_id: uuid.UUID | None = None
    topic_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    kind: TaskKind | None = None
    due_at: datetime | None = None
    due_all_day: bool | None = None
    estimated_minutes: int | None = Field(default=None, gt=0, le=100 * 60)
    difficulty: int | None = Field(default=None, ge=1, le=5)
    energy: Energy | None = None
    recurrence_rule: str | None = Field(default=None, max_length=500)
    tag_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    # Only meaningful when the patch completes the task (invariant 8).
    cancel_future_sessions: bool = False

    @field_validator("due_at")
    @classmethod
    def _due(cls, v: datetime | None) -> datetime | None:
        return _aware(v)


class TaskMove(Schema):
    status: TaskStatus
    after_id: uuid.UUID | None = Field(default=None, description="Place directly after this task")
    before_id: uuid.UUID | None = Field(default=None, description="Place directly before this task")
    cancel_future_sessions: bool = False


class DependencyIn(Schema):
    depends_on_task_id: uuid.UUID


class TaskRef(Schema):
    id: uuid.UUID
    title: str
    status: TaskStatus


class TopicLink(Schema):
    """The Learning OS topic a task (or ad-hoc session) is for. Filled in through
    `ref_hooks`, since the learning module sits above tasks."""

    id: uuid.UUID
    title: str
    subject_id: uuid.UUID
    subject_name: str


class TaskOut(Schema):
    id: uuid.UUID
    title: str
    description: str | None
    status: TaskStatus
    priority: Priority
    blocked_reason: str | None
    goal_id: uuid.UUID | None
    milestone_id: uuid.UUID | None
    parent_task_id: uuid.UUID | None
    area_id: uuid.UUID | None
    topic_id: uuid.UUID | None
    project_id: uuid.UUID | None
    kind: TaskKind
    due_at: datetime | None
    due_all_day: bool
    estimated_minutes: int | None
    difficulty: int | None
    energy: Energy | None
    sort_key: str
    recurrence_rule: str | None
    recurrence_parent_id: uuid.UUID | None
    source: Source
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # Joined / computed, never stored on the task (invariant 2).
    tags: list[TagOut] = []
    goal: GoalRef | None = None
    milestone_title: str | None = None
    topic: TopicLink | None = None
    project: ProjectRef | None = None
    # The open topic revision this task is for ("Revise: …"); completing it asks for recall.
    revision_id: uuid.UUID | None = None
    subtask_count: int = 0
    subtasks_completed: int = 0
    planned_minutes: int = 0
    actual_minutes: int = 0
    overdue: bool = False


class TaskSessionOut(Schema):
    """A work session as seen from its task. Filled in by the sessions module."""

    id: uuid.UUID
    status: SessionStatus
    calendar_event_id: uuid.UUID | None
    planned_start_at: datetime | None
    planned_end_at: datetime | None
    actual_start_at: datetime | None
    actual_end_at: datetime | None
    actual_minutes: int | None
    notes: str | None
    needs_review: bool = False


class TaskDetail(TaskOut):
    subtasks: list[TaskOut] = []
    dependencies: list[TaskRef] = []
    dependents: list[TaskRef] = []
    sessions: list[TaskSessionOut] = []
    parent: TaskRef | None = None
    future_planned_sessions: int = 0
    # The next instance spawned when this recurring task was completed.
    next_instance_id: uuid.UUID | None = None
