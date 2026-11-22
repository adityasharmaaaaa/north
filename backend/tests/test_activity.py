from collections.abc import Callable
from typing import Any

from httpx import AsyncClient

Make = Callable[..., Any]


async def test_writes_are_audited(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="t")
    await client.patch(f"/tasks/{task['id']}", json={"title": "renamed"})
    await client.patch(f"/tasks/{task['id']}", json={"status": "completed"})
    r = await client.get("/activity", params={"entity_type": "task", "entity_id": task["id"]})
    items = r.json()["items"]
    assert [i["action"] for i in items] == ["status_changed", "updated", "created"]
    assert items[1]["changes"]["title"] == ["t", "renamed"]
    assert all(i["actor"] == "user" for i in items)


async def test_recurring_spawn_is_system_actor(client: AsyncClient, make: Make) -> None:
    task = await make(
        "tasks", title="r", due_at="2026-01-01T10:00:00+05:30", recurrence_rule="FREQ=DAILY"
    )
    r = await client.patch(f"/tasks/{task['id']}", json={"status": "completed"})
    nxt = r.json()["next_instance_id"]
    items = (await client.get("/activity", params={"entity_id": nxt})).json()["items"]
    assert items[0]["actor"] == "system"


async def test_activity_pagination(client: AsyncClient, make: Make) -> None:
    for i in range(5):
        await make("tasks", title=f"t{i}")
    r = (await client.get("/activity", params={"limit": 3})).json()
    assert len(r["items"]) == 3 and r["next_cursor"]
    r2 = (await client.get("/activity", params={"limit": 3, "cursor": r["next_cursor"]})).json()
    assert len(r2["items"]) == 2 and r2["next_cursor"] is None


async def test_sessions_and_events_are_audited(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="t")
    s = await make(
        f"tasks/{task['id']}/sessions",
        start_at="2030-01-01T10:00:00Z",
        end_at="2030-01-01T11:00:00Z",
    )
    types = {i["entity_type"] for i in (await client.get("/activity")).json()["items"]}
    assert {"task", "work_session", "calendar_event"} <= types
    assert s["id"]
