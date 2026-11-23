"""P6.4: quick find for the command palette: ranking (exact, prefix, word, anywhere),
open tasks first, recent items with no text, archived things left out, and privacy."""

from collections.abc import Callable
from typing import Any

from httpx import AsyncClient

Make = Callable[..., Any]


async def find(client: AsyncClient, q: str = "", **params: Any) -> list[dict[str, Any]]:
    r = await client.get("/search", params={"q": q, **params})
    assert r.status_code == 200, r.text
    return r.json()["items"]  # type: ignore[no-any-return]


async def test_ranking_and_kinds(client: AsyncClient, other: AsyncClient, make: Make) -> None:
    await make("tasks", title="Graph theory notes cleanup")
    await make("tasks", title="Read about graph databases")
    await make("goals", title="Graph", horizon="monthly")
    await make("projects", name="Graphite")
    await make("notes", title="Graphs: BFS and DFS")
    await make("habits", name="Graph paper journaling")
    subject = await make("subjects", name="Algorithms")
    await make(f"subjects/{subject['id']}/topics", title="Graph search")
    done = await make("tasks", title="Graph homework")
    await client.patch(f"/tasks/{done['id']}", json={"status": "completed"})

    items = await find(client, "graph")
    titles = [i["title"] for i in items]
    assert titles[0] == "Graph"  # exact
    kinds = {i["kind"] for i in items}
    assert kinds == {"task", "goal", "project", "note", "habit", "topic"}
    # Prefix matches beat a word in the middle.
    assert titles.index("Graphite") < titles.index("Read about graph databases")
    topic = next(i for i in items if i["kind"] == "topic")
    assert topic["subtitle"] == "Algorithms" and topic["href"].startswith(
        f"/learning/{subject['id']}?topic="
    )
    task = next(i for i in items if i["title"] == "Read about graph databases")
    assert task["href"] == f"/tasks?task={task['id']}" and task["subtitle"] == "todo"
    assert len(await find(client, "graph", limit=2)) == 2
    assert await find(client, "%") == []  # LIKE wildcards are literal
    assert await find(other, "graph") == []


async def test_recent_items_and_archived(client: AsyncClient, make: Make) -> None:
    note = await make("notes", title="Old idea")
    await make("tasks", title="Fresh task")
    recent = await find(client)
    assert {i["title"] for i in recent} >= {"Old idea", "Fresh task"}
    await client.patch(f"/notes/{note['id']}", json={"archived": True})
    assert await find(client, "old idea") == []
