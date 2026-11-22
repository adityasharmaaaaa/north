"""Natural-language actions (P5.4). The assistant's write tools only *propose*.

Each write tool turns the model's arguments (keys, local dates and times, names) into the
owning module's own create/patch schema, so validation is the module's. It stores the result
as an `Action` that the chat shows as a card: the fields, or a before → after diff for an
update. Nothing changes until the user presses Approve. Approval runs the module's normal
service with actor `ai` (so it gets an activity_log row) inside a savepoint. If the service
refuses, the action is `failed` with the reason; if an update's target changed since the
proposal, it is `stale` and nothing is applied. Goal drafts and schedule changes hand off to
GoalPilot's draft screen and the planner's proposal, which keep their own review step."""

import hashlib
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, Conflict, NotFound
from app.core.time import local_today, utcnow
from app.modules.activity import service as activity
from app.modules.assistant.models import Action, ActionStatus
from app.modules.assistant.tools import Args, Ctx, Tool, ToolError, register
from app.modules.calendar import service as calendar
from app.modules.calendar.schemas import EventCreate
from app.modules.finance import service as finance
from app.modules.finance.schemas import TxnCreate
from app.modules.fitness import service as fitness
from app.modules.fitness.schemas import RunCreate, WorkoutCreate
from app.modules.goalpilot import service as goalpilot
from app.modules.goalpilot.schemas import DecomposeRequest
from app.modules.habits import service as habits
from app.modules.habits.schemas import HabitCreate
from app.modules.notes import service as notes
from app.modules.notes.schemas import NoteCreate
from app.modules.planner import changes as planner_changes
from app.modules.planner.schemas import ChangeRequest
from app.modules.tasks import service as tasks
from app.modules.tasks.schemas import TaskCreate, TaskPatch
from app.modules.users import service as users
from app.shared.enums import ActivityAction, Actor, NoteKind, Priority, Source

WEEKDAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
Weekday = Literal["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


@dataclass(frozen=True)
class Proposal:
    summary: str
    payload: dict[str, Any]
    preview: list[dict[str, Any]]
    target_id: uuid.UUID | None = None
    target_version: str | None = None


@dataclass(frozen=True)
class Kind:
    """One write tool: how to propose it and how to apply an approved proposal."""

    tool: Tool
    apply: Callable[[AsyncSession, users.User, Action], Awaitable[dict[str, Any]]]


def _row(label: str, value: Any) -> dict[str, Any] | None:
    if value is None or value == "" or value == []:
        return None
    return {"label": label, "value": str(value)}


def _rows(*rows: dict[str, Any] | None) -> list[dict[str, Any]]:
    return [r for r in rows if r]


def _when(d: date | None, t: time | None) -> str | None:
    if d is None:
        return None
    return f"{d:%a %d %b %Y}" + (f", {t:%H:%M}" if t else "")


def _aware(d: date, t: time, tz: str) -> datetime:
    return datetime.combine(d, t, ZoneInfo(tz))


def _validate[T: BaseModel](schema: type[T], data: dict[str, Any]) -> T:
    """The owning module's schema decides; its complaints go back to the model."""
    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'value'}: {e['msg']}" for e in exc.errors()
        )
        raise ToolError(f"Not valid: {problems}") from exc


def _result(kind: str, id_: uuid.UUID, href: str, label: str) -> dict[str, Any]:
    return {"kind": kind, "id": str(id_), "href": href, "label": label}


# --- create_task / update_task ----------------------------------------------------------


PriorityName = Literal["critical", "high", "medium", "low"]


class CreateTaskArgs(Args):
    title: str
    description: str | None = None
    due_date: date | None = Field(None, description="Local date.")
    due_time: time | None = Field(None, description="Local time; leave out for all day.")
    priority: PriorityName | None = None
    estimated_minutes: int | None = Field(None, ge=1, le=6000)
    goal: str | None = Field(None, description="Goal key, e.g. G1.")
    project: str | None = Field(None, description="Project key, e.g. P1.")


def _due(a: Any, tz: str) -> dict[str, Any]:
    if a.due_date is None:
        return {}
    if a.due_time is None:
        return {"due_at": _aware(a.due_date, time(23, 59), tz).isoformat(), "due_all_day": True}
    return {"due_at": _aware(a.due_date, a.due_time, tz).isoformat(), "due_all_day": False}


