"""Natural-language scheduling: "keep Sundays free", "move today's C++ session to tomorrow",
"what if I take two days off?".

The model only *reads* the command, into structured changes that refer to goals, tasks and
sessions by short keys from the context it was shown. Pure code (`command.py`) checks and
maps them; the planner validates them and the engine decides the times. A change becomes a
normal pending proposal that the user approves on the planner; a what-if is simulated and
never stored."""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.time import local_midnight, local_today, utcnow
from app.modules.goalpilot import provider
from app.modules.goalpilot.command import Keys, normalize_command
from app.modules.goalpilot.models import AiRun
from app.modules.goalpilot.schemas import CommandOut, CommandRequest
from app.modules.goals import service as goals
from app.modules.planner import changes, whatif
from app.modules.planner.schemas import ChangeRequest, WhatIfRequest
from app.modules.tasks.models import Task
from app.modules.users import service as users
from app.shared.enums import Actor, GoalStatus, TaskStatus

KIND = "schedule_command"
MAX_ITEMS = 60

SYSTEM_PROMPT = """\
You are the scheduling assistant inside a personal planner. The user types one command or \
question about their schedule. You do not schedule anything yourself: you translate the \
command into structured changes, and a deterministic planner validates them, picks the \
exact times and shows the user a proposal to approve.

The context lists the user's goals (g1 …), open tasks (t1 …) and upcoming planned work \
sessions (s1 …) with their local times, plus today's date and the next days by weekday. \
Refer to things only by these keys. Match loosely by meaning: "C++" matches a goal or task \
about C++; "today's C++ session" is the session on today's date whose task or goal is C++.

intent = "change" when the user wants their schedule changed. Use these kinds:
- keep_free: keep whole days (or a time range on them) free. "Keep Sundays free" → every \
Sunday in the listed days. "Take tomorrow evening off" → tomorrow with start_time 17:00.
- move_sessions: move specific sessions (session_keys) to one date in `dates`, optionally \
within start_time/end_time.
- add_time: give a goal (goal_key) or specific tasks (task_keys) minutes_per_day on each of \
`dates`, optionally inside start_time/end_time. "Every morning" means 06:00 to 12:00, \
"afternoon" 12:00 to 17:00, "evening" 17:00 to 22:00. "Every morning" / "daily" covers every \
listed day; "five days a week" means the next five weekdays (Mon to Fri) in the listed days.
- limit_load: at most minutes_per_day of a goal's work on `dates` ("reduce my project \
workload next week" → a clearly lower cap such as 60, on next week's dates; 0 means none).
- finish_earlier: finish a goal `days` earlier than its target date.
One command may need several changes ("exams next week, reduce project work and keep \
Saturday free" → limit_load + keep_free).

intent = "what_if" for hypothetical questions or questions about where time goes \
("what happens if I add ten hours of C++ a week", "can I finish these goals before their \
deadlines", "how much more time would I need", "which goal takes the most time", "what if I \
take two days off"). Fill what_if: days_off, extra_work (label + minutes_per_week), \
finish_earlier_days, and goal_keys for the goals asked about (empty = all).

intent = "unsupported" when the command needs something the kinds above cannot express \
(creating new recurring events, editing tasks, anything outside scheduling), or refers to \
something not in the context. Say why in `note`, briefly, and suggest what the user could \
ask instead. If only part of a command can be expressed, do that part and explain the rest \
in `note`.

Dates are YYYY-MM-DD in the user's timezone, only within the listed days. Times are HH:MM \
(24h). `summary` restates what you understood in one short sentence, in the user's terms, \
without keys."""


def _local(dt: datetime, tz: ZoneInfo) -> str:
    return dt.astimezone(tz).strftime("%Y-%m-%d %a %H:%M")


