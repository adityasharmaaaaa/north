"""The assistant's read tools (P5.3). Each is a Pydantic argument model (its JSON schema,
trimmed to what strict tool use accepts, is what the model sees; the model itself validates
the input before anything runs) and an async function over the owning modules' services.
Results are minimal keyed JSON (assistant/keys.py). Nothing here writes."""

import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.time import local_today
from app.modules.assistant.keys import Refs, minimal
from app.modules.calendar import service as calendar
from app.modules.finance import service as finance
from app.modules.fitness import service as fitness
from app.modules.goals import service as goals
from app.modules.habits import service as habits
from app.modules.insights import service as insights
from app.modules.knowledge import service as knowledge
from app.modules.knowledge.schemas import SearchMode
from app.modules.learning import analytics as learning_analytics
from app.modules.planner import whatif
from app.modules.planner.schemas import ExtraWork, WhatIfRequest
from app.modules.projects import service as projects
from app.modules.sessions import analytics as focus_analytics
from app.modules.sessions import service as sessions
from app.modules.tasks import service as tasks
from app.modules.users import service as users
from app.shared.enums import GoalStatus, TaskStatus
from app.shared.indexing import SourceKind

# Keywords strict tool schemas don't accept; the argument model still enforces them.
UNSUPPORTED = {
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "multipleOf",
    "pattern",
    "title",
    "default",
}
MAX_RESULT_CHARS = 12_000


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


@dataclass
class Ctx:
    db: AsyncSession
    user: users.User
    refs: Refs
    conversation_id: uuid.UUID | None = None
    # Actions proposed by write tools during this turn (assistant/actions.py).
    proposed: list[Any] = field(default_factory=list)

    @property
    def tz(self) -> str:
        return self.user.timezone

    def out(self, value: Any, kind: str | None = None) -> Any:
        return minimal(value, self.refs, self.tz, kind)

    def resolve(self, key: str | None, kind: str) -> uuid.UUID | None:
        if not key:
            return None
        found = self.refs.resolve(key, kind)
        if found is None:
            raise ToolError(f"Unknown {kind} key {key!r}. Use a key from an earlier result.")
        return found


class ToolError(Exception):
    """A problem the model can fix (bad key, bad range): returned as an error result."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[Args]
    run: Callable[[Ctx, Any], Awaitable[Any]]
    label: Callable[[Any], str]

    def schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": strict_schema(self.args),
            "strict": True,
        }


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The model's JSON schema without the keywords strict mode rejects, and with
    `additionalProperties: false` on every object."""

    def clean(node: Any) -> Any:
        if isinstance(node, dict):
            out = {k: clean(v) for k, v in node.items() if k not in UNSUPPORTED}
            if isinstance(node.get("properties"), dict):
                # Property names are field names, not keywords: keep them all.
                out["properties"] = {k: clean(v) for k, v in node["properties"].items()}
            if out.get("type") == "object":
                out["additionalProperties"] = False
                out.setdefault("properties", {})
            return out
        if isinstance(node, list):
            return [clean(i) for i in node]
        return node

    schema = model.model_json_schema()
    return clean(schema)  # type: ignore[no-any-return]


# --- tools -------------------------------------------------------------------------------


class NoArgs(Args):
    pass


async def get_briefing(ctx: Ctx, _: NoArgs) -> Any:
    facts = await insights.daily_facts(ctx.db, ctx.user)
    return ctx.out(facts)


class SearchTasksArgs(Args):
    query: str | None = Field(None, description="Words in the title or description.")
    status: list[Literal["backlog", "todo", "in_progress", "blocked", "completed"]] | None = Field(
        None, description="Default: every open status."
    )
    due_from: date | None = None
    due_to: date | None = None
    overdue: bool | None = Field(None, description="Only tasks past their due date.")
    goal: str | None = Field(None, description="A goal key such as G2.")
    project: str | None = Field(None, description="A project key such as P1.")
    limit: int = Field(20, ge=1, le=50)