async def propose_create_task(ctx: Ctx, a: CreateTaskArgs) -> Proposal:
    goal_id = ctx.resolve(a.goal, "goal")
    project_id = ctx.resolve(a.project, "project")
    data = _validate(
        TaskCreate,
        {
            "title": a.title,
            "description": a.description,
            "priority": a.priority or Priority.medium,
            "estimated_minutes": a.estimated_minutes,
            "goal_id": goal_id,
            "project_id": project_id,
            "source": Source.ai,
            **_due(a, ctx.tz),
        },
    )
    goal = (ctx.refs.data.get(a.goal.upper()) or {}).get("title") if a.goal else None
    return Proposal(
        summary=f"Create task “{data.title}”",
        payload=data.model_dump(mode="json", exclude_unset=True),
        preview=_rows(
            _row("Title", data.title),
            _row("Due", _when(a.due_date, a.due_time)),
            _row("Priority", data.priority.value),
            _row("Estimate", f"{a.estimated_minutes} min" if a.estimated_minutes else None),
            _row("Goal", goal or (a.goal if goal_id else None)),
            _row("Notes", a.description),
        ),
    )


async def apply_create_task(db: AsyncSession, user: users.User, action: Action) -> dict[str, Any]:
    t = await tasks.create_task(db, user, TaskCreate.model_validate(action.payload), Actor.ai)
    return _result("task", t.id, f"/tasks?task={t.id}", "Open task")


class UpdateTaskArgs(Args):
    task: str = Field(description="Task key, e.g. T3, from an earlier lookup.")
    title: str | None = None
    due_date: date | None = None
    due_time: time | None = None
    clear_due: bool = Field(False, description="Remove the due date.")
    priority: PriorityName | None = None
    status: Literal["backlog", "todo", "in_progress", "blocked", "completed"] | None = None
    estimated_minutes: int | None = Field(None, ge=1, le=6000)


def _fmt_due(v: datetime | None, all_day: bool, tz: str) -> str | None:
    if v is None:
        return None
    local = v.astimezone(ZoneInfo(tz))
    return f"{local:%a %d %b %Y}" + ("" if all_day else f", {local:%H:%M}")


async def propose_update_task(ctx: Ctx, a: UpdateTaskArgs) -> Proposal:
    task_id = ctx.resolve(a.task, "task")
    assert task_id is not None
    t = await tasks.get_task(ctx.db, ctx.user.id, task_id)
    patch: dict[str, Any] = {}
    diff: list[dict[str, Any]] = []

    def change(field: str, label: str, before: Any, after: Any, shown: tuple[Any, Any]) -> None:
        if after != before:
            patch[field] = after
            diff.append({"label": label, "before": shown[0], "after": shown[1]})

    if a.title is not None:
        change("title", "Title", t.title, a.title.strip(), (t.title, a.title.strip()))
    if a.priority is not None:
        change("priority", "Priority", t.priority.value, a.priority, (t.priority.value, a.priority))
    if a.status is not None:
        change("status", "Status", t.status.value, a.status, (t.status.value, a.status))
    if a.estimated_minutes is not None:
        change(
            "estimated_minutes",
            "Estimate",
            t.estimated_minutes,
            a.estimated_minutes,
            (
                f"{t.estimated_minutes} min" if t.estimated_minutes else None,
                f"{a.estimated_minutes} min",
            ),
        )
    before_due = _fmt_due(t.due_at, t.due_all_day, ctx.tz)
    if a.clear_due:
        if t.due_at is not None:
            patch.update(due_at=None, due_all_day=False)
            diff.append({"label": "Due", "before": before_due, "after": None})
    elif a.due_date is not None:
        due = _due(a, ctx.tz)
        after = datetime.fromisoformat(due["due_at"])
        if t.due_at is None or after != t.due_at or due["due_all_day"] != t.due_all_day:
            patch.update(due)
            diff.append(
                {"label": "Due", "before": before_due, "after": _when(a.due_date, a.due_time)}
            )
    if not patch:
        raise ToolError("That would change nothing; the task already looks like that.")
    data = _validate(TaskPatch, patch)
    return Proposal(
        summary=f"Update task “{t.title}”",
        payload=data.model_dump(mode="json", exclude_unset=True),
        preview=diff,
        target_id=t.id,
        target_version=_task_fingerprint(t),
    )


