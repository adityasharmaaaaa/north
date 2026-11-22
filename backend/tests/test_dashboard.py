from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from httpx import AsyncClient

Make = Callable[..., Any]
IST = ZoneInfo("Asia/Kolkata")


async def test_today_empty(client: AsyncClient) -> None:
    r = await client.get("/dashboard/today")
    body = r.json()
    assert body["timezone"] == "Asia/Kolkata"
    assert body["date"] == str(datetime.now(IST).date())
    assert body["progress"] == {"completed": 0, "total": 0}
    assert body["free_minutes_left"] == 0  # no availability windows yet
    assert [w["id"] for w in body["layout"]["widgets"]][:3] == ["briefing", "progress", "agenda"]


async def test_today_aggregates(client: AsyncClient, make: Make) -> None:
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    local = now.astimezone(IST)
    end_of_day = local.replace(hour=23, minute=59)
    room = (end_of_day - local).total_seconds() / 60

    goal = await make("goals", title="Fitness", horizon="quarterly", priority="high")
    await make("goals", title="Paused", horizon="annual", status="paused")
    await make("tasks", title="Late", due_at=(now - timedelta(days=2)).isoformat())
    await make("tasks", title="Soon", due_at=(now + timedelta(days=3)).isoformat())
    done = await make("tasks", title="Due today", due_at=end_of_day.isoformat(), goal_id=goal["id"])
    await client.patch(f"/tasks/{done['id']}", json={"status": "completed"})

    # A session logged today counts as focused time.
    await make(f"tasks/{done['id']}/sessions/log", actual_minutes=0 if room < 1 else 1)
    body = (await client.get("/dashboard/today")).json()

    assert [t["title"] for t in body["overdue"]] == ["Late"]
    assert "Soon" in [t["title"] for t in body["upcoming"]]
    assert body["progress"]["completed"] == 1 and body["progress"]["total"] >= 1
    assert [g["title"] for g in body["active_goals"]] == ["Fitness"]
    assert any(i["type"] == "due" and i["title"] == "Due today" for i in body["agenda"])
    assert body["focused_minutes"] >= 0


async def test_needs_review_on_dashboard(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="t")
    now = datetime.now(UTC)
    await make(
        f"tasks/{task['id']}/sessions",
        start_at=(now - timedelta(hours=3)).isoformat(),
        end_at=(now - timedelta(hours=2)).isoformat(),
    )
    body = (await client.get("/dashboard/today")).json()
    assert [s["task"]["title"] for s in body["needs_review"]] == ["t"]


async def test_layout_roundtrip(client: AsyncClient) -> None:
    layout = {"widgets": [{"id": "goals", "visible": True}, {"id": "agenda", "visible": False}]}
    r = await client.put("/dashboard/layout", json=layout)
    widgets = r.json()["widgets"]
    assert widgets[:2] == layout["widgets"]
    # Widgets the saved layout doesn't mention are appended, visible.
    assert {w["id"] for w in widgets} >= {"progress", "overdue", "needs_review"}
    assert (await client.get("/dashboard/layout")).json() == r.json()

    r = await client.put("/dashboard/layout", json={"widgets": [{"id": "nope"}]})
    assert r.status_code == 422
    r = await client.put("/dashboard/layout", json={"widgets": [{"id": "goals"}, {"id": "goals"}]})
    assert r.status_code == 422
