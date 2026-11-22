import uuid
from datetime import datetime
from typing import Any

from pydantic import Field

from app.modules.goals.schemas import GoalRef
from app.modules.planner.models import ItemAction, ProposalStatus
from app.modules.tasks.schemas import TaskRef
from app.shared.schemas import Schema


class PlanRequest(Schema):
    """Ask the scheduler for a plan. Nothing is written to the calendar until approval."""

    days: int = Field(default=7, ge=1, le=28)
    goal_id: uuid.UUID | None = None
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