async def apply_update_task(db: AsyncSession, user: users.User, action: Action) -> dict[str, Any]:
    assert action.target_id is not None
    t = await tasks.update_task(
        db, user, action.target_id, TaskPatch.model_validate(action.payload), Actor.ai
    )
    return _result("task", t.id, f"/tasks?task={t.id}", "Open task")


def _task_fingerprint(t: Any) -> str:
    """What the proposal was made against: any edit to these, or a newer row, makes it
    stale. (updated_at alone misses edits made in the same transaction.)"""
    fields = [
        t.updated_at,
        t.title,
        t.description,
        t.status,
        t.priority,
        t.due_at,
        t.due_all_day,
        t.estimated_minutes,
        t.goal_id,
        t.project_id,
        t.deleted_at,
    ]
    return hashlib.sha256(repr(fields).encode()).hexdigest()


async def _task_version(db: AsyncSession, user: users.User, target: uuid.UUID) -> str | None:
    try:
        return _task_fingerprint(await tasks.get_task(db, user.id, target))
    except NotFound:
        return None


# --- create_note ------------------------------------------------------------------------


class CreateNoteArgs(Args):
    title: str | None = Field(None, description="Leave out to use the first line.")
    body: str = Field(description="Markdown.")
    kind: Literal["quick", "technical", "math", "paper", "book", "idea"] = "quick"


async def propose_create_note(ctx: Ctx, a: CreateNoteArgs) -> Proposal:
    data = _validate(NoteCreate, {"title": a.title, "body": a.body, "kind": NoteKind(a.kind)})
    first = a.body.strip().splitlines()[0] if a.body.strip() else ""
    return Proposal(
        summary=f"Create note “{data.title or first[:60] or 'Quick note'}”",
        payload=data.model_dump(mode="json", exclude_unset=True),
        preview=_rows(_row("Title", data.title), _row("Kind", a.kind), _row("Text", a.body[:400])),
    )


async def apply_create_note(db: AsyncSession, user: users.User, action: Action) -> dict[str, Any]:
    n = await notes.create_note(db, user, NoteCreate.model_validate(action.payload), Actor.ai)
    return _result("note", n.id, f"/notes/{n.id}", "Open note")


# --- log_expense ------------------------------------------------------------------------


class LogExpenseArgs(Args):
    amount: float = Field(gt=0, le=10_000_000, description="In rupees.")
    category: str | None = Field(None, description="An expense category name.")
    account: str | None = Field(None, description="Account name; default the first one.")
    note: str | None = None
    day: date | None = Field(None, description="Local date; default today.")


def _pick(items: list[Any], name: str | None) -> Any:
    if not name:
        return None
    wanted = name.strip().lower()
    exact = [i for i in items if i.name.lower() == wanted]
    if exact:
        return exact[0]
    partial = [i for i in items if wanted in i.name.lower() or i.name.lower() in wanted]
    return partial[0] if len(partial) == 1 else None


async def propose_log_expense(ctx: Ctx, a: LogExpenseArgs) -> Proposal:
    accounts = await finance.list_accounts(ctx.db, ctx.user)
    if not accounts:
        raise ToolError("The user has no accounts yet; they can add one under Finance first.")
    account = _pick(accounts, a.account) if a.account else accounts[0]
    if account is None:
        raise ToolError(
            f"No account called {a.account!r}. Accounts: {', '.join(x.name for x in accounts)}."
        )
    categories = [
        c for c in await finance.list_categories(ctx.db, ctx.user) if c.kind.value == "expense"
    ]
    category = _pick(categories, a.category)
    if a.category and category is None:
        raise ToolError(
            f"No expense category called {a.category!r}. "
            f"Categories: {', '.join(c.name for c in categories)}. Leave it out if none fits."
        )
    day = a.day or local_today(ctx.tz)
    data = _validate(
        TxnCreate,
        {
            "account_id": account.id,
            "kind": "expense",
            "amount_paise": round(a.amount * 100),
            "day": day,
            "category_id": category.id if category else None,
            "note": a.note,
        },
    )
    amount = f"₹{a.amount:,.2f}".replace(".00", "")
    return Proposal(
        summary=f"Log {amount} expense" + (f" ({category.name})" if category else ""),
        payload=data.model_dump(mode="json", exclude_unset=True),
        preview=_rows(
            _row("Amount", amount),
            _row("Category", category.name if category else None),
            _row("Account", account.name),
            _row("Day", f"{day:%a %d %b %Y}"),
            _row("Note", a.note),
        ),
    )


