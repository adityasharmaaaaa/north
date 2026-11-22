"""P3.2: Learning OS core: subjects, the topic tree, prerequisites (a DAG), resources, study
time computed from sessions, and "next up"."""

from collections.abc import Callable
from typing import Any

from httpx import AsyncClient

from app.modules.learning.models import Topic, TopicStatus
from app.modules.learning.service import topic_states, tree_order

Make = Callable[..., Any]


async def _subject(make: Make, name: str = "Probability", **body: Any) -> dict[str, Any]:
    return await make("subjects", name=name, **body)  # type: ignore[no-any-return]


async def _topic(make: Make, subject_id: str, title: str, **body: Any) -> dict[str, Any]:
    return await make(f"subjects/{subject_id}/topics", title=title, **body)  # type: ignore[no-any-return]


async def _get(client: AsyncClient, path: str, expected: int = 200) -> Any:
    r = await client.get(path)
    assert r.status_code == expected, r.text
    return r.json()


async def _patch(client: AsyncClient, path: str, expected: int = 200, **body: Any) -> Any:
    r = await client.patch(path, json=body)
    assert r.status_code == expected, r.text
    return r.json()


async def _post(client: AsyncClient, path: str, expected: int = 200, **body: Any) -> Any:
    r = await client.post(path, json=body)
    assert r.status_code == expected, r.text
    return r.json() if r.content else None


# --- pure helpers ----------------------------------------------------------------------


def _t(id_: int, parent: int | None = None, pos: str = "V", status: str = "not_started") -> Topic:
    import uuid

    return Topic(
        id=uuid.UUID(int=id_),
        parent_topic_id=uuid.UUID(int=parent) if parent else None,
        position=pos,
        status=TopicStatus(status),
    )


def test_tree_order_is_depth_first_by_position() -> None:
    a, b = _t(1, pos="a"), _t(2, pos="b")
    a1, a2 = _t(3, parent=1, pos="a"), _t(4, parent=1, pos="b")
    ordered = tree_order(sorted([b, a2, a, a1], key=lambda t: t.position))
    assert [t.id.int for t in ordered] == [1, 3, 4, 2]


def test_states_follow_prerequisites_of_ancestors() -> None:
    base, parent, child = _t(1), _t(2), _t(3, parent=2)
    done = _t(4, status="completed")
    topics = {t.id: t for t in (base, parent, child, done)}
    prereqs = {parent.id: [base.id]}
    status_of = {t.id: t.status for t in topics.values()}
    states = topic_states(topics, prereqs, status_of)
    assert states[base.id] == "ready"
    assert states[parent.id] == "locked"
    assert states[child.id] == "locked"  # its parent is locked
    assert states[done.id] == "done"
    base.status = status_of[base.id] = TopicStatus.completed
    states = topic_states(topics, prereqs, status_of)
    assert states[parent.id] == states[child.id] == "ready"


# --- subjects --------------------------------------------------------------------------


async def test_subject_crud_order_and_archive(client: AsyncClient, make: Make) -> None:
    prob = await _subject(make, color="sage")
    assert prob["color"] == "sage" and prob["topics"]["total"] == 0
    cpp = await _subject(make, "C++")
    la = await _subject(make, "Linear Algebra")
    r = await client.post("/subjects", json={"name": "probability"})
    assert r.status_code == 409 and r.json()["code"] == "subject_exists"

    names = [s["name"] for s in await _get(client, "/subjects")]
    assert names == ["Probability", "C++", "Linear Algebra"]
    moved = await _post(client, f"/subjects/{la['id']}/move", before_id=prob["id"])
    assert [s["name"] for s in moved] == ["Linear Algebra", "Probability", "C++"]
    moved = await _post(client, f"/subjects/{la['id']}/move", after_id=cpp["id"])
    assert [s["name"] for s in moved] == ["Probability", "C++", "Linear Algebra"]

    await _patch(client, f"/subjects/{cpp['id']}", archived=True)
    assert [s["name"] for s in await _get(client, "/subjects")] == ["Probability", "Linear Algebra"]
    archived = await _get(client, "/subjects?include_archived=true")
    assert next(s for s in archived if s["name"] == "C++")["archived_at"] is not None

    r = await client.patch(f"/subjects/{cpp['id']}", json={"name": "Linear algebra"})
    assert r.status_code == 409


