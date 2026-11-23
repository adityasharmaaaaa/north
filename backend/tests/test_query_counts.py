"""P6.6: the heaviest read endpoints run a fixed number of queries however much data there
is (no N+1). Each is measured with a few items and with several times more; the counts
must match."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine

Make = Callable[..., Any]


@contextmanager
def counting(engine: AsyncEngine) -> Iterator[list[str]]:
    seen: list[str] = []

    def before(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
        if not statement.lstrip().upper().startswith(("SAVEPOINT", "RELEASE", "ROLLBACK")):
            seen.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", before)
    try:
        yield seen
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", before)


async def seed(client: AsyncClient, make: Make, n: int, tag: str) -> dict[str, Any]:
    goal = await make("goals", title=f"Goal {tag}", horizon="quarterly")
    project = await make("projects", name=f"Project {tag}")
    ms = (await client.post(f"/goals/{goal['id']}/milestones", json={"title": f"M {tag}"})).json()
    now = datetime.now(UTC)
    for i in range(n):
        t = await make(
            "tasks",
            title=f"T{tag}{i}",
            goal_id=goal["id"],
            milestone_id=ms["id"],
            project_id=project["id"],
            due_at=(now + timedelta(hours=i + 1)).isoformat(),
            estimated_minutes=30,
        )
        start = now + timedelta(days=1, hours=i)
        await client.post(
            f"/tasks/{t['id']}/sessions",
            json={
                "start_at": start.isoformat(),
                "end_at": (start + timedelta(minutes=30)).isoformat(),
            },
        )
        await make(
            "calendar/events",
            title=f"E{tag}{i}",
            start_at=(now + timedelta(days=2, hours=i)).isoformat(),
            end_at=(now + timedelta(days=2, hours=i, minutes=30)).isoformat(),
        )
        await make("notes", title=f"N{tag}{i}", body="text")
    return {"goal": goal, "project": project}


# Today's counts plus a little headroom (ADR 0029); raise one deliberately, not by accident.
BUDGET = {
    "dashboard": 70,
    "task list": 12,
    "calendar feed": 10,
    "goal detail": 20,
    "goal list": 9,
    "project detail": 13,
    "briefing": 70,
    "notes": 6,
}


def _feed() -> str:
    now = datetime.now(UTC)
    start = (now - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    end = (now + timedelta(days=7)).isoformat().replace("+00:00", "Z")
    return f"/calendar/feed?start={start}&end={end}"


ENDPOINTS = [
    ("dashboard", lambda ids: "/dashboard/today"),
    ("task list", lambda ids: "/tasks"),
    ("calendar feed", lambda ids: _feed()),
    ("goal detail", lambda ids: f"/goals/{ids['goal']['id']}"),
    ("goal list", lambda ids: "/goals"),
    ("project detail", lambda ids: f"/projects/{ids['project']['id']}"),
    ("briefing", lambda ids: "/insights/daily"),
    ("notes", lambda ids: "/notes"),
]


@pytest.mark.parametrize(("name", "path"), ENDPOINTS, ids=[e[0] for e in ENDPOINTS])
async def test_query_count_is_flat(
    client: AsyncClient, make: Make, engine: AsyncEngine, name: str, path: Any
) -> None:
    ids = await seed(client, make, 2, "a")
    with counting(engine) as small:
        r = await client.get(path(ids))
        assert r.status_code == 200, r.text
    await seed(client, make, 8, "b")
    with counting(engine) as large:
        r = await client.get(path(ids))
        assert r.status_code == 200, r.text
    # No N+1: more data never means more queries.
    assert len(large) <= len(small), f"{name}: {len(small)} with less data, {len(large)} with more"
    assert len(small) <= BUDGET[name], f"{name}: {len(small)} queries, budget {BUDGET[name]}"
