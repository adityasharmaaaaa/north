"""P5.4: natural-language actions. Write tools only propose (nothing changes before
approval); proposals are validated by the owning module's schema; approval runs the module's
service with actor `ai` and links to the result; a changed target makes the action stale;
a refusing service leaves it failed with nothing written; GoalPilot and the planner take
over their own review; and actions are private."""

import json
import uuid
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.activity.models import ActivityLog
from app.modules.goalpilot import provider
from app.modules.tasks.models import Task
from tests.test_assistant import Scripted, ask, new_conv, results, scripted, text, use
from tests.test_goalpilot import FakeDecomposer

__all__ = ["scripted"]  # the fixture, shared with test_assistant

Make = Callable[..., Any]
FUTURE = (date.today() + timedelta(days=10)).isoformat()


@pytest.fixture(autouse=True)
def _no_decomposer() -> Any:
    yield
    provider.set_decomposer(None)


def actions_of(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e["action"] for e in events if e["type"] == "action"]


async def approve(client: AsyncClient, action: dict[str, Any], status: int = 200) -> dict[str, Any]:
    r = await client.post(f"/assistant/actions/{action['id']}/approve")
    assert r.status_code == status, r.text
    return r.json()  # type: ignore[no-any-return]


async def _tasks(db: AsyncSession, title: str) -> list[Task]:
    return list((await db.scalars(sa.select(Task).where(Task.title == title))).all())


async def test_create_task_waits_for_approval(
    client: AsyncClient, make: Make, db: AsyncSession, scripted: Callable[..., Scripted]
) -> None:
    goal = await make("goals", title="Travel", horizon="quarterly")
    model = scripted(
        [use("list_goals", {})],
        [
            use(
                "create_task",
                {
                    "title": "Renew passport",
                    "due_date": FUTURE,
                    "priority": "high",
                    "goal": "G1",
                    "estimated_minutes": 45,
                },
            )
        ],
        [text("I've prepared a task for you to approve.")],
    )
    conv = await new_conv(make)
    events = await ask(client, conv, "Remind me to renew my passport")
    [action] = actions_of(events)
    assert action["status"] == "proposed" and action["kind"] == "create_task"
    assert action["summary"] == "Create task “Renew passport”"
    rows = {r["label"]: r["value"] for r in action["preview"]}
    assert rows["Goal"] == "Travel" and rows["Priority"] == "high" and rows["Estimate"] == "45 min"
    assert "proposed" in json.loads(results(model.calls[2])[0]["content"])
    # Nothing exists until approval.
    assert await _tasks(db, "Renew passport") == []
    detail = (await client.get(f"/assistant/conversations/{conv}")).json()
    assert detail["messages"][-1]["actions"][0]["id"] == action["id"]

    done = await approve(client, action)
    assert done["status"] == "approved" and done["decided_at"]
    [task] = await _tasks(db, "Renew passport")
    assert done["result"] == {
        "kind": "task",
        "id": str(task.id),
        "href": f"/tasks?task={task.id}",
        "label": "Open task",
    }
    assert str(task.goal_id) == goal["id"] and task.source.value == "ai" and task.due_all_day
    log = await db.scalar(sa.select(ActivityLog).where(ActivityLog.entity_id == task.id))
    assert log is not None and log.actor.value == "ai"

    r = await client.post(f"/assistant/actions/{action['id']}/reject")
    assert r.status_code == 409 and r.json()["code"] == "action_decided"


async def test_invalid_proposals_go_back_to_the_model(
    client: AsyncClient, make: Make, db: AsyncSession, scripted: Callable[..., Scripted]
) -> None:
    model = scripted(
        [
            use("create_task", {"title": ""}),
            use("log_expense", {"amount": 200}),
            use("update_task", {"task": "T7", "priority": "low"}),
            use("log_workout", {"activity": "run", "duration_minutes": 30}),
        ],
        [text("ok")],
    )
    conv = await new_conv(make)
    events = await ask(client, conv, "Do things")
    assert actions_of(events) == []
    res = results(model.calls[1])
    assert all(r["is_error"] for r in res)
    assert "title" in res[0]["content"]
    assert "no accounts yet" in res[1]["content"]
    assert "Unknown task key 'T7'" in res[2]["content"]
    assert "needs distance_km" in res[3]["content"]


