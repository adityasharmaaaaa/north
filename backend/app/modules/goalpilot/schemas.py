import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field, model_validator

from app.modules.goalpilot.models import DraftStatus
from app.shared.enums import Energy, GoalHorizon, Priority
from app.shared.schemas import Schema

# --- the editable draft ----------------------------------------------------------------


class DraftTask(Schema):
    # A key local to the draft, so tasks can depend on each other before they have ids.
    key: str = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=4000)
    estimated_minutes: int = Field(ge=5, le=100 * 60)
    priority: Priority = Priority.medium
    difficulty: int | None = Field(default=None, ge=1, le=5)
    energy: Energy | None = None
    depends_on: list[str] = Field(default_factory=list, max_length=20)


class DraftMilestone(Schema):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    target_date: date | None = None
    tasks: list[DraftTask] = Field(default_factory=list, max_length=60)


class DraftPlan(Schema):
    """The goal → milestones → tasks hierarchy as the user reviews and edits it."""

    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    completion_criteria: str | None = Field(default=None, max_length=4000)
    horizon: GoalHorizon = GoalHorizon.monthly
    priority: Priority = Priority.medium
    target_date: date | None = None
    milestones: list[DraftMilestone] = Field(min_length=1, max_length=20)
    # What the AI assumed (shown so the user can correct it) and what it would need to know.
    assumptions: list[str] = Field(default_factory=list, max_length=20)
    questions: list[str] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def _graph(self) -> "DraftPlan":
        tasks = [t for m in self.milestones for t in m.tasks]
        keys = [t.key for t in tasks]
        if len(set(keys)) != len(keys):
            raise ValueError("task keys must be unique")
        if len(tasks) > 200:
            raise ValueError("a draft can hold at most 200 tasks")
        known = set(keys)
        for t in tasks:
            if t.key in t.depends_on:
                raise ValueError(f"task {t.key} depends on itself")
            unknown = set(t.depends_on) - known
            if unknown:
                raise ValueError(f"task {t.key} depends on unknown task {sorted(unknown)[0]}")
        if has_cycle({t.key: t.depends_on for t in tasks}):
            raise ValueError("task dependencies form a cycle")
        return self

    def total_minutes(self) -> int:
        return sum(t.estimated_minutes for m in self.milestones for t in m.tasks)


def has_cycle(graph: dict[str, list[str]]) -> bool:
    state: dict[str, int] = {}  # 1 = on the stack, 2 = done

    def visit(n: str) -> bool:
        if state.get(n) == 1:
            return True
        if state.get(n) == 2:
            return False
        state[n] = 1
        if any(visit(d) for d in graph.get(n, [])):
            return True
        state[n] = 2
        return False

    return any(visit(n) for n in graph)


# --- what the model is asked to return (loose; normalised into DraftPlan) ---------------


class LlmTask(BaseModel):
    key: str = Field(description="Short unique id such as t1, t2 …")
    title: str = Field(description="Concrete, verb-first action")
    description: str | None = None
    estimated_minutes: int = Field(description="Realistic focused minutes, 15 to 240")
    priority: Priority
    difficulty: int | None = Field(default=None, description="1 (easy) to 5 (hard)")
    energy: Energy | None = None
    depends_on: list[str] = Field(description="Keys of tasks that must be finished first")


class LlmMilestone(BaseModel):
    title: str
    description: str | None = None
    target_date: date | None = Field(default=None, description="YYYY-MM-DD")
    tasks: list[LlmTask]


class LlmPlan(BaseModel):
    title: str = Field(description="Short outcome-oriented goal title")
    description: str | None = None
    completion_criteria: str | None = Field(
        default=None, description="How the user will know the goal is done"
    )
    horizon: GoalHorizon
    priority: Priority
    target_date: date | None = Field(default=None, description="YYYY-MM-DD")
    milestones: list[LlmMilestone]
    assumptions: list[str] = Field(description="Things you assumed that the user may correct")
    questions: list[str] = Field(
        description="Only essential missing information; empty when the request is clear"
    )


# --- API -------------------------------------------------------------------------------


class DecomposeRequest(Schema):
    prompt: str = Field(min_length=3, max_length=2000)
    # Extra context: current level, available time, answers to the AI's questions.
    details: str | None = Field(default=None, max_length=2000)


class DraftOut(Schema):
    id: uuid.UUID
    status: DraftStatus
    prompt: str
    plan: DraftPlan
    total_minutes: int
    goal_id: uuid.UUID | None
    proposal_id: uuid.UUID | None
    schedule_error: str | None
    model: str | None
    created_at: datetime
    updated_at: datetime
    decided_at: datetime | None


class DraftSummary(Schema):
    id: uuid.UUID
    status: DraftStatus
    title: str
    prompt: str
    task_count: int
    total_minutes: int
    goal_id: uuid.UUID | None
    created_at: datetime


class ApproveDraft(Schema):
    # Ask the planner for a schedule proposal straight away (still needs its own approval).
    schedule: bool = True
    days: int = Field(default=14, ge=1, le=28)


class AiStatus(Schema):
    configured: bool
    model: str
