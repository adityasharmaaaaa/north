import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.modules.goalpilot.models import DraftStatus
from app.modules.planner.schemas import WhatIfOut, WhatIfRequest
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
    # The Learning OS topic this task studies (drafts made for a subject).
    topic_id: uuid.UUID | None = None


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
    # The subject this plan was drafted for; approving links the new goal to it.
    subject_id: uuid.UUID | None = None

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
    topic: str | None = Field(
        default=None, description="Key of the subject topic this task studies, if any"
    )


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
    # Plan around a Learning OS subject: its topics and prerequisites go to the model.
    subject_id: uuid.UUID | None = None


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


# --- natural-language scheduling (P2.3) --------------------------------------------------
# What the model returns for a command. Loose on purpose: it refers to goals, tasks and
# sessions by the short keys from the context (g1, t3, s2), and pure code
# (`goalpilot/command.py`) maps those to ids, drops what doesn't check out and builds a
# planner ChangeRequest or WhatIfRequest.


class CommandIntent(StrEnum):
    change = "change"
    what_if = "what_if"
    unsupported = "unsupported"


class LlmChangeKind(StrEnum):
    keep_free = "keep_free"
    move_sessions = "move_sessions"
    add_time = "add_time"
    limit_load = "limit_load"
    finish_earlier = "finish_earlier"


class LlmChange(BaseModel):
    kind: LlmChangeKind
    dates: list[date] = Field(
        description="Local dates (YYYY-MM-DD) the change applies to. keep_free: the days to "
        "keep free; add_time / limit_load: each day it applies to; move_sessions: exactly one "
        "target date; finish_earlier: empty"
    )
    start_time: str | None = Field(
        default=None, description="Optional local start of a time range, HH:MM (24h)"
    )
    end_time: str | None = Field(
        default=None, description="Optional local end of a time range, HH:MM (24h)"
    )
    session_keys: list[str] = Field(description="move_sessions: keys of the sessions to move")
    task_keys: list[str] = Field(description="add_time: keys of specific tasks, if not a goal")
    goal_key: str | None = Field(
        default=None, description="add_time / limit_load / finish_earlier: the goal's key"
    )
    minutes_per_day: int | None = Field(
        default=None, description="add_time: minutes per day; limit_load: daily maximum"
    )
    days: int | None = Field(default=None, description="finish_earlier: how many days earlier")


class LlmExtraWork(BaseModel):
    label: str
    minutes_per_week: int


class LlmWhatIf(BaseModel):
    goal_keys: list[str] = Field(description="Goals the question is about; empty for all")
    days_off: list[date] = Field(description="Hypothetical days off (YYYY-MM-DD)")
    extra_work: list[LlmExtraWork] = Field(description="Hypothetical new weekly commitments")
    finish_earlier_days: int | None = Field(
        default=None, description="Hypothetically bring deadlines forward by this many days"
    )


class LlmCommand(BaseModel):
    intent: CommandIntent
    summary: str = Field(description="One sentence: what you understood, in the user's terms")
    changes: list[LlmChange] = Field(description="For intent=change; otherwise empty")
    what_if: LlmWhatIf | None = Field(default=None, description="For intent=what_if")
    note: str | None = Field(
        default=None,
        description="Why it is unsupported, or what part could not be expressed; else null",
    )


class CommandRequest(Schema):
    text: str = Field(min_length=3, max_length=500)
    days: int = Field(default=14, ge=1, le=28)


class CommandOut(Schema):
    """The planner's reading of a command. A change becomes a pending proposal (approve it
    on the planner); a what-if comes back as a simulation and is never stored."""

    intent: Literal["change", "what_if", "unsupported"]
    summary: str
    notes: list[str] = []
    proposal_id: uuid.UUID | None = None
    what_if_request: WhatIfRequest | None = None
    what_if: WhatIfOut | None = None


# --- card drafts (P3.3) ------------------------------------------------------------------


class LlmCard(BaseModel):
    prompt: str = Field(description="A question or cue that makes the learner recall one idea")
    answer: str = Field(description="The concise answer, taken from the notes")


class LlmCards(BaseModel):
    cards: list[LlmCard]


class CardDraftRequest(Schema):
    topic_id: uuid.UUID
    count: int = Field(default=8, ge=1, le=20, description="How many cards to aim for")


class DraftCard(Schema):
    prompt: str
    answer: str


class CardDraftOut(Schema):
    """Editable cards; nothing is saved until they are posted to the topic's cards/batch."""

    ai_run_id: uuid.UUID
    topic_id: uuid.UUID
    cards: list[DraftCard]


# --- briefings and reviews (P5.1) --------------------------------------------------------


class LlmSuggestion(BaseModel):
    text: str = Field(description="One realistic adjustment, a single sentence")
    action: Literal["none", "plan", "what_if", "review_cards", "goal", "journal"] = Field(
        description="Where the user can act on it: plan = open the planner, what_if = try "
        "it as a what-if, review_cards = the review queue, goal = open the goal, journal = "
        "write in the journal, none = nothing to open"
    )
    goal: str | None = Field(
        default=None, description="Key of the goal it concerns (g1, g2, …), when action is goal"
    )


class LlmBrief(BaseModel):
    headline: str = Field(description="One sentence: what matters most")
    body: str = Field(description="Short markdown: 2 to 5 bullets or very short paragraphs")
    suggestions: list[LlmSuggestion] = Field(description="0 to 3 realistic adjustments")