async def command_context(
    db: AsyncSession, user: users.User, days: int
) -> tuple[dict[str, object], Keys]:
    """What the model sees: names, dates and short keys. No ids, email or other personal
    details; the keys map back to ids only on the server."""
    tz_name = user.timezone
    tz = ZoneInfo(tz_name)
    now = utcnow()
    today = local_today(tz_name, now)
    end = local_midnight(today + timedelta(days=days), tz_name)
    keys = Keys()

    goal_rows = (await goals.list_goals(db, user, status=[GoalStatus.active]))[:MAX_ITEMS]
    goal_key = {}
    goal_ctx = []
    for n, g in enumerate(goal_rows, 1):
        k = f"g{n}"
        keys.goals[k], goal_key[g.id] = g.id, k
        goal_ctx.append(
            {
                "key": k,
                "title": g.title,
                "target_date": g.target_date.isoformat() if g.target_date else None,
                "priority": g.priority.value,
            }
        )

    task_rows = (
        await db.scalars(
            sa.select(Task)
            .where(
                Task.user_id == user.id,
                Task.deleted_at.is_(None),
                Task.status.in_((TaskStatus.todo, TaskStatus.in_progress)),
            )
            .order_by(Task.due_at.asc().nulls_last(), Task.sort_key)
            .limit(MAX_ITEMS)
        )
    ).all()
    task_ctx = []
    for n, t in enumerate(task_rows, 1):
        k = f"t{n}"
        keys.tasks[k] = t.id
        task_ctx.append(
            {
                "key": k,
                "title": t.title,
                "goal": goal_key.get(t.goal_id) if t.goal_id else None,
                "estimated_minutes": t.estimated_minutes,
                "due": t.due_at.astimezone(tz).date().isoformat() if t.due_at else None,
            }
        )

    upcoming = (await changes.upcoming_sessions(db, user.id, now, end))[:MAX_ITEMS]
    session_ctx = []
    for n, u in enumerate(upcoming, 1):
        k = f"s{n}"
        keys.sessions[k] = u.session_id
        session_ctx.append(
            {
                "key": k,
                "task": u.task.title,
                "goal": goal_key.get(u.task.goal_id) if u.task.goal_id else None,
                "start": _local(u.start, tz),
                "end": _local(u.end, tz)[-5:],
                "fixed": u.fixed,
            }
        )

    context: dict[str, object] = {
        "today": today.isoformat(),
        "now": _local(now, tz),
        "timezone": tz_name,
        "days": [
            f"{(today + timedelta(days=i)).isoformat()} {(today + timedelta(days=i)):%A}"
            for i in range(days)
        ],
        "goals": goal_ctx,
        "tasks": task_ctx,
        "sessions": session_ctx,
    }
    return context, keys


async def run_command(db: AsyncSession, user: users.User, req: CommandRequest) -> CommandOut:
    interpreter = provider.get_interpreter()
    text = " ".join(req.text.split())
    context, keys = await command_context(db, user, req.days)
    message = "\n".join(
        [
            "<context>",
            json.dumps(context, indent=1, ensure_ascii=False),
            "</context>",
            "",
            "<command>",
            text,
            "</command>",
        ]
    )
    result = await interpreter.interpret(SYSTEM_PROMPT, message)
    db.add(
        AiRun(
            user_id=user.id,
            kind=KIND,
            provider=result.provider,
            model=result.model,
            input={"text": text, "context": context},
            output=result.command.model_dump(mode="json"),
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            duration_ms=result.duration_ms,
            request_id=result.request_id,
        )
    )
    await db.flush()

    cmd = result.command
    today = local_today(user.timezone)
    norm = normalize_command(cmd, keys, today, req.days, title=f"“{text}”")
    summary = cmd.summary.strip() or text
    try:
        # A change the planner refuses (a session that can't move, say) is reported, and the
        # audit row above is kept.
        async with db.begin_nested():
            if isinstance(norm.request, ChangeRequest):
                proposal = await changes.propose_changes(db, user, norm.request, actor=Actor.ai)
                return CommandOut(
                    intent="change", summary=summary, notes=norm.notes, proposal_id=proposal.id
                )
            if isinstance(norm.request, WhatIfRequest):
                out = await whatif.what_if(db, user, norm.request)
                return CommandOut(
                    intent="what_if",
                    summary=summary,
                    notes=norm.notes,
                    what_if_request=norm.request,
                    what_if=out,
                )
    except AppError as exc:
        return CommandOut(intent="unsupported", summary=summary, notes=[*norm.notes, exc.detail])
    return CommandOut(
        intent="unsupported",
        summary=summary,
        notes=norm.notes or ["That isn't something the planner can do yet."],
    )