async def apply_log_expense(db: AsyncSession, user: users.User, action: Action) -> dict[str, Any]:
    t = await finance.create_transaction(
        db, user, TxnCreate.model_validate(action.payload), actor=Actor.ai
    )
    return _result("transaction", t.id, "/finance", "Open finance")


# --- log_workout ------------------------------------------------------------------------


class LogWorkoutArgs(Args):
    activity: Literal["run", "workout"]
    name: str | None = Field(None, description="For a workout, e.g. Swimming or Push day.")
    day: date | None = Field(None, description="Local date; default today.")
    start_time: time | None = Field(None, description="Local start time (workouts).")
    duration_minutes: int = Field(ge=1, le=1440)
    distance_km: float | None = Field(None, gt=0, le=500, description="Required for a run.")
    notes: str | None = None


async def propose_log_workout(ctx: Ctx, a: LogWorkoutArgs) -> Proposal:
    day = a.day or local_today(ctx.tz)
    if a.activity == "run":
        if a.distance_km is None:
            raise ToolError("A run needs distance_km.")
        data: BaseModel = _validate(
            RunCreate,
            {
                "day": day,
                "distance_m": round(a.distance_km * 1000),
                "duration_s": a.duration_minutes * 60,
                "notes": a.notes,
            },
        )
        summary = f"Log a {a.distance_km:g} km run"
        preview = _rows(
            _row("Day", f"{day:%a %d %b %Y}"),
            _row("Distance", f"{a.distance_km:g} km"),
            _row("Time", f"{a.duration_minutes} min"),
            _row("Notes", a.notes),
        )
    else:
        start = _aware(day, a.start_time or time(7, 0), ctx.tz)
        if start > utcnow():
            raise ToolError("Workouts are logged after the fact; that start is in the future.")
        data = _validate(
            WorkoutCreate,
            {
                "name": a.name,
                "started_at": start,
                "ended_at": start + timedelta(minutes=a.duration_minutes),
                "notes": a.notes,
            },
        )
        summary = f"Log workout “{a.name or 'Workout'}”"
        preview = _rows(
            _row("Name", a.name or "Workout"),
            _row("When", _when(day, a.start_time or time(7, 0))),
            _row("Length", f"{a.duration_minutes} min"),
            _row("Notes", a.notes),
        )
    return Proposal(
        summary=summary,
        payload={"activity": a.activity, **data.model_dump(mode="json", exclude_unset=True)},
        preview=preview,
    )


async def apply_log_workout(db: AsyncSession, user: users.User, action: Action) -> dict[str, Any]:
    payload = {k: v for k, v in action.payload.items() if k != "activity"}
    if action.payload.get("activity") == "run":
        r = await fitness.create_run(db, user, RunCreate.model_validate(payload), actor=Actor.ai)
        return _result("run", r.id, "/fitness", "Open fitness")
    w = await fitness.create_workout(
        db, user, WorkoutCreate.model_validate(payload), actor=Actor.ai
    )
    return _result("workout", w.id, f"/fitness/workouts/{w.id}", "Open workout")


# --- add_event --------------------------------------------------------------------------


class AddEventArgs(Args):
    title: str
    day: date = Field(description="Local date (the first one, when it repeats).")
    start_time: time | None = Field(None, description="Leave out for an all-day event.")
    duration_minutes: int | None = Field(None, ge=5, le=1440, description="Default 60.")
    repeat_weekly_on: list[Weekday] | None = Field(None, description="e.g. ['MO','TH'].")
    flexible: bool = Field(False, description="True if the planner may work around it.")
    location: str | None = None