async def search_tasks(ctx: Ctx, a: SearchTasksArgs) -> Any:
    rows, _ = await tasks.list_tasks(
        ctx.db,
        ctx.user,
        status=[TaskStatus(s) for s in a.status] if a.status else None,
        goal_id=ctx.resolve(a.goal, "goal"),
        project_id=ctx.resolve(a.project, "project"),
        due_from=a.due_from,
        due_to=a.due_to,
        overdue=a.overdue,
        q=a.query,
        include_completed=bool(a.status and "completed" in a.status),
        limit=a.limit,
    )
    keep = {
        "id",
        "title",
        "status",
        "priority",
        "due_at",
        "estimated_minutes",
        "goal",
        "milestone_title",
        "project",
        "overdue",
        "planned_minutes",
        "actual_minutes",
        "blocked_reason",
        "completed_at",
        "subtask_count",
        "subtasks_completed",
        "kind",
    }
    return {
        "tasks": [
            ctx.out({k: v for k, v in t.model_dump().items() if k in keep}, "task") for t in rows
        ]
    }


class ListGoalsArgs(Args):
    status: list[Literal["draft", "active", "paused", "completed", "abandoned"]] | None = Field(
        None, description="Default: active goals."
    )


async def list_goals(ctx: Ctx, a: ListGoalsArgs) -> Any:
    statuses = [GoalStatus(s) for s in (a.status or ["active"])]
    rows = await goals.list_goals(ctx.db, ctx.user, status=statuses)
    keep = {
        "id",
        "title",
        "status",
        "horizon",
        "target_date",
        "progress",
        "health",
        "expected_progress",
        "forecast_date",
        "priority",
        "project",
        "parent_goal_id",
        "completion_criteria",
        "metric_unit",
        "metric_current",
        "metric_target",
    }
    return {
        "goals": [
            ctx.out({k: v for k, v in g.model_dump().items() if k in keep}, "goal") for g in rows
        ]
    }


class CalendarArgs(Args):
    start: date = Field(description="First day, in the user's timezone.")
    end: date = Field(description="Last day (inclusive), at most 14 days after start.")


