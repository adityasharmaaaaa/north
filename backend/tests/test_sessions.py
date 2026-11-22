from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from httpx import AsyncClient

Make = Callable[..., Any]


def at(hours: float) -> datetime:
    """An instant relative to now, rounded to the minute."""
    return (datetime.now(UTC) + timedelta(hours=hours)).replace(second=0, microsecond=0)


async def schedule(make: Make, task_id: str, start: float, end: float) -> dict[str, Any]:
    return await make(  # type: ignore[no-any-return]
        f"tasks/{task_id}/sessions", start_at=at(start).isoformat(), end_at=at(end).isoformat()
    )


async def window_feed(client: AsyncClient) -> list[dict[str, Any]]:
    r = await client.get(
        "/calendar/feed", params={"start": at(-48).isoformat(), "end": at(48).isoformat()}
    )
    return r.json()  # type: ignore[no-any-return]


async def test_schedule_creates_session_and_block(client: AsyncClient, make: Make) -> None:
    goal = await make("goals", title="Exam prep", horizon="monthly")
    task = await make("tasks", title="Revise calculus", goal_id=goal["id"])
    s = await schedule(make, task["id"], 2, 3)
    assert s["status"] == "planned" and s["calendar_event_id"]
    assert s["task"]["title"] == "Revise calculus" and s["goal"]["id"] == goal["id"]

    block = (await client.get(f"/calendar/events/{s['calendar_event_id']}")).json()
    assert block["kind"] == "work_block" and block["title"] is None
    assert block["flexibility"] == "flexible"

    items = [i for i in await window_feed(client) if i["type"] == "work_block"]
    assert [(i["title"], i["session_id"], i["goal"]["title"]) for i in items] == [
        ("Revise calculus", s["id"], "Exam prep")
    ]


async def test_rename_task_renames_block(client: AsyncClient, make: Make) -> None:
    """Invariant 1: blocks show the task's title through the join; nothing is copied."""
    task = await make("tasks", title="Old name")
    await schedule(make, task["id"], 1, 2)
    await client.patch(f"/tasks/{task['id']}", json={"title": "New name"})
    blocks = [i for i in await window_feed(client) if i["type"] == "work_block"]
    assert blocks[0]["title"] == "New name"


async def test_cannot_schedule_closed_task(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="t", status="completed")
    r = await client.post(
        f"/tasks/{task['id']}/sessions",
        json={"start_at": at(1).isoformat(), "end_at": at(2).isoformat()},
    )
    assert r.json()["code"] == "task_closed"


async def test_work_block_edits_are_restricted(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="t")
    s = await schedule(make, task["id"], 1, 2)
    eid = s["calendar_event_id"]
    r = await client.patch(f"/calendar/events/{eid}", json={"title": "copied title"})
    assert r.json()["code"] == "work_block_field"
    r = await client.patch(f"/calendar/events/{eid}", json={"recurrence_rule": "FREQ=DAILY"})
    assert r.json()["code"] == "work_block_field"
    # Dragging a block moves the session's planned time.
    r = await client.patch(f"/calendar/events/{eid}", json={"start_at": at(5).isoformat()})
    assert r.status_code == 200
    moved = (await client.get(f"/sessions/{s['id']}")).json()
    assert datetime.fromisoformat(moved["planned_start_at"]) == at(5)
    assert datetime.fromisoformat(moved["planned_end_at"]) == at(6)
    # Blocks are deleted through their session, not directly.
    r = await client.delete(f"/calendar/events/{eid}")
    assert r.json()["code"] == "work_block_owned_by_session"


async def test_complete_planned_session_uses_planned_slot(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="t")
    s = await schedule(make, task["id"], -3, -2)
    r = await client.patch(f"/sessions/{s['id']}", json={"status": "completed"})
    done = r.json()
    assert done["actual_minutes"] == 60
    assert done["actual_start_at"] == done["planned_start_at"]


async def test_partial_needs_minutes(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="t")
    s = await schedule(make, task["id"], -3, -2)
    r = await client.patch(f"/sessions/{s['id']}", json={"status": "partial"})
    assert r.json()["code"] == "actual_minutes_required"
    r = await client.patch(f"/sessions/{s['id']}", json={"status": "partial", "actual_minutes": 25})
    assert r.json()["actual_minutes"] == 25


async def test_start_then_complete(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="t")
    s = await schedule(make, task["id"], 0, 1)
    started = (await client.patch(f"/sessions/{s['id']}", json={"status": "in_progress"})).json()
    assert started["actual_start_at"] is not None
    done = (await client.patch(f"/sessions/{s['id']}", json={"status": "completed"})).json()
    assert done["actual_end_at"] is not None and done["actual_minutes"] is not None
    # Back to planned clears actuals.
    back = (await client.patch(f"/sessions/{s['id']}", json={"status": "planned"})).json()
    assert back["actual_minutes"] is None and back["actual_start_at"] is None


