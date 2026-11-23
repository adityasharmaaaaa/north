"""P4.2: notes. CRUD and validation, quick capture titles, folders (cycles, delete moves
contents up), tags, `[[Title]]` links with backlinks resolved by title, related notes,
full-text search with highlighted snippets, filters, and privacy."""

from collections.abc import Callable
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.activity.models import ActivityLog
from app.modules.notes.service import parse_links, quick_title

Make = Callable[..., Any]


def test_parse_links_ignores_code_and_dedupes() -> None:
    body = (
        "See [[Graph Theory]] and [[graph theory|graphs]].\n"
        "```\n[[Not A Link]]\n```\n"
        "Inline `[[Nope]]` and [[  Dijkstra   Algorithm ]] and [[]]"
    )
    assert parse_links(body) == ["Graph Theory", "Dijkstra Algorithm"]


def test_quick_title() -> None:
    now = datetime(2026, 11, 22, 9, 5)
    assert quick_title("\n## Idea: [[cache]] the feed\nmore", now) == "Idea: cache the feed"
    assert quick_title("- buy milk", now) == "buy milk"
    assert quick_title("   \n", now) == "Quick note 22 Nov 2026 09:05"
    assert len(quick_title("x" * 300, now)) == 80


async def test_note_crud_and_validation(client: AsyncClient, make: Make, db: AsyncSession) -> None:
    n = await make(
        "notes",
        title="  Rust   ownership ",
        body="Borrowing rules.",
        kind="technical",
        url="https://doc.rust-lang.org",
    )
    assert n["title"] == "Rust ownership" and n["kind"] == "technical"
    assert n["body"] == "Borrowing rules." and n["pinned"] is False
    assert n["links"] == [] and n["backlinks"] == [] and n["related"] == []

    await make("notes", expected=409, title="rust OWNERSHIP")
    await make("notes", expected=422, title="Bad [[x]]")
    await make("notes", expected=422, title="Bad", url="ftp://x")
    r = await client.post("/notes", json={"title": "Eng", "kind": "engineering"})
    assert r.status_code == 422 and r.json()["code"] == "engineering_needs_project"

    r = await client.patch(f"/notes/{n['id']}", json={"pinned": True, "body": "New body"})
    assert r.status_code == 200 and r.json()["pinned"] is True and r.json()["body"] == "New body"
    r = await client.patch(f"/notes/{n['id']}", json={"title": None})
    assert r.status_code == 422 and r.json()["code"] == "null_not_allowed"

    # Archive hides it from the default list.
    await client.patch(f"/notes/{n['id']}", json={"archived": True})
    assert (await client.get("/notes")).json() == []
    archived = (await client.get("/notes", params={"archived": True})).json()
    assert [x["title"] for x in archived] == ["Rust ownership"]
    assert archived[0]["archived_at"] is not None

    # Body text is not copied into the activity log.
    rows = (
        await db.scalars(
            sa.select(ActivityLog)
            .where(
                ActivityLog.entity_type == "note", ActivityLog.entity_id == sa.text(f"'{n['id']}'")
            )
            # UUIDv7 ids sort by creation; without an order Postgres may return any order.
            .order_by(ActivityLog.id)
        )
    ).all()
    assert [r.action.value for r in rows] == ["created", "updated", "updated"]
    assert rows[1].changes is not None and rows[1].changes["body"] == [None, None]

    assert (await client.delete(f"/notes/{n['id']}")).status_code == 204
    assert (await client.get(f"/notes/{n['id']}")).status_code == 404


async def test_quick_capture_derives_unique_titles(client: AsyncClient, make: Make) -> None:
    a = await make("notes", body="Call the bank\nabout the card")
    b = await make("notes", body="Call the bank")
    assert a["title"] == "Call the bank" and a["kind"] == "quick"
    assert b["title"] == "Call the bank (2)"
    c = await make("notes", body="")
    assert c["title"].startswith("Quick note ")


async def test_links_backlinks_and_related(client: AsyncClient, make: Make) -> None:
    tag = (await client.post("/tags", json={"name": "algorithms"})).json()
    a = await make(
        "notes",
        title="Shortest paths",
        body="Uses [[Dijkstra]] and [[Graph basics]]. Also [[shortest paths]] (self).",
        tag_ids=[tag["id"]],
    )
    # Graph basics doesn't exist yet: the link is dangling.
    assert [(x["title"], x["note"]) for x in a["links"]] == [
        ("Dijkstra", None),
        ("Graph basics", None),
        ("shortest paths", {"id": a["id"], "title": "Shortest paths", "kind": "quick"}),
    ]
    d = await make("notes", title="dijkstra", body="Greedy.", tag_ids=[tag["id"]])
    assert [b["title"] for b in d["backlinks"]] == ["Shortest paths"]
    lone = await make("notes", title="Heaps", tag_ids=[tag["id"]])

    a = (await client.get(f"/notes/{a['id']}")).json()
    assert a["links"][0]["note"]["id"] == d["id"]
    assert a["backlinks"] == []  # a self-link is not a backlink
    related = {r["title"]: r for r in a["related"]}
    assert related["dijkstra"]["linked"] is True and related["dijkstra"]["shared_tags"] == 1
    assert related["Heaps"]["linked"] is False
    assert a["related"][0]["title"] == "dijkstra"  # links weigh more than one shared tag

    # Renaming the target breaks the link by title; editing the body removes it.
    await client.patch(f"/notes/{d['id']}", json={"title": "Dijkstra's algorithm"})
    d = (await client.get(f"/notes/{d['id']}")).json()
    assert d["backlinks"] == []
    await client.patch(f"/notes/{a['id']}", json={"body": "Now [[Heaps]] only"})
    lone = (await client.get(f"/notes/{lone['id']}")).json()
    assert [b["title"] for b in lone["backlinks"]] == ["Shortest paths"]

    titles = (await client.get("/notes/titles", params={"q": "he"})).json()
    assert [t["title"] for t in titles] == ["Heaps"]
    titles = (await client.get("/notes/titles", params={"q": "path"})).json()
    assert [t["title"] for t in titles] == ["Shortest paths"]


