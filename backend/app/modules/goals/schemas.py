import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import Field, model_validator

from app.shared.enums import (
    GoalHorizon,
    GoalStatus,
    MilestoneStatus,
    Priority,
    ProgressMode,
    ProjectStatus,
    Source,
)
from app.shared.schemas import Schema


class ProjectRef(Schema):
    """The project a goal or task belongs to. Filled in through `ref_hooks`, since the
    projects module sits above goals and tasks."""

    id: uuid.UUID
    name: str
    status: ProjectStatus
    color: str


class GoalBase(Schema):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    completion_criteria: str | None = None
    horizon: GoalHorizon
    status: GoalStatus = GoalStatus.active
    priority: Priority = Priority.medium
    parent_goal_id: uuid.UUID | None = None
    area_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    start_date: date | None = None
    target_date: date | None = None
    progress_mode: ProgressMode = ProgressMode.tasks
    manual_progress: Decimal | None = Field(default=None, ge=0, le=1)
    metric_unit: str | None = Field(default=None, max_length=40)
    metric_start: Decimal | None = None
    metric_target: Decimal | None = None
    metric_current: Decimal | None = None


class GoalCreate(GoalBase):
    source: Source = Source.user

    @model_validator(mode="after")
    def _metric(self) -> "GoalCreate":
        if self.progress_mode == ProgressMode.metric and (
            self.metric_start is None
            or self.metric_target is None
            or self.metric_start == self.metric_target
        ):
            raise ValueError("metric goals need distinct metric_start and metric_target")
        return self


class GoalPatch(Schema):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    completion_criteria: str | None = None
    horizon: GoalHorizon | None = None
    status: GoalStatus | None = None
    priority: Priority | None = None
    parent_goal_id: uuid.UUID | None = None
    area_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    start_date: date | None = None
    target_date: date | None = None
    progress_mode: ProgressMode | None = None
    manual_progress: Decimal | None = Field(default=None, ge=0, le=1)
    metric_unit: str | None = None
    metric_start: Decimal | None = None
    metric_target: Decimal | None = None
    metric_current: Decimal | None = None


class GoalRef(Schema):
    id: uuid.UUID
    title: str
    status: GoalStatus


class GoalOut(Schema):
    id: uuid.UUID
    title: str
    description: str | None
    completion_criteria: str | None
    horizon: GoalHorizon
    status: GoalStatus
    priority: Priority
    parent_goal_id: uuid.UUID | None
    area_id: uuid.UUID | None
    project_id: uuid.UUID | None
    start_date: date
    target_date: date | None
    progress_mode: ProgressMode
    manual_progress: Decimal | None
    metric_unit: str | None
    metric_start: Decimal | None
    metric_target: Decimal | None
    metric_current: Decimal | None
    source: Source
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # Computed, never stored.
    progress: float = 0.0
    health: str | None = None
    expected_progress: float | None = None
    forecast_date: date | None = None
    # Mean 30-day adherence of linked habits; counts toward `health`.
    habit_adherence: float | None = None
    # 30-day adherence to the weekly workout target, when this is the workout goal.
    workout_adherence: float | None = None
    # Progress of a linked savings goal (finance); its health counts toward `health`.
    savings_progress: float | None = None
    project: ProjectRef | None = None


class MilestoneCreate(Schema):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    completion_criteria: str | None = None
    target_date: date | None = None
    status: MilestoneStatus = MilestoneStatus.pending
    source: Source = Source.user


class MilestonePatch(Schema):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    completion_criteria: str | None = None
    target_date: date | None = None
    status: MilestoneStatus | None = None


class MilestoneOut(Schema):
    id: uuid.UUID
    goal_id: uuid.UUID
    title: str
    description: str | None
    completion_criteria: str | None
    sort_order: int
    target_date: date | None
    status: MilestoneStatus
    source: Source
    completed_at: datetime | None
    progress: float = 0.0
    task_count: int = 0
    planned_minutes: int = 0
    actual_minutes: int = 0


class MilestoneOrder(Schema):
    ids: list[uuid.UUID]


class DependencyIn(Schema):
    depends_on_goal_id: uuid.UUID


class TaskCounts(Schema):
    total: int = 0
    completed: int = 0
    open: int = 0
    overdue: int = 0


class GoalDetail(GoalOut):
    milestones: list[MilestoneOut] = []
    children: list[GoalOut] = []
    dependencies: list[GoalRef] = []
    dependents: list[GoalRef] = []
    parent: GoalRef | None = None
    task_counts: TaskCounts = TaskCounts()
    planned_minutes: int = 0
    actual_minutes: int = 0