async def get_calendar(ctx: Ctx, a: CalendarArgs) -> Any:
    if a.end < a.start or (a.end - a.start).days > 13:
        raise ToolError("end must be on or after start, and at most 14 days later.")
    zone = ZoneInfo(ctx.tz)
    start = datetime.combine(a.start, time(0), zone)
    end = datetime.combine(a.end + timedelta(days=1), time(0), zone)
    items = await sessions.feed(ctx.db, ctx.user, start, end)
    out = []
    for it in items:
        d = it.model_dump()
        keep = (
            "type",
            "title",
            "kind",
            "start_at",
            "end_at",
            "start_date",
            "end_date",
            "all_day",
            "flexibility",
            "location",
            "session_status",
            "task_id",
            "task_status",
            "goal",
            "overdue",
        )
        out.append(ctx.out({k: d.get(k) for k in keep}))
    slots = await calendar.free_time(ctx.db, ctx.user, start, end, min_minutes=30)
    free = sum(int((s.end - s.start).total_seconds() // 60) for s in slots)
    # Free stretches (30 min or more) within the user's availability, for proposing times.
    free_slots = [ctx.out({"start": s.start, "end": s.end}) for s in slots[:30]]
    return {"items": out, "free_minutes": free, "free_slots": free_slots}


class SearchKnowledgeArgs(Args):
    query: str = Field(description="What to look for, in natural language or keywords.")
    sources: list[Literal["note", "document", "journal"]] | None = Field(
        None, description="Default: all three."
    )


async def search_knowledge(ctx: Ctx, a: SearchKnowledgeArgs) -> Any:
    found = await knowledge.search(
        ctx.db,
        ctx.user.id,
        a.query,
        mode=SearchMode.hybrid,
        kinds=[SourceKind(s) for s in a.sources] if a.sources else None,
        limit=8,
    )
    hits = []
    for h in found.hits:
        hints: dict[str, Any] = {"title": h.title}
        if h.day:
            hints["day"] = h.day.isoformat()
        key = ctx.refs.key(h.source_kind.value, h.source_id, **hints)
        hits.append(
            {
                "key": key,
                "kind": h.source_kind.value,
                "title": h.title,
                **({"section": h.heading} if h.heading else {}),
                **({"page": h.page} if h.page else {}),
                **({"day": h.day.isoformat()} if h.day else {}),
                "passage": h.snippet.replace("⟪", "").replace("⟫", ""),
            }
        )
    return {"results": hits}


class WeeksArgs(Args):
    weeks: int = Field(8, ge=1, le=26, description="How many recent weeks.")


async def learning_progress(ctx: Ctx, a: WeeksArgs) -> Any:
    return ctx.out(await learning_analytics.analytics(ctx.db, ctx.user, a.weeks))


async def focus_trends(ctx: Ctx, a: WeeksArgs) -> Any:
    return ctx.out(await focus_analytics.analytics(ctx.db, ctx.user, a.weeks))


class ProjectArgs(Args):
    project: str | None = Field(None, description="A project key for one project's detail.")


async def project_summary(ctx: Ctx, a: ProjectArgs) -> Any:
    pid = ctx.resolve(a.project, "project")
    if pid:
        return ctx.out(await projects.project_detail(ctx.db, ctx.user, pid), "project")
    rows = await projects.list_projects(ctx.db, ctx.user)
    return {"projects": [ctx.out(p, "project") for p in rows]}


async def habit_stats(ctx: Ctx, _: NoArgs) -> Any:
    rows = await habits.list_habits(ctx.db, ctx.user, days=14)
    out = []
    for h in rows:
        d = h.model_dump()
        d.pop("grid", None)
        out.append(ctx.out(d, "habit"))
    return {"today": ctx.out(await habits.today(ctx.db, ctx.user)), "habits": out}


async def fitness_summary(ctx: Ctx, _: NoArgs) -> Any:
    return {
        "today": ctx.out(await fitness.today(ctx.db, ctx.user)),
        "last_weeks": ctx.out(await fitness.insights(ctx.db, ctx.user, weeks=6)),
    }


async def finance_summary(ctx: Ctx, _: NoArgs) -> Any:
    return {
        "summary": ctx.out(await finance.summary(ctx.db, ctx.user)),
        "last_months": ctx.out(await finance.insights(ctx.db, ctx.user, months=3)),
    }


class WhatIfArgs(Args):
    days: int = Field(14, ge=1, le=28, description="How many days ahead to simulate.")
    goals: list[str] | None = Field(None, description="Goal keys to focus on (default: all).")
    days_off: list[date] | None = Field(None, description="Days taken off entirely.")
    extra_work: list[ExtraWork] | None = Field(
        None, description="New weekly commitments, e.g. swimming 120 minutes a week."
    )
    finish_earlier_days: int = Field(0, ge=0, le=90, description="Pull target dates in.")


async def what_if(ctx: Ctx, a: WhatIfArgs) -> Any:
    goal_ids = [g for g in (ctx.resolve(k, "goal") for k in a.goals or []) if g]
    req = WhatIfRequest(
        days=a.days,
        goal_ids=goal_ids or None,
        days_off=a.days_off or [],
        extra_work=a.extra_work or [],
        finish_earlier_days=a.finish_earlier_days,
    )
    return ctx.out(await whatif.what_if(ctx.db, ctx.user, req))


def _q(a: Any, field: str) -> str:
    v = getattr(a, field, None)
    return f": {v}" if v else ""


TOOLS: list[Tool] = [
    Tool(
        "get_briefing",
        "Today's briefing: top priorities, agenda, deadlines this week, "
        "overdue work, goals needing attention, reviews due, habits left, payments due and "
        "free time left today.",
        NoArgs,
        get_briefing,
        lambda a: "Today's briefing",
    ),
    Tool(
        "search_tasks",
        "Find tasks by words, status, due dates, goal or project. Returns "
        "titles, status, priority, due time, estimates and time spent.",
        SearchTasksArgs,
        search_tasks,
        lambda a: "Tasks" + _q(a, "query"),
    ),
    Tool(
        "list_goals",
        "Goals with progress, health (on track / at risk / off track) and target dates.",
        ListGoalsArgs,
        list_goals,
        lambda a: "Goals",
    ),
    Tool(
        "get_calendar",
        "Events, work blocks and task due dates between two days (at most "
        "14), plus free minutes and the free slots in that range.",
        CalendarArgs,
        get_calendar,
        lambda a: f"Calendar {a.start} to {a.end}",
    ),
    Tool(
        "search_knowledge",
        "Search the user's notes, uploaded documents and journal by "
        "meaning and keywords. Returns passages with a key to cite, like [N2].",
        SearchKnowledgeArgs,
        search_knowledge,
        lambda a: f"Notes: {a.query}",
    ),
    Tool(
        "learning_progress",
        "Study time by subject and topic, topics completed, card "
        "reviews and retention over recent weeks.",
        WeeksArgs,
        learning_progress,
        lambda a: "Learning progress",
    ),
    Tool(
        "project_summary",
        "All projects with progress, or one project's detail with its milestones, goals and hours.",
        ProjectArgs,
        project_summary,
        lambda a: "Projects" + _q(a, "project"),
    ),
    Tool(
        "focus_trends",
        "Deep work over recent weeks: when the user focuses best, planned "
        "vs actual, and where time went.",
        WeeksArgs,
        focus_trends,
        lambda a: "Focus trends",
    ),
    Tool(
        "habit_stats",
        "Habits with streaks and recent adherence, and what is left today.",
        NoArgs,
        habit_stats,
        lambda a: "Habits",
    ),
    Tool(
        "fitness_summary",
        "Today's fitness (workouts, food, water, sleep) and the last six weeks against targets.",
        NoArgs,
        fitness_summary,
        lambda a: "Fitness",
    ),
    Tool(
        "finance_summary",
        "Balances, this month's spending by category against budgets, and the last three months.",
        NoArgs,
        finance_summary,
        lambda a: "Money",
    ),
    Tool(
        "what_if",
        "Simulate the plan with days off, new weekly commitments or earlier "
        "deadlines, and compare with today: which goals stay on track and how much extra "
        "time is needed. Nothing is changed.",
        WhatIfArgs,
        what_if,
        lambda a: "What-if",
    ),
]
BY_NAME = {t.name: t for t in TOOLS}


def register(extra: list[Tool]) -> None:
    """Add tools defined elsewhere (the write tools in actions.py), once, in order."""
    for t in extra:
        if t.name not in BY_NAME:
            TOOLS.append(t)
            BY_NAME[t.name] = t


def schemas() -> list[dict[str, Any]]:
    """Tool definitions in a fixed order (a stable prefix for the prompt cache)."""
    return [t.schema() for t in TOOLS]


@dataclass(frozen=True)
class Outcome:
    content: str
    is_error: bool
    label: str


async def run(ctx: Ctx, name: str, raw: Any) -> Outcome:
    """Validate and run one tool call. Every failure becomes an error result the model can
    read; nothing raises out of here except programming errors."""
    tool = BY_NAME.get(name)
    if tool is None:
        return Outcome(f"Unknown tool {name!r}.", True, name)
    try:
        args = tool.args.model_validate(raw)
    except ValidationError as exc:
        return Outcome(f"Invalid input: {exc.errors(include_url=False)}", True, name)
    label = tool.label(args)
    try:
        result = await tool.run(ctx, args)
    except ToolError as exc:
        return Outcome(str(exc), True, label)
    except AppError as exc:
        return Outcome(exc.detail, True, label)
    text = json.dumps(result, ensure_ascii=False, separators=(",", ":"), default=str)
    if len(text) > MAX_RESULT_CHARS:
        text = text[: MAX_RESULT_CHARS - 40] + '… [truncated: ask for less]"'
    if text in ("{}", "[]", '{"tasks":[]}', '{"goals":[]}', '{"results":[]}'):
        text = '{"note":"Nothing found."}'
    return Outcome(text, False, label)


def today_line(user: users.User, now: datetime) -> str:
    zone = ZoneInfo(user.timezone)
    local = now.astimezone(zone)
    return (
        f"Now: {local:%A %d %B %Y, %H:%M} ({user.timezone}). "
        f"Today is {local_today(user.timezone, now).isoformat()}."
    )