async def test_search_and_filters(client: AsyncClient, make: Make) -> None:
    p = (await client.post("/projects", json={"name": "CC"})).json()
    tag = (await client.post("/tags", json={"name": "db"})).json()
    await make(
        "notes",
        title="Postgres indexing",
        body="A GIN index speeds up full-text search over tsvector columns.",
        kind="technical",
        tag_ids=[tag["id"]],
    )
    await make(
        "notes",
        title="Deploy log",
        body="Moved the database to a bigger box. Indexes rebuilt.",
        kind="engineering",
        project_id=p["id"],
    )
    await make("notes", title="Groceries", body="eggs, rice")

    r = (await client.get("/notes", params={"q": "index"})).json()
    assert {n["title"] for n in r} == {"Postgres indexing", "Deploy log"}
    assert r[0]["title"] == "Postgres indexing"  # title matches rank higher
    assert "⟪" in r[0]["snippet"] and "⟫" in r[0]["snippet"]

    r = (await client.get("/notes", params={"q": '"full-text search" -mysql'})).json()
    assert [n["title"] for n in r] == ["Postgres indexing"]
    r = (await client.get("/notes", params={"q": "grocer"})).json()  # title substring
    assert [n["title"] for n in r] == ["Groceries"]

    by_kind = (await client.get("/notes", params={"kind": "engineering"})).json()
    assert [n["title"] for n in by_kind] == ["Deploy log"]
    assert by_kind[0]["project"]["name"] == "CC"
    by_project = (await client.get("/notes", params={"project_id": p["id"]})).json()
    assert [n["title"] for n in by_project] == ["Deploy log"]
    by_tag = (await client.get("/notes", params={"tag_id": tag["id"], "q": "index"})).json()
    assert [n["title"] for n in by_tag] == ["Postgres indexing"]

    # Deleting the project keeps the note, unlinked.
    await client.delete(f"/projects/{p['id']}")
    r = (await client.get("/notes", params={"kind": "engineering"})).json()
    assert r[0]["project_id"] is None


async def test_folders(client: AsyncClient, make: Make) -> None:
    root = await make("note-folders", name="CS")
    algo = await make("note-folders", name="Algorithms", parent_id=root["id"])
    await make("note-folders", expected=409, name="algorithms", parent_id=root["id"])
    other_algo = await make("note-folders", name="Algorithms")  # different parent: fine
    n = await make("notes", title="BFS", folder_id=algo["id"])
    assert n["folder_id"] == algo["id"]

    r = await client.patch(f"/note-folders/{root['id']}", json={"parent_id": algo["id"]})
    assert r.status_code == 422 and r.json()["code"] == "folder_cycle"

    folders = {
        f["name"] + str(f["parent_id"]): f for f in (await client.get("/note-folders")).json()
    }
    assert folders["Algorithms" + root["id"]]["note_count"] == 1

    # Deleting CS moves Algorithms (renamed, its name clashes) and its notes up to the root.
    assert (await client.delete(f"/note-folders/{root['id']}")).status_code == 204
    folders = (await client.get("/note-folders")).json()
    assert sorted((f["name"], f["parent_id"]) for f in folders) == [
        ("Algorithms", None),
        ("Algorithms (2)", None),
    ]
    assert other_algo["id"] in {f["id"] for f in folders}
    assert (await client.get(f"/notes/{n['id']}")).json()["folder_id"] == algo["id"]
    filtered = (await client.get("/notes", params={"folder_id": algo["id"]})).json()
    assert [x["title"] for x in filtered] == ["BFS"]


async def test_notes_are_private(client: AsyncClient, other: AsyncClient, make: Make) -> None:
    n = await make("notes", title="Secret", body="diary")
    f = await make("note-folders", name="Mine")
    assert (await other.get(f"/notes/{n['id']}")).status_code == 404
    assert (await other.get("/notes", params={"q": "diary"})).json() == []
    assert (await other.get("/notes/titles", params={"q": "sec"})).json() == []
    r = await other.post("/notes", json={"title": "x", "folder_id": f["id"]})
    assert r.status_code == 404 and r.json()["code"] == "folder_not_found"
    # Titles are unique per user only.
    assert (await other.post("/notes", json={"title": "Secret"})).status_code == 201
    # Someone else's [[Secret]] is not a backlink of mine.
    await other.post("/notes", json={"title": "Spy", "body": "[[Secret]]"})
    assert (await client.get(f"/notes/{n['id']}")).json()["backlinks"] == []