async def test_subject_links_to_goal(client: AsyncClient, make: Make) -> None:
    goal = await make("goals", title="Quant interviews", horizon="quarterly")
    s = await _subject(make, goal_id=goal["id"])
    assert s["goal"]["title"] == "Quant interviews"
    r = await client.post("/subjects", json={"name": "X", "goal_id": prob_missing()})
    assert r.status_code == 404


def prob_missing() -> str:
    return "00000000-0000-7000-8000-000000000000"


# --- topics ----------------------------------------------------------------------------


async def test_topic_tree_moves_and_deletes(client: AsyncClient, make: Make) -> None:
    s = await _subject(make)
    rv = await _topic(make, s["id"], "Random variables")
    dist = await _topic(make, s["id"], "Distributions")
    pmf = await _topic(make, s["id"], "PMF", parent_topic_id=rv["id"])
    cdf = await _topic(make, s["id"], "CDF", parent_topic_id=rv["id"])
    assert pmf["parent"]["title"] == "Random variables"

    detail = await _get(client, f"/subjects/{s['id']}")
    assert [t["title"] for t in detail["topic_list"]] == [
        "Random variables",
        "PMF",
        "CDF",
        "Distributions",
    ]

    # Reorder siblings, then move a subtopic to the top level.
    await _post(client, f"/topics/{cdf['id']}/move", parent_topic_id=rv["id"], before_id=pmf["id"])
    await _post(client, f"/topics/{pmf['id']}/move", after_id=rv["id"])
    detail = await _get(client, f"/subjects/{s['id']}")
    assert [(t["title"], t["parent_topic_id"]) for t in detail["topic_list"]] == [
        ("Random variables", None),
        ("CDF", rv["id"]),
        ("PMF", None),
        ("Distributions", None),
    ]

    # No cycles, no cross-subject parents.
    r = await client.post(f"/topics/{rv['id']}/move", json={"parent_topic_id": cdf["id"]})
    assert r.status_code == 422 and r.json()["code"] == "topic_cycle"
    other = await _subject(make, "Statistics")
    r = await client.post(
        f"/subjects/{other['id']}/topics", json={"title": "x", "parent_topic_id": rv["id"]}
    )
    assert r.status_code == 422 and r.json()["code"] == "topic_subject_mismatch"

    # Deleting a topic lifts its subtopics and keeps its resources on the subject.
    book = await make(
        f"subjects/{s['id']}/resources", kind="book", title="Blitzstein", topic_id=rv["id"]
    )
    assert (await client.delete(f"/topics/{rv['id']}")).status_code == 204
    detail = await _get(client, f"/subjects/{s['id']}")
    assert next(t for t in detail["topic_list"] if t["title"] == "CDF")["parent_topic_id"] is None
    assert next(r for r in detail["resources"] if r["id"] == book["id"])["topic_id"] is None
    assert dist["id"] in {t["id"] for t in detail["topic_list"]}


async def test_status_confidence_and_notes(client: AsyncClient, make: Make) -> None:
    s = await _subject(make)
    t = await _topic(make, s["id"], "Expectation")
    t = await _patch(client, f"/topics/{t['id']}", status="completed", confidence=4, notes="# E[X]")
    assert t["completed_at"] is not None and t["has_notes"] and t["notes"] == "# E[X]"
    t = await _patch(client, f"/topics/{t['id']}", status="learning")
    assert t["completed_at"] is None
    r = await client.patch(f"/topics/{t['id']}", json={"confidence": 6})
    assert r.status_code == 422
    detail = await _get(client, f"/subjects/{s['id']}")
    assert detail["topics"]["learning"] == 1 and detail["avg_confidence"] == 4.0