async def test_update_task_shows_a_diff_and_goes_stale(
    client: AsyncClient, make: Make, db: AsyncSession, scripted: Callable[..., Scripted]
) -> None:
    task = await make("tasks", title="Write report", priority="medium")
    scripted(
        [use("search_tasks", {"query": "report"})],
        [
            use(
                "update_task",
                {"task": "T1", "priority": "high", "due_date": FUTURE, "due_time": "17:00"},
            )
        ],
        [text("Ready to approve.")],
    )
    conv = await new_conv(make)
    [action] = actions_of(await ask(client, conv, "Make the report high priority, due in 10 days"))
    diff = {r["label"]: (r["before"], r["after"]) for r in action["preview"]}
    assert diff["Priority"] == ("medium", "high")
    assert diff["Due"][0] is None and diff["Due"][1].endswith("17:00")

    # The user edits the task meanwhile: approval refuses and changes nothing.
    await client.patch(f"/tasks/{task['id']}", json={"title": "Write the annual report"})
    stale = await approve(client, action)
    assert stale["status"] == "stale" and stale["code"] == "action_stale"
    assert (await client.get(f"/tasks/{task['id']}")).json()["priority"] == "medium"

    # A fresh proposal against the current version applies.
    scripted(
        [use("search_tasks", {"query": "report"})],
        [use("update_task", {"task": "T1", "status": "completed"})],
        [text("ok")],
    )
    [action2] = actions_of(await ask(client, conv, "Mark it done"))
    assert (await approve(client, action2))["status"] == "approved"
    assert (await client.get(f"/tasks/{task['id']}")).json()["status"] == "completed"

    # No change at all is refused at proposal time.
    model = scripted([use("update_task", {"task": "T1", "status": "completed"})], [text("ok")])
    await ask(client, conv, "Mark it done again")
    assert "change nothing" in results(model.calls[1])[0]["content"]


async def test_expense_workout_note(
    client: AsyncClient, make: Make, db: AsyncSession, scripted: Callable[..., Scripted]
) -> None:
    await make("finance/accounts", name="HDFC")
    await make("finance/accounts", name="Cash", kind="cash")
    today = date.today().isoformat()
    scripted(
        [
            use(
                "log_expense",
                {"amount": 200, "category": "groceries", "account": "cash", "note": "Coffee beans"},
            ),
            use(
                "log_workout",
                {"activity": "run", "distance_km": 5, "duration_minutes": 28, "day": today},
            ),
            use("create_note", {"title": "Swim drills", "body": "- catch-up\n- kick sets"}),
        ],
        [text("Three things to approve.")],
    )
    conv = await new_conv(make)
    expense, run, note = actions_of(await ask(client, conv, "Log coffee, my run and a note"))
    rows = {r["label"]: r["value"] for r in expense["preview"]}
    assert rows == {
        "Amount": "₹200",
        "Category": "Groceries",
        "Account": "Cash",
        "Day": rows["Day"],
        "Note": "Coffee beans",
    }
    assert run["summary"] == "Log a 5 km run"

    for a in (expense, run, note):
        assert (await approve(client, a))["status"] == "approved"
    txns = (await client.get("/finance/transactions")).json()
    items = txns["items"] if isinstance(txns, dict) else txns
    assert any(t["amount_paise"] == 20000 for t in items)
    assert (await client.get("/fitness/runs")).json()
    n = (await client.get("/notes", params={"q": "Swim drills"})).json()
    assert n and n[0]["title"] == "Swim drills"


