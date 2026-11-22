import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import Field, field_validator

from app.modules.goals.schemas import GoalRef
from app.shared.enums import MilestoneStatus, ProjectStatus
from app.shared.schemas import Schema

ProjectColor = Literal["amber", "sage", "clay", "slate", "plum", "teal"]
# Weeks of history in a project's hours chart.
HISTORY_WEEKS = 12


def _clean_stack(v: list[str] | None) -> list[str] | None:
    if v is None:
        return None
    seen: dict[str, str] = {}
    for item in v:
        name = item.strip()
        if not name:
            continue
        if len(name) > 40:
            raise ValueError("each technology is at most 40 characters")
        seen.setdefault(name.lower(), name)
    return list(seen.values())


def _clean_url(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    if not v:
        return None
    if not v.startswith(("https://", "http://")):
        raise ValueError("links start with https:// or http://")
    return v


class _Links(Schema):
    repo_url: str | None = Field(default=None, max_length=500)
    deploy_url: str | None = Field(default=None, max_length=500)
    tech_stack: list[str] | None = Field(default=None, max_length=30)

    @field_validator("repo_url", "deploy_url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return _clean_url(v)

    @field_validator("tech_stack")
    @classmethod
    def _stack(cls, v: list[str] | None) -> list[str] | None:
        return _clean_stack(v)


class ProjectCreate(_Links):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    status: ProjectStatus = ProjectStatus.active
    objectives: str | None = Field(default=None, max_length=20000)
    area_id: uuid.UUID | None = None
    color: ProjectColor = "slate"


class ProjectPatch(_Links):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    status: ProjectStatus | None = None
    objectives: str | None = Field(default=None, max_length=20000)
    area_id: uuid.UUID | None = None
    color: ProjectColor | None = None


class ProjectMove(Schema):
    after_id: uuid.UUID | None = None
    before_id: uuid.UUID | None = None


class ProjectMilestone(Schema):
    """A milestone of one of the project's goals (stored once, on the goal)."""

    id: uuid.UUID
    goal_id: uuid.UUID
    goal_title: str
    title: str
    target_date: date | None
    status: MilestoneStatus


class WeekMinutes(Schema):
    week_start: date
    minutes: int


class ProjectOut(Schema):
    id: uuid.UUID
    name: str
    description: str | None
    status: ProjectStatus
    repo_url: str | None
    deploy_url: str | None
    tech_stack: list[str]
    objectives: str | None
    area_id: uuid.UUID | None
    color: str
    position: str
    created_at: datetime
    updated_at: datetime
    # Computed from tasks, goals and sessions; never stored.
    task_count: int = 0
    tasks_done: int = 0
    open_bugs: int = 0
    # Estimate-weighted share of done tasks (archived tasks don't count).
    progress: float = 0.0
    minutes_this_week: int = 0
    total_minutes: int = 0
    goal_count: int = 0
    next_milestone: ProjectMilestone | None = None


class ProjectDetail(ProjectOut):
    goals: list[GoalRef] = []
    milestones: list[ProjectMilestone] = []
    # Development minutes per local Monday-to-Sunday week, oldest first.
    weekly_minutes: list[WeekMinutes] = []