async def test_prerequisites_states_and_cycles(client: AsyncClient, make: Make) -> None:
    prob = await _subject(make)
    stats = await _subject(make, "Statistics")
    rv = await _topic(make, prob["id"], "Random variables")
    exp = await _topic(make, prob["id"], "Expectation")
    inf = await _topic(make, stats["id"], "Inference")

    t = await _post(client, f"/topics/{exp['id']}/prerequisites", 201, prerequisite_id=rv["id"])
    assert t["state"] == "locked" and [p["title"] for p in t["prerequisites"]] == [
        "Random variables"
    ]
    await _post(client, f"/topics/{inf['id']}/prerequisites", 201, prerequisite_id=exp["id"])

    r = await client.post(f"/topics/{rv['id']}/prerequisites", json={"prerequisite_id": inf["id"]})
    assert r.status_code == 422 and r.json()["code"] == "prerequisite_cycle"
    r = await client.post(f"/topics/{exp['id']}/prerequisites", json={"prerequisite_id": rv["id"]})
    assert r.status_code == 409

    # The statistics graph sees its cross-subject prerequisite.
    detail = await _get(client, f"/subjects/{stats['id']}")
    assert [p["title"] for p in detail["external_prerequisites"]] == ["Expectation"]
    assert detail["external_prerequisites"][0]["subject_name"] == "Probability"

    rv_detail = await _get(client, f"/topics/{rv['id']}")
    assert [d["title"] for d in rv_detail["dependents"]] == ["Expectation"]

    await _patch(client, f"/topics/{rv['id']}", status="completed")
    assert (await _get(client, f"/topics/{exp['id']}"))["state"] == "ready"
    assert (await _get(client, f"/topics/{inf['id']}"))["state"] == "locked"

    r = await client.delete(f"/topics/{exp['id']}/prerequisites/{rv['id']}")
    assert r.status_code == 204
    r = await client.delete(f"/topics/{exp['id']}/prerequisites/{rv['id']}")
    assert r.status_code == 404


# --- study work: tasks, focus and study time -------------------------------------------


async def test_study_time_from_tasks_and_ad_hoc_focus(client: AsyncClient, make: Make) -> None:
    s = await _subject(make)
    rv = await _topic(make, s["id"], "Random variables")
    task = await make("tasks", title="Study: Random variables", topic_id=rv["id"])
    assert task["topic"] == {
        "id": rv["id"],
        "title": "Random variables",
        "subject_id": s["id"],
        "subject_name": "Probability",
    }
    await make(f"tasks/{task['id']}/sessions/log", actual_minutes=50)

    # Ad-hoc study: a focus session on the topic, without a task.
    r = await client.post("/focus/start", json={"mode": "stopwatch", "topic_id": rv["id"]})
    assert r.status_code == 201, r.text
    focus = r.json()
    assert focus["topic_id"] == rv["id"] and focus["topic"]["title"] == "Random variables"
    r = await client.post(f"/focus/{focus['id']}/stop", json={})
    assert r.status_code == 200

    r = await client.post(
        "/focus/start", json={"mode": "stopwatch", "topic_id": rv["id"], "task_id": task["id"]}
    )
    assert r.status_code == 422

    topic = await _get(client, f"/topics/{rv['id']}")
    assert topic["study_minutes"] == 50 and topic["last_studied_at"] is not None
    assert [t["title"] for t in topic["tasks"]] == ["Study: Random variables"]
    subject = next(x for x in await _get(client, "/subjects") if x["id"] == s["id"])
    assert subject["study_minutes"] == 50

    sessions = await _get(client, f"/sessions?topic_id={rv['id']}")
    assert len(sessions) == 2 and {x["topic"]["id"] for x in sessions} == {rv["id"]}
    page = await _get(client, f"/tasks?topic_id={rv['id']}")
    assert [t["id"] for t in page["items"]] == [task["id"]]

    # Deleting the subject keeps the task (history) without its topic.
    assert (await client.delete(f"/subjects/{s['id']}")).status_code == 204
    t = await _get(client, f"/tasks/{task['id']}")
    assert t["topic_id"] is None and t["topic"] is None