async def propose_add_event(ctx: Ctx, a: AddEventArgs) -> Proposal:
    data: dict[str, Any] = {
        "title": a.title,
        "location": a.location,
        "flexibility": "flexible" if a.flexible else "fixed",
    }
    if a.start_time is None:
        data.update(all_day=True, start_date=a.day, end_date=a.day + timedelta(days=1))
    else:
        start = _aware(a.day, a.start_time, ctx.tz)
        data.update(start_at=start, end_at=start + timedelta(minutes=a.duration_minutes or 60))
    repeat = None
    if a.repeat_weekly_on:
        days = [d for d in WEEKDAYS if d in set(a.repeat_weekly_on)]
        data["recurrence_rule"] = f"FREQ=WEEKLY;BYDAY={','.join(days)}"
        repeat = "Every " + ", ".join(days)
    event = _validate(EventCreate, data)
    return Proposal(
        summary=f"Add “{event.title}” to the calendar",
        payload=event.model_dump(mode="json", exclude_unset=True),
        preview=_rows(
            _row("Title", event.title),
            _row(
                "When", (_when(a.day, a.start_time) or "") + ("" if a.start_time else " (all day)")
            ),
            _row("Length", f"{a.duration_minutes or 60} min" if a.start_time else None),
            _row("Repeats", repeat),
            _row("Where", a.location),
            _row("Flexible", "yes" if a.flexible else None),
        ),
    )


async def apply_add_event(db: AsyncSession, user: users.User, action: Action) -> dict[str, Any]:
    e = await calendar.create_event(db, user, EventCreate.model_validate(action.payload), Actor.ai)
    return _result("event", e.id, "/calendar", "Open calendar")


# --- add_habit --------------------------------------------------------------------------


class AddHabitArgs(Args):
    name: str
    schedule: Literal["daily", "weekly", "weekdays"] = Field(
        description="daily; weekly = any N days a week; weekdays = on listed days."
    )
    times_per_week: int | None = Field(None, ge=1, le=7, description="For weekly.")
    weekdays: list[Weekday] | None = Field(None, description="For weekdays.")
    goal: str | None = Field(None, description="Goal key it supports.")
    description: str | None = None


async def propose_add_habit(ctx: Ctx, a: AddHabitArgs) -> Proposal:
    goal_id = ctx.resolve(a.goal, "goal")
    data = _validate(
        HabitCreate,
        {
            "name": a.name,
            "description": a.description,
            "schedule": a.schedule,
            "times_per_week": a.times_per_week,
            "weekdays": [WEEKDAYS.index(d) for d in a.weekdays] if a.weekdays else None,
            "goal_id": goal_id,
        },
    )
    how = {
        "daily": "Every day",
        "weekly": f"{a.times_per_week} times a week",
        "weekdays": "On " + ", ".join(a.weekdays or []),
    }[a.schedule]
    goal = (ctx.refs.data.get(a.goal.upper()) or {}).get("title") if a.goal else None
    return Proposal(
        summary=f"Add habit “{data.name}”",
        payload=data.model_dump(mode="json", exclude_unset=True),
        preview=_rows(_row("Habit", data.name), _row("Schedule", how), _row("Goal", goal)),
    )


async def apply_add_habit(db: AsyncSession, user: users.User, action: Action) -> dict[str, Any]:
    h = await habits.create_habit(db, user, HabitCreate.model_validate(action.payload), Actor.ai)
    return _result("habit", h.id, "/habits", "Open habits")


# --- create_goal_draft (hands off to GoalPilot) ----------------------------------------


class GoalDraftArgs(Args):
    goal: str = Field(description="The goal in the user's words, with its deadline if any.")
    details: str | None = Field(None, description="Level, time available, constraints.")


async def propose_goal_draft(ctx: Ctx, a: GoalDraftArgs) -> Proposal:
    data = _validate(DecomposeRequest, {"prompt": a.goal, "details": a.details})
    return Proposal(
        summary=f"Plan a new goal with GoalPilot: “{data.prompt[:80]}”",
        payload=data.model_dump(mode="json", exclude_unset=True),
        preview=_rows(
            _row("Goal", data.prompt),
            _row("Details", data.details),
            _row("Next", "GoalPilot drafts milestones and tasks for you to review"),
        ),
    )