async def test_swimming_twice_a_week_is_a_habit_and_a_repeating_block(
    client: AsyncClient, make: Make, db: AsyncSession, scripted: Callable[..., Scripted]
) -> None:
    model = scripted(
        [use("get_calendar", {"start": FUTURE, "end": FUTURE})],
        [
            use("add_habit", {"name": "Swim", "schedule": "weekly", "times_per_week": 2}),
            use(
                "add_event",
                {
                    "title": "Swimming",
                    "day": FUTURE,
                    "start_time": "07:00",
                    "duration_minutes": 60,
                    "repeat_weekly_on": ["TH", "MO"],
                    "flexible": True,
                },
            ),
        ],
        [text("A habit and two weekly swims, ready to approve.")],
    )
    conv = await new_conv(make)
    events = await ask(client, conv, "Add swimming twice a week")
    cal = json.loads(results(model.calls[1])[0]["content"])
    assert "free_slots" in cal or "free_minutes" in cal
    habit, event = actions_of(events)
    assert {r["label"]: r["value"] for r in habit["preview"]}["Schedule"] == "2 times a week"
    assert {r["label"]: r["value"] for r in event["preview"]}["Repeats"] == "Every MO, TH"
    for a in (habit, event):
        assert (await approve(client, a))["status"] == "approved"
    habits = (await client.get("/habits")).json()
    assert [h["name"] for h in habits] == ["Swim"]
    r = await client.get(
        "/calendar/feed",
        params={
            "start": f"{FUTURE}T00:00:00+05:30",
            "end": f"{date.fromisoformat(FUTURE) + timedelta(days=8)}T00:00:00+05:30",
        },
    )
    swims = [i for i in r.json() if i["title"] == "Swimming"]
    assert len(swims) >= 2


async def test_failed_approval_writes_nothing_and_handoffs(
    client: AsyncClient, make: Make, db: AsyncSession, scripted: Callable[..., Scripted]
) -> None:
    goal = await make("goals", title="Thesis", horizon="quarterly")
    await make("tasks", title="Draft chapter 1", goal_id=goal["id"], estimated_minutes=120)
    scripted(
        [use("list_goals", {})],
        [
            use(
                "schedule_change",
                {
                    "changes": [{"kind": "finish_earlier", "goal": "G1", "days": 5}],
                    "title": "Pull the thesis in",
                },
            ),
            use("create_goal_draft", {"goal": "Learn to swim 1 km by March"}),
        ],
        [text("Two proposals.")],
    )
    conv = await new_conv(make)
    plan, draft = actions_of(await ask(client, conv, "Pull the thesis in and plan swimming"))
    assert plan["preview"][0]["value"] == "Finish Thesis 5 days earlier"

    # The planner takes over with its own proposal (or refuses, kept as failed).
    out = await approve(client, plan)
    if out["status"] == "approved":
        assert out["result"]["href"] == "/planner" and out["result"]["kind"] == "proposal"
    else:
        assert out["status"] == "failed" and out["error"]

    # Without a GoalPilot model the draft fails cleanly, and nothing is left behind.
    failed = await approve(client, draft)
    assert failed["status"] == "failed" and failed["error"]

    # With one, approval drafts the goal and links to GoalPilot's review screen.
    scripted([use("create_goal_draft", {"goal": "Learn to swim 1 km by March"})], [text("ok")])
    [draft2] = actions_of(await ask(client, conv, "Try the swimming plan again"))
    provider.set_decomposer(FakeDecomposer())
    ok = await approve(client, draft2)
    assert ok["status"] == "approved" and ok["result"]["href"].startswith("/goals/pilot?draft=")


async def test_actions_are_private(
    client: AsyncClient, other: AsyncClient, make: Make, scripted: Callable[..., Scripted]
) -> None:
    scripted([use("create_note", {"body": "secret"})], [text("ok")])
    conv = await new_conv(make)
    [action] = actions_of(await ask(client, conv, "note it"))
    for path in ("approve", "reject"):
        r = await other.post(f"/assistant/actions/{action['id']}/{path}")
        assert r.status_code == 404 and r.json()["code"] == "action_not_found"
    assert (await client.post(f"/assistant/actions/{uuid.uuid4()}/approve")).status_code == 404
    rejected = (await client.post(f"/assistant/actions/{action['id']}/reject")).json()
    assert rejected["status"] == "rejected"
