from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from httpx import AsyncClient

Make = Callable[..., Any]
IST = ZoneInfo("Asia/Kolkata")


async def test_task_crud(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="Write tests", priority="high", estimated_minutes=45)
    assert task["status"] == "todo"
    assert task["sort_key"]
    r = await client.patch(f"/tasks/{task['id']}", json={"title": "Write more tests"})
    assert r.json()["title"] == "Write more tests"
    r = await client.patch(f"/tasks/{task['id']}", json={"title": None})
    assert r.json()["code"] == "null_not_allowed"
    assert (await client.delete(f"/tasks/{task['id']}")).status_code == 204
    assert (await client.get(f"/tasks/{task['id']}")).status_code == 404


async def test_completion_sets_completed_at(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="t")
    r = await client.patch(f"/tasks/{task['id']}", json={"status": "completed"})
    assert r.json()["completed_at"] is not None
    r = await client.patch(f"/tasks/{task['id']}", json={"status": "todo"})
    assert r.json()["completed_at"] is None


async def test_blocked_reason_cleared_when_unblocked(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="t", status="blocked", blocked_reason="waiting on API")
    assert task["blocked_reason"] == "waiting on API"
    r = await client.patch(f"/tasks/{task['id']}", json={"status": "in_progress"})
    assert r.json()["blocked_reason"] is None


async def test_milestone_goal_linkage(client: AsyncClient, make: Make) -> None:
    g1 = await make("goals", title="G1", horizon="annual")
    g2 = await make("goals", title="G2", horizon="annual")
    m1 = await make(f"goals/{g1['id']}/milestones", title="M1")
    r = await client.post(
        "/tasks", json={"title": "x", "goal_id": g2["id"], "milestone_id": m1["id"]}
    )
    assert r.json()["code"] == "milestone_goal_mismatch"

    task = await make("tasks", title="x", milestone_id=m1["id"])
    assert task["goal"]["title"] == "G1"
    assert task["milestone_title"] == "M1"
    # Moving the task to another goal drops the old goal's milestone.
    r = await client.patch(f"/tasks/{task['id']}", json={"goal_id": g2["id"]})
    assert r.json()["goal_id"] == g2["id"] and r.json()["milestone_id"] is None


async def test_subtasks_and_cycles(client: AsyncClient, make: Make) -> None:
    parent = await make("tasks", title="parent")
    child = await make("tasks", title="child", parent_task_id=parent["id"])
    grandchild = await make("tasks", title="grandchild", parent_task_id=child["id"])
    r = await client.patch(f"/tasks/{parent['id']}", json={"parent_task_id": grandchild["id"]})
    assert r.json()["code"] == "task_cycle"

    detail = (await client.get(f"/tasks/{parent['id']}")).json()
    assert [s["id"] for s in detail["subtasks"]] == [child["id"]]
    assert detail["subtask_count"] == 1
    assert (await client.get(f"/tasks/{child['id']}")).json()["parent"]["id"] == parent["id"]

    # Deleting the parent deletes the whole subtree.
    await client.delete(f"/tasks/{parent['id']}")
    assert (await client.get(f"/tasks/{grandchild['id']}")).status_code == 404


async def test_dependencies(client: AsyncClient, make: Make) -> None:
    a = await make("tasks", title="a")
    b = await make("tasks", title="b")
    c = await make("tasks", title="c")
    await client.post(f"/tasks/{a['id']}/dependencies", json={"depends_on_task_id": b["id"]})
    await client.post(f"/tasks/{b['id']}/dependencies", json={"depends_on_task_id": c["id"]})
    r = await client.post(f"/tasks/{c['id']}/dependencies", json={"depends_on_task_id": a["id"]})
    assert r.json()["code"] == "task_dependency_cycle"
    detail = (await client.get(f"/tasks/{b['id']}")).json()
    assert [d["id"] for d in detail["dependencies"]] == [c["id"]]
    assert [d["id"] for d in detail["dependents"]] == [a["id"]]
    r = await client.delete(f"/tasks/{a['id']}/dependencies/{b['id']}")
    assert r.status_code == 204


async def test_tags(client: AsyncClient, make: Make) -> None:
    tag = await make("tags", name="deep")
    task = await make("tasks", title="t", tag_ids=[tag["id"]])
    assert [t["name"] for t in task["tags"]] == ["deep"]
    listed = (await client.get("/tasks", params={"tag": tag["id"]})).json()["items"]
    assert [t["id"] for t in listed] == [task["id"]]
    r = await client.patch(f"/tasks/{task['id']}", json={"tag_ids": []})
    assert r.json()["tags"] == []