async def apply_goal_draft(db: AsyncSession, user: users.User, action: Action) -> dict[str, Any]:
    draft = await goalpilot.decompose(db, user, DecomposeRequest.model_validate(action.payload))
    return _result("goal_draft", draft.id, f"/goals/pilot?draft={draft.id}", "Review the draft")


# --- schedule_change (hands off to the planner) ----------------------------------------


class _KeepFree(BaseModel):
    kind: Literal["keep_free"]
    dates: list[date]
    start_time: time | None = None
    end_time: time | None = None


class _AddTime(BaseModel):
    kind: Literal["add_time"]
    goal: str = Field(description="Goal key.")
    minutes_per_day: int = Field(ge=15, le=720)
    dates: list[date]
    start_time: time | None = None
    end_time: time | None = None


class _LimitLoad(BaseModel):
    kind: Literal["limit_load"]
    goal: str = Field(description="Goal key.")
    max_minutes_per_day: int = Field(ge=0, le=720)
    dates: list[date]


class _FinishEarlier(BaseModel):
    kind: Literal["finish_earlier"]
    goal: str = Field(description="Goal key.")
    days: int = Field(ge=1, le=90)


Change = Annotated[_KeepFree | _AddTime | _LimitLoad | _FinishEarlier, Field(discriminator="kind")]


class ScheduleChangeArgs(Args):
    changes: list[Change] = Field(min_length=1, max_length=10)
    title: str | None = Field(None, description="Short name for the plan.")


def _describe(c: Any, ctx: Ctx) -> str:
    goal = (
        (ctx.refs.data.get(c.goal.upper()) or {}).get("title", c.goal) if hasattr(c, "goal") else ""
    )
    days = ", ".join(f"{d:%a %d %b}" for d in getattr(c, "dates", [])[:6])
    match c.kind:
        case "keep_free":
            return f"Keep free: {days}"
        case "add_time":
            return f"{c.minutes_per_day} min/day on {goal}: {days}"
        case "limit_load":
            return f"At most {c.max_minutes_per_day} min/day on {goal}: {days}"
        case _:
            return f"Finish {goal} {c.days} days earlier"


async def propose_schedule_change(ctx: Ctx, a: ScheduleChangeArgs) -> Proposal:
    out = []
    for c in a.changes:
        d = c.model_dump(mode="json")
        if "goal" in d:
            d["goal_id"] = str(ctx.resolve(d.pop("goal"), "goal"))
        out.append(d)
    data = _validate(ChangeRequest, {"changes": out, "title": a.title})
    return Proposal(
        summary="Re-plan the schedule" + (f": {a.title}" if a.title else ""),
        payload=data.model_dump(mode="json", exclude_unset=True),
        preview=[{"label": "Change", "value": _describe(c, ctx)} for c in a.changes]
        + [{"label": "Next", "value": "The planner prepares a proposal for you to review"}],
    )


async def apply_schedule_change(
    db: AsyncSession, user: users.User, action: Action
) -> dict[str, Any]:
    p = await planner_changes.propose_changes(
        db, user, ChangeRequest.model_validate(action.payload), Actor.ai
    )
    return _result("proposal", p.id, "/planner", "Review in the planner")


# --- registry ---------------------------------------------------------------------------


def _write(
    name: str,
    description: str,
    args: type[Args],
    propose: Callable[[Ctx, Any], Awaitable[Proposal]],
    apply: Callable[[AsyncSession, users.User, Action], Awaitable[dict[str, Any]]],
) -> Kind:
    async def run(ctx: Ctx, a: Any) -> Any:
        p = await propose(ctx, a)
        action = Action(
            user_id=ctx.user.id,
            conversation_id=ctx.conversation_id,
            kind=name,
            summary=p.summary,
            payload=p.payload,
            preview=p.preview,
            target_id=p.target_id,
            target_version=p.target_version,
        )
        ctx.db.add(action)
        await ctx.db.flush()
        ctx.proposed.append(action)
        return {
            "proposed": p.summary,
            "status": "Shown to the user as a card to approve. Nothing has changed yet.",
        }

    tool = Tool(
        name,
        description + " This only proposes: the user sees a card and approves it.",
        args,
        run,
        lambda a: f"Proposed: {name.replace('_', ' ')}",
    )
    return Kind(tool, apply)