async def test_next_up_order_and_rules(client: AsyncClient, make: Make) -> None:
    prob = await _subject(make)
    cpp = await _subject(make, "C++")
    await _topic(make, prob["id"], "Random variables", confidence=4)
    exp = await _topic(make, prob["id"], "Expectation", confidence=2)
    cond = await _topic(make, prob["id"], "Conditional expectation")
    await _post(client, f"/topics/{cond['id']}/prerequisites", 201, prerequisite_id=exp["id"])
    parent = await _topic(make, prob["id"], "Distributions")
    await _topic(make, prob["id"], "Normal", parent_topic_id=parent["id"])
    await _topic(make, prob["id"], "Done", status="completed")
    await _topic(make, cpp["id"], "Templates")
    archived = await _subject(make, "Old")
    await _topic(make, archived["id"], "Forgotten")
    await _patch(client, f"/subjects/{archived['id']}", archived=True)

    nxt = await _get(client, "/learning/next?limit=10")
    titles = [n["topic"]["title"] for n in nxt]
    # Probability first (subject order); within it, no confidence < 2 < 4; a parent with
    # open subtopics, a locked topic and completed/archived topics are left out. At most
    # three per subject.
    assert titles == ["Normal", "Expectation", "Random variables", "Templates"]
    assert nxt[0]["subject"]["name"] == "Probability"
    assert "not studied yet" in nxt[0]["reason"].lower()


# --- validation and isolation ----------------------------------------------------------


async def test_resources_validate_url_and_topic(client: AsyncClient, make: Make) -> None:
    s = await _subject(make)
    other = await _subject(make, "C++")
    t = await _topic(make, other["id"], "Templates")
    r = await client.post(
        f"/subjects/{s['id']}/resources", json={"kind": "book", "title": "x", "topic_id": t["id"]}
    )
    assert r.status_code == 422 and r.json()["code"] == "topic_subject_mismatch"
    r = await client.post(
        f"/subjects/{s['id']}/resources",
        json={"kind": "video", "title": "x", "url": "javascript:alert(1)"},
    )
    assert r.status_code == 422
    res = await make(
        f"subjects/{s['id']}/resources", kind="problem_set", title="Ch. 3", url="https://x.org/3"
    )
    res = await _patch(client, f"/resources/{res['id']}", progress=40, problems_solved=12)
    assert res["progress"] == 40 and res["problems_solved"] == 12
    assert (await client.delete(f"/resources/{res['id']}")).status_code == 204


async def test_other_users_cannot_see_or_use_topics(
    client: AsyncClient, other: AsyncClient, make: Make
) -> None:
    s = await _subject(make)
    t = await _topic(make, s["id"], "Mine")
    assert (await other.get(f"/subjects/{s['id']}")).status_code == 404
    assert (await other.get(f"/topics/{t['id']}")).status_code == 404
    assert await _get(other, "/topics") == []
    r = await other.post("/tasks", json={"title": "x", "topic_id": t["id"]})
    assert r.status_code == 404 and r.json()["code"] == "topic_not_found"
    r = await other.post("/focus/start", json={"mode": "stopwatch", "topic_id": t["id"]})
    assert r.status_code == 404


async def test_writes_are_logged(client: AsyncClient, make: Make) -> None:
    s = await _subject(make)
    t = await _topic(make, s["id"], "Logged")
    await _patch(client, f"/topics/{t['id']}", status="learning")
    log = await _get(client, f"/activity?entity_type=topic&entity_id={t['id']}")
    assert [e["action"] for e in log["items"]] == ["status_changed", "created"]