async def test_log_time(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="t")
    s = await make(f"tasks/{task['id']}/sessions/log", actual_minutes=40, notes="flow")
    assert s["calendar_event_id"] is None and s["status"] == "completed"
    assert s["actual_minutes"] == 40 and s["actual_start_at"] is not None
    s2 = await make(
        f"tasks/{task['id']}/sessions/log",
        actual_start_at=at(-2).isoformat(),
        actual_end_at=at(-1.5).isoformat(),
        status="partial",
    )
    assert s2["actual_minutes"] == 30
    r = await client.patch(f"/sessions/{s['id']}", json={"status": "planned"})
    assert r.json()["code"] == "planned_requires_block"
    r = await client.post(f"/tasks/{task['id']}/sessions/log", json={})
    assert r.status_code == 422


async def test_delete_only_planned(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="t")
    s = await schedule(make, task["id"], 1, 2)
    done = await schedule(make, task["id"], -2, -1)
    await client.patch(f"/sessions/{done['id']}", json={"status": "completed"})
    r = await client.delete(f"/sessions/{done['id']}")
    assert r.json()["code"] == "session_not_deletable"
    assert (await client.delete(f"/sessions/{s['id']}")).status_code == 204
    assert (await client.get(f"/calendar/events/{s['calendar_event_id']}")).status_code == 404


async def test_needs_review(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="t")
    past = await schedule(make, task["id"], -3, -2)
    await schedule(make, task["id"], 2, 3)
    r = await client.get("/sessions", params={"needs_review": True})
    assert [s["id"] for s in r.json()] == [past["id"]]
    assert r.json()[0]["needs_review"] is True
    await client.patch(f"/sessions/{past['id']}", json={"status": "missed"})
    assert (await client.get("/sessions", params={"needs_review": True})).json() == []


async def test_planned_vs_actual_minutes(client: AsyncClient, make: Make) -> None:
    """Invariant 2: planned = block durations, actual = session minutes; both computed."""
    goal = await make("goals", title="G", horizon="monthly")
    ms = await make(f"goals/{goal['id']}/milestones", title="M")
    task = await make("tasks", title="t", milestone_id=ms["id"])
    a = await schedule(make, task["id"], -4, -3)
    await schedule(make, task["id"], 2, 3.5)
    await client.patch(f"/sessions/{a['id']}", json={"status": "partial", "actual_minutes": 45})
    await make(f"tasks/{task['id']}/sessions/log", actual_minutes=20)

    t = (await client.get(f"/tasks/{task['id']}")).json()
    assert (t["planned_minutes"], t["actual_minutes"]) == (150, 65)
    assert len(t["sessions"]) == 3 and t["future_planned_sessions"] == 1
    g = (await client.get(f"/goals/{goal['id']}")).json()
    assert (g["planned_minutes"], g["actual_minutes"]) == (150, 65)
    m = g["milestones"][0]
    assert (m["planned_minutes"], m["actual_minutes"]) == (150, 65)


async def test_complete_task_can_cancel_future_sessions(client: AsyncClient, make: Make) -> None:
    """Invariant 8."""
    task = await make("tasks", title="t")
    past = await schedule(make, task["id"], -3, -2)
    future = await schedule(make, task["id"], 3, 4)
    r = await client.patch(
        f"/tasks/{task['id']}", json={"status": "completed", "cancel_future_sessions": True}
    )
    assert r.json()["future_planned_sessions"] == 0
    ids = [s["id"] for s in r.json()["sessions"]]
    assert past["id"] in ids and future["id"] not in ids
    assert (await client.get(f"/sessions/{future['id']}")).status_code == 404


async def test_complete_task_keeps_future_sessions_without_flag(
    client: AsyncClient, make: Make
) -> None:
    task = await make("tasks", title="t")
    await schedule(make, task["id"], 3, 4)
    r = await client.patch(f"/tasks/{task['id']}", json={"status": "completed"})
    assert r.json()["future_planned_sessions"] == 1


async def test_delete_task_removes_future_keeps_past(client: AsyncClient, make: Make) -> None:
    """Invariant 9."""
    task = await make("tasks", title="t")
    past = await schedule(make, task["id"], -3, -2)
    await client.patch(f"/sessions/{past['id']}", json={"status": "completed"})
    future = await schedule(make, task["id"], 3, 4)
    await client.delete(f"/tasks/{task['id']}")
    assert (await client.get(f"/sessions/{past['id']}")).status_code == 200
    assert (await client.get(f"/sessions/{future['id']}")).status_code == 404
    titles = [i["title"] for i in await window_feed(client) if i["type"] == "work_block"]
    assert titles == ["t"]  # history still shows what was worked on


async def test_due_dates_are_virtual_feed_items(client: AsyncClient, make: Make) -> None:
    """Invariant 3: deadlines are never calendar events."""
    task = await make("tasks", title="Submit essay", due_at=at(5).isoformat())
    items = await window_feed(client)
    due = [i for i in items if i["type"] == "due"]
    assert [(d["title"], d["virtual"], d["task_id"]) for d in due] == [
        ("Submit essay", True, task["id"])
    ]
    assert not [i for i in items if i["type"] == "event"]