async def test_kanban_move_orders_within_column(client: AsyncClient, make: Make) -> None:
    a = await make("tasks", title="a")
    b = await make("tasks", title="b")
    c = await make("tasks", title="c")

    async def column(status: str) -> list[str]:
        r = await client.get("/tasks", params={"status": status})
        return [t["title"] for t in r.json()["items"]]

    assert await column("todo") == ["a", "b", "c"]
    await client.post(f"/tasks/{c['id']}/move", json={"status": "todo", "before_id": a["id"]})
    assert await column("todo") == ["c", "a", "b"]
    await client.post(f"/tasks/{c['id']}/move", json={"status": "todo", "after_id": a["id"]})
    assert await column("todo") == ["a", "c", "b"]
    r = await client.post(f"/tasks/{a['id']}/move", json={"status": "in_progress"})
    assert r.json()["status"] == "in_progress"
    assert await column("todo") == ["c", "b"]
    r = await client.post(
        f"/tasks/{b['id']}/move", json={"status": "in_progress", "after_id": c["id"]}
    )
    assert r.json()["code"] == "invalid_move"


async def test_filters_search_and_overdue(client: AsyncClient, make: Make) -> None:
    now = datetime.now(UTC)
    await make("tasks", title="Overdue report", due_at=(now - timedelta(hours=2)).isoformat())
    await make("tasks", title="Future essay", due_at=(now + timedelta(days=3)).isoformat())
    await make("tasks", title="No date", priority="critical")

    async def titles(**params: Any) -> list[str]:
        r = await client.get("/tasks", params=params)
        return sorted(t["title"] for t in r.json()["items"])

    assert await titles(overdue=True) == ["Overdue report"]
    assert await titles(q="essay") == ["Future essay"]
    assert await titles(q="%") == []  # LIKE wildcards are escaped
    assert await titles(priority="critical") == ["No date"]
    in3 = (now + timedelta(days=3)).astimezone(IST).date()
    assert await titles(due_from=str(in3), due_to=str(in3)) == ["Future essay"]
    items = (await client.get("/tasks", params={"order": "due"})).json()["items"]
    assert items[0]["title"] == "Overdue report" and items[0]["overdue"] is True


async def test_all_day_due_is_local_midnight_and_not_overdue_today(make: Make) -> None:
    today = datetime.now(IST).date()
    task = await make("tasks", title="t", due_at=f"{today}T15:00:00+05:30", due_all_day=True)
    due = datetime.fromisoformat(task["due_at"]).astimezone(IST)
    assert (due.date(), due.hour, due.minute) == (today, 0, 0)
    assert task["overdue"] is False


async def test_pagination(client: AsyncClient, make: Make) -> None:
    for i in range(5):
        await make("tasks", title=f"t{i}")
    r = (await client.get("/tasks", params={"limit": 2})).json()
    assert len(r["items"]) == 2 and r["next_cursor"]
    seen = [t["title"] for t in r["items"]]
    while r["next_cursor"]:
        r = (await client.get("/tasks", params={"limit": 2, "cursor": r["next_cursor"]})).json()
        seen += [t["title"] for t in r["items"]]
    assert seen == [f"t{i}" for i in range(5)]


async def test_recurring_task_spawns_next_instance_once(client: AsyncClient, make: Make) -> None:
    due = datetime.now(IST).replace(hour=20, minute=0, second=0, microsecond=0)
    task = await make(
        "tasks", title="Weekly review", due_at=due.isoformat(), recurrence_rule="FREQ=WEEKLY"
    )
    r = await client.patch(f"/tasks/{task['id']}", json={"status": "completed"})
    nxt_id = r.json()["next_instance_id"]
    assert nxt_id
    nxt = (await client.get(f"/tasks/{nxt_id}")).json()
    assert nxt["recurrence_parent_id"] == task["id"]
    assert datetime.fromisoformat(nxt["due_at"]) > datetime.now(UTC)
    assert datetime.fromisoformat(nxt["due_at"]).astimezone(IST).hour == 20

    # Reopening and completing again does not spawn a duplicate.
    await client.patch(f"/tasks/{task['id']}", json={"status": "todo"})
    r = await client.patch(f"/tasks/{task['id']}", json={"status": "completed"})
    assert r.json()["next_instance_id"] == nxt_id


async def test_recurrence_requires_due_and_valid_rule(client: AsyncClient) -> None:
    r = await client.post("/tasks", json={"title": "x", "recurrence_rule": "FREQ=DAILY"})
    assert r.json()["code"] == "recurrence_requires_due"
    r = await client.post(
        "/tasks",
        json={"title": "x", "recurrence_rule": "FREQ=SECONDLY", "due_at": "2026-01-01T00:00Z"},
    )
    assert r.json()["code"] == "invalid_recurrence"


async def test_history(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="done thing")
    await client.patch(f"/tasks/{task['id']}", json={"status": "completed"})
    today = datetime.now(IST).date()
    r = await client.get("/tasks/history", params={"from": str(today), "to": str(today)})
    assert [t["title"] for t in r.json()] == ["done thing"]
    yesterday = today - timedelta(days=1)
    r = await client.get("/tasks/history", params={"from": str(yesterday), "to": str(yesterday)})
    assert r.json() == []
    assert isinstance(date.fromisoformat(str(today)), date)