KINDS: dict[str, Kind] = {
    k.tool.name: k
    for k in [
        _write(
            "create_task",
            "Propose a new task.",
            CreateTaskArgs,
            propose_create_task,
            apply_create_task,
        ),
        _write(
            "update_task",
            "Propose changes to an existing task (by key): title, due "
            "date, priority, status (completed to finish it) or estimate.",
            UpdateTaskArgs,
            propose_update_task,
            apply_update_task,
        ),
        _write(
            "create_note",
            "Propose a new markdown note.",
            CreateNoteArgs,
            propose_create_note,
            apply_create_note,
        ),
        _write(
            "log_expense",
            "Propose logging an expense in rupees.",
            LogExpenseArgs,
            propose_log_expense,
            apply_log_expense,
        ),
        _write(
            "log_workout",
            "Propose logging a run (distance and time) or a finished workout.",
            LogWorkoutArgs,
            propose_log_workout,
            apply_log_workout,
        ),
        _write(
            "add_event",
            "Propose a calendar event, optionally repeating weekly. Check "
            "free time with get_calendar first.",
            AddEventArgs,
            propose_add_event,
            apply_add_event,
        ),
        _write(
            "add_habit",
            "Propose a new habit to track.",
            AddHabitArgs,
            propose_add_habit,
            apply_add_habit,
        ),
        _write(
            "create_goal_draft",
            "Propose planning a new goal with GoalPilot, which "
            "drafts milestones and tasks for review.",
            GoalDraftArgs,
            propose_goal_draft,
            apply_goal_draft,
        ),
        _write(
            "schedule_change",
            "Propose re-planning: keep days free, add time to a goal, "
            "limit a goal's daily load, or finish a goal earlier. The planner turns it "
            "into a proposal to review.",
            ScheduleChangeArgs,
            propose_schedule_change,
            apply_schedule_change,
        ),
    ]
}
WRITE_TOOLS = [k.tool for k in KINDS.values()]
register(WRITE_TOOLS)


# --- approval ---------------------------------------------------------------------------


async def get_action(db: AsyncSession, user_id: uuid.UUID, action_id: uuid.UUID) -> Action:
    a = await db.get(Action, action_id, with_for_update=True)
    if a is None or a.user_id != user_id:
        raise NotFound("Action not found.", code="action_not_found")
    return a


def _undecided(a: Action) -> None:
    if a.status != ActionStatus.proposed:
        raise Conflict(f"This action is already {a.status.value}.", code="action_decided")


async def _decided(db: AsyncSession, user: users.User, a: Action) -> Action:
    await db.flush()
    await activity.record(
        db,
        user_id=user.id,
        entity_type="assistant_action",
        entity_id=a.id,
        action=ActivityAction.status_changed,
        actor=Actor.user,
        changes={"status": ["proposed", a.status.value], "kind": [None, a.kind]},
    )
    await db.refresh(a)
    return a


async def approve(db: AsyncSession, user: users.User, action_id: uuid.UUID) -> Action:
    """Apply a proposal with the owning module's service (actor `ai`). Refusals are kept on
    the action (`failed`, or `stale` with code `action_stale` for a changed target) rather
    than raised, so the card can say what happened."""
    a = await get_action(db, user.id, action_id)
    _undecided(a)
    a.decided_at = utcnow()
    if a.kind == "update_task" and a.target_id is not None:
        version = await _task_version(db, user, a.target_id)
        if version != a.target_version:
            a.status = ActionStatus.stale
            a.error = "The task changed (or was deleted) after this was proposed. Ask again."
            return await _decided(db, user, a)
    try:
        async with db.begin_nested():
            result = await KINDS[a.kind].apply(db, user, a)
    except AppError as exc:
        a.status, a.error = ActionStatus.failed, exc.detail
    else:
        a.status, a.result = ActionStatus.approved, result
    return await _decided(db, user, a)


async def reject(db: AsyncSession, user: users.User, action_id: uuid.UUID) -> Action:
    a = await get_action(db, user.id, action_id)
    _undecided(a)
    a.status, a.decided_at = ActionStatus.rejected, utcnow()
    return await _decided(db, user, a)
