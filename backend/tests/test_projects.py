"""P4.1: projects. CRUD, task/bug and goal links (validated through hooks), computed
progress, bugs, hours and milestones, unlinking on delete, and project-scoped planning."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import local_midnight, local_today
from app.modules.activity.models import ActivityLog
from app.modules.projects.service import week_start

Make = Callable[..., Any]
TZ = "Asia/Kolkata"


async def test_project_crud_and_validation(client: AsyncClient, make: Make) -> None:
    p = await make(
        "projects",
        name="  Command Center ",
        repo_url="https://github.com/me/cc",
        tech_stack=["FastAPI", "fastapi", " Next.js ", ""],
        color="teal",
    )
    assert p["name"] == "Command Center"
    assert p["tech_stack"] == ["FastAPI", "Next.js"]
    assert p["status"] == "active" and p["progress"] == 0 and p["weekly_minutes"]

    await make("projects", expected=409, name="command center")
    await make("projects", expected=422, name="Bad", repo_url="ftp://x")
    await make("projects", expected=422, name="Bad", color="pink")

    r = await client.patch(
        f"/projects/{p['id']}", json={"status": "paused", "deploy_url": "", "tech_stack": None}
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "paused" and r.json()["deploy_url"] is None
    assert r.json()["tech_stack"] == []
    r = await client.patch(f"/projects/{p['id']}", json={"name": None})
    assert r.status_code == 422 and r.json()["code"] == "null_not_allowed"

    # Archived projects drop out of the default list.
    second = await make("projects", name="Blog")
    await client.patch(f"/projects/{second['id']}", json={"status": "archived"})
    names = [x["name"] for x in (await client.get("/projects")).json()]
    assert names == ["Command Center"]
    r = await client.get("/projects", params={"status": "archived"})
    assert [x["name"] for x in r.json()] == ["Blog"]

    # Reorder.
    r = await client.post(f"/projects/{second['id']}/move", json={"before_id": p["id"]})
    assert r.status_code == 200
    r = await client.get("/projects", params={"status": ["archived", "paused"]})
    assert [x["name"] for x in r.json()] == ["Blog", "Command Center"]


async def test_projects_are_private(client: AsyncClient, other: AsyncClient, make: Make) -> None:
    p = await make("projects", name="Mine")
    assert (await other.get(f"/projects/{p['id']}")).status_code == 404
    assert (await other.get("/projects")).json() == []
    # Someone else's project can't be linked to a task or goal.
    r = await other.post("/tasks", json={"title": "x", "project_id": p["id"]})
    assert r.status_code == 404 and r.json()["code"] == "project_not_found"
    r = await other.post("/goals", json={"title": "x", "horizon": "monthly", "project_id": p["id"]})
    assert r.status_code == 404 and r.json()["code"] == "project_not_found"


async def test_tasks_bugs_and_goals_link_to_a_project(
    client: AsyncClient, make: Make, db: AsyncSession
) -> None:
    p = await make("projects", name="CC", color="plum")
    goal = await make("goals", title="Ship v1", horizon="quarterly", project_id=p["id"])
    assert goal["project"] == {"id": p["id"], "name": "CC", "status": "active", "color": "plum"}
    task = await make("tasks", title="Build board", project_id=p["id"], estimated_minutes=90)
    bug = await make("tasks", title="Login loops", project_id=p["id"], kind="bug")
    await make("tasks", title="Unrelated")
    assert task["project"]["name"] == "CC" and task["kind"] == "task"
    assert bug["kind"] == "bug"

    r = await client.get("/tasks", params={"project_id": p["id"]})
    assert {t["title"] for t in r.json()["items"]} == {"Build board", "Login loops"}
    r = await client.get("/tasks", params={"project_id": p["id"], "kind": "bug"})
    assert [t["title"] for t in r.json()["items"]] == ["Login loops"]
    r = await client.get("/goals", params={"project_id": p["id"]})
    assert [g["title"] for g in r.json()] == ["Ship v1"]

    # Moving a task off the project, and kind can't be null.
    r = await client.patch(f"/tasks/{task['id']}", json={"project_id": None})
    assert r.status_code == 200 and r.json()["project"] is None
    r = await client.patch(f"/tasks/{bug['id']}", json={"kind": None})
    assert r.status_code == 422

    # Every write is logged with its actor.
    rows = (
        await db.scalars(sa.select(ActivityLog).where(ActivityLog.entity_type == "project"))
    ).all()
    assert [r.action for r in rows] == ["created"] and rows[0].actor == "user"


async def test_progress_bugs_milestones_and_hours(client: AsyncClient, make: Make) -> None:
    p = await make("projects", name="CC")
    goal = await make("goals", title="Ship v1", horizon="quarterly", project_id=p["id"])
    today = local_today(TZ)
    await make(
        f"goals/{goal['id']}/milestones",
        title="Beta",
        target_date=(today + timedelta(days=30)).isoformat(),
    )
    alpha = await make(
        f"goals/{goal['id']}/milestones",
        title="Alpha",
        target_date=(today + timedelta(days=7)).isoformat(),
    )

    done = await make("tasks", title="Schema", project_id=p["id"], estimated_minutes=90)
    await make("tasks", title="API", project_id=p["id"], estimated_minutes=30)
    await make("tasks", title="Crash on save", project_id=p["id"], kind="bug", estimated_minutes=60)
    fixed = await make("tasks", title="Typo", project_id=p["id"], kind="bug", estimated_minutes=30)
    dropped = await make("tasks", title="Old idea", project_id=p["id"], estimated_minutes=600)
    for t, status in ((done, "completed"), (fixed, "completed"), (dropped, "archived")):
        r = await client.patch(f"/tasks/{t['id']}", json={"status": status})
        assert r.status_code == 200, r.text

    # Time: 50 min today, 40 min three weeks ago.
    await make(f"tasks/{done['id']}/sessions/log", actual_minutes=50)
    old_start = local_midnight(today - timedelta(weeks=3), TZ) + timedelta(hours=10)
    await make(
        f"tasks/{fixed['id']}/sessions/log",
        actual_start_at=old_start.isoformat(),
        actual_minutes=40,
    )

    d = (await client.get(f"/projects/{p['id']}")).json()
    assert (d["task_count"], d["tasks_done"], d["open_bugs"]) == (4, 2, 1)
    # (90 + 30) of (90 + 30 + 60 + 30) estimated minutes done; the archived task is ignored.
    assert d["progress"] == round(120 / 210, 4)
    assert d["minutes_this_week"] == 50 and d["total_minutes"] == 90
    assert d["goal_count"] == 1 and [g["title"] for g in d["goals"]] == ["Ship v1"]
    assert [m["title"] for m in d["milestones"]] == ["Alpha", "Beta"]
    assert d["next_milestone"]["title"] == "Alpha"
    assert d["next_milestone"]["goal_title"] == "Ship v1"

    weeks = {w["week_start"]: w["minutes"] for w in d["weekly_minutes"]}
    assert len(weeks) == 12
    assert weeks[week_start(today).isoformat()] == 50
    assert weeks[week_start(today - timedelta(weeks=3)).isoformat()] == 40

    # A completed milestone is no longer "next".
    await client.patch(f"/milestones/{alpha['id']}", json={"status": "completed"})
    listed = (await client.get("/projects")).json()[0]
    assert listed["next_milestone"]["title"] == "Beta"


async def test_deleting_a_project_keeps_its_tasks_and_goals(
    client: AsyncClient, make: Make
) -> None:
    p = await make("projects", name="CC")
    goal = await make("goals", title="Ship", horizon="monthly", project_id=p["id"])
    task = await make("tasks", title="Board", project_id=p["id"])
    assert (await client.delete(f"/projects/{p['id']}")).status_code == 204
    assert (await client.get(f"/projects/{p['id']}")).status_code == 404
    t = (await client.get(f"/tasks/{task['id']}")).json()
    g = (await client.get(f"/goals/{goal['id']}")).json()
    assert t["project_id"] is None and g["project_id"] is None


async def test_recurring_task_keeps_its_project_and_kind(client: AsyncClient, make: Make) -> None:
    p = await make("projects", name="CC")
    due = local_midnight(local_today(TZ), TZ).isoformat()
    t = await make(
        "tasks",
        title="Triage bugs",
        project_id=p["id"],
        kind="bug",
        due_at=due,
        due_all_day=True,
        recurrence_rule="FREQ=WEEKLY",
    )
    r = await client.patch(f"/tasks/{t['id']}", json={"status": "completed"})
    nxt = (await client.get(f"/tasks/{r.json()['next_instance_id']}")).json()
    assert nxt["project_id"] == p["id"] and nxt["kind"] == "bug"


async def test_plan_this_project(client: AsyncClient, make: Make) -> None:
    windows = [{"weekday": d, "start_time": "00:00", "end_time": "23:45"} for d in range(7)]
    assert (await client.put("/me/availability", json={"windows": windows})).status_code == 200
    p = await make("projects", name="CC")
    mine = await make("tasks", title="Board", project_id=p["id"], estimated_minutes=60)
    await make("tasks", title="Elsewhere", estimated_minutes=60)

    r = await client.post("/planner/proposals", json={"days": 3, "project_id": p["id"]})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["title"] == "Plan for “CC”"
    assert {i["task_id"] for i in body["items"] if i["action"] == "create"} == {mine["id"]}

    r = await client.post("/planner/proposals", json={"project_id": str(mine["id"])})
    assert r.status_code == 404 and r.json()["code"] == "project_not_found"


async def test_dashboard_lists_active_projects(client: AsyncClient, make: Make) -> None:
    await make("projects", name="Live")
    await make("projects", name="Someday", status="idea")
    today = (await client.get("/dashboard/today")).json()
    assert [p["name"] for p in today["projects"]] == ["Live"]
    assert "projects" in [w["id"] for w in today["layout"]["widgets"]]
