from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from httpx import AsyncClient

Make = Callable[..., Any]


async def test_goal_crud_and_defaults(client: AsyncClient, make: Make) -> None:
    goal = await make("goals", title="Learn Rust", horizon="quarterly")
    assert goal["status"] == "active"
    assert goal["start_date"]  # defaults to today in the user's timezone
    assert goal["progress"] == 0
    assert goal["milestones"] == []

    r = await client.patch(f"/goals/{goal['id']}", json={"status": "completed"})
    assert r.json()["completed_at"] is not None
    assert r.json()["progress"] == 1.0
    r = await client.patch(f"/goals/{goal['id']}", json={"status": "active"})
    assert r.json()["completed_at"] is None

    assert (await client.delete(f"/goals/{goal['id']}")).status_code == 204
    assert (await client.get(f"/goals/{goal['id']}")).status_code == 404
    assert (await client.get("/goals")).json() == []


async def test_goal_validation(client: AsyncClient, make: Make) -> None:
    r = await client.post(
        "/goals", json={"title": "Save", "horizon": "annual", "progress_mode": "metric"}
    )
    assert r.status_code == 422
    r = await client.post(
        "/goals",
        json={
            "title": "x",
            "horizon": "annual",
            "start_date": "2026-05-01",
            "target_date": "2026-04-01",
        },
    )
    assert r.json()["code"] == "invalid_dates"


async def test_metric_goal_progress(make: Make) -> None:
    goal = await make(
        "goals",
        title="Save 1L",
        horizon="annual",
        progress_mode="metric",
        metric_unit="INR",
        metric_start=0,
        metric_target=100000,
        metric_current=40000,
    )
    assert goal["progress"] == 0.4


async def test_parent_cycle_rejected(client: AsyncClient, make: Make) -> None:
    a = await make("goals", title="A", horizon="annual")
    b = await make("goals", title="B", horizon="quarterly", parent_goal_id=a["id"])
    c = await make("goals", title="C", horizon="monthly", parent_goal_id=b["id"])
    r = await client.patch(f"/goals/{a['id']}", json={"parent_goal_id": c["id"]})
    assert r.status_code == 422
    assert r.json()["code"] == "goal_cycle"
    detail = (await client.get(f"/goals/{a['id']}")).json()
    assert [g["id"] for g in detail["children"]] == [b["id"]]
    top = (await client.get("/goals", params={"top_level": True})).json()
    assert [g["id"] for g in top] == [a["id"]]


async def test_dependencies_and_cycles(client: AsyncClient, make: Make) -> None:
    a = await make("goals", title="A", horizon="annual")
    b = await make("goals", title="B", horizon="annual")
    r = await client.post(f"/goals/{a['id']}/dependencies", json={"depends_on_goal_id": b["id"]})
    assert r.status_code == 201
    assert [d["id"] for d in r.json()["dependencies"]] == [b["id"]]
    r = await client.post(f"/goals/{b['id']}/dependencies", json={"depends_on_goal_id": a["id"]})
    assert r.json()["code"] == "goal_dependency_cycle"
    r = await client.post(f"/goals/{a['id']}/dependencies", json={"depends_on_goal_id": b["id"]})
    assert r.status_code == 409
    assert (await client.get(f"/goals/{b['id']}")).json()["dependents"][0]["id"] == a["id"]
    r = await client.delete(f"/goals/{a['id']}/dependencies/{b['id']}")
    assert r.status_code == 204


async def test_milestones_order_and_progress(client: AsyncClient, make: Make) -> None:
    goal = await make("goals", title="Ship app", horizon="quarterly")
    m1 = await make(f"goals/{goal['id']}/milestones", title="Design")
    m2 = await make(f"goals/{goal['id']}/milestones", title="Build")
    assert (m1["sort_order"], m2["sort_order"]) == (0, 1)

    r = await client.put(f"/goals/{goal['id']}/milestones/order", json={"ids": [m2["id"]]})
    assert r.json()["code"] == "invalid_order"
    r = await client.put(
        f"/goals/{goal['id']}/milestones/order", json={"ids": [m2["id"], m1["id"]]}
    )
    assert [m["title"] for m in r.json()] == ["Build", "Design"]

    # Task weights: estimated minutes, falling back to the default (30).
    t1 = await make("tasks", title="wireframes", milestone_id=m1["id"], estimated_minutes=90)
    await make("tasks", title="review", milestone_id=m1["id"])
    assert t1["goal_id"] == goal["id"]  # the milestone implies its goal
    await client.patch(f"/tasks/{t1['id']}", json={"status": "completed"})

    detail = (await client.get(f"/goals/{goal['id']}")).json()
    design = next(m for m in detail["milestones"] if m["id"] == m1["id"])
    assert design["progress"] == 0.75
    assert design["task_count"] == 2
    assert detail["progress"] == 0.75
    assert detail["task_counts"] == {"total": 2, "completed": 1, "open": 1, "overdue": 0}

    # Completing a milestone shows up immediately (progress is computed, never stored).
    r = await client.patch(f"/milestones/{m2['id']}", json={"status": "completed"})
    assert r.json()["progress"] == 1.0
    assert r.json()["completed_at"] is not None


async def test_health_reported(make: Make) -> None:
    today = date.today()
    goal = await make(
        "goals",
        title="Behind",
        horizon="monthly",
        start_date=str(today - timedelta(days=20)),
        target_date=str(today + timedelta(days=10)),
    )
    # 20 of 30 days elapsed with no progress: far more than 25pp behind.
    assert goal["health"] == "off_track"
    assert goal["expected_progress"] > 0.6


async def test_deleting_goal_unlinks_tasks_and_detaches_children(
    client: AsyncClient, make: Make
) -> None:
    goal = await make("goals", title="G", horizon="annual")
    child = await make("goals", title="C", horizon="monthly", parent_goal_id=goal["id"])
    ms = await make(f"goals/{goal['id']}/milestones", title="M")
    task = await make("tasks", title="t", milestone_id=ms["id"])
    await client.delete(f"/goals/{goal['id']}")
    t = (await client.get(f"/tasks/{task['id']}")).json()
    assert t["goal_id"] is None and t["milestone_id"] is None
    assert (await client.get(f"/goals/{child['id']}")).json()["parent_goal_id"] is None


async def test_deleting_milestone_unlinks_tasks(client: AsyncClient, make: Make) -> None:
    goal = await make("goals", title="G", horizon="annual")
    ms = await make(f"goals/{goal['id']}/milestones", title="M")
    task = await make("tasks", title="t", milestone_id=ms["id"])
    assert (await client.delete(f"/milestones/{ms['id']}")).status_code == 204
    t = (await client.get(f"/tasks/{task['id']}")).json()
    assert t["goal_id"] == goal["id"] and t["milestone_id"] is None
