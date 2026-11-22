"""Phase 2 scheduler: the pure engine, and the propose → approve/reject flow."""

import uuid
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from httpx import AsyncClient

from app.modules.planner.engine import Block, PlanSettings, PlanTask, chunk_sizes, plan, validate
from app.shared.enums import Priority

Make = Callable[..., Any]
IST = ZoneInfo("Asia/Kolkata")
MON = datetime(2026, 11, 23, 3, 30, tzinfo=UTC)  # Monday 09:00 IST


def week(hours: int = 8, days: int = 7) -> list[tuple[datetime, datetime]]:
    return [(MON + timedelta(days=d), MON + timedelta(days=d, hours=hours)) for d in range(days)]


def run(tasks: list[PlanTask], **kw: Any) -> Any:
    return plan(tasks, week(), MON, MON + timedelta(days=7), PlanSettings("Asia/Kolkata", **kw))


# --- engine ----------------------------------------------------------------------------


def test_chunk_sizes() -> None:
    assert chunk_sizes(60, 90, 30) == [60]
    assert chunk_sizes(300, 90, 30) == [75, 75, 75, 75]
    assert chunk_sizes(100, 90, 30) == [60, 45]
    assert chunk_sizes(10, 90, 30) == [15]
    assert sum(chunk_sizes(95, 90, 30)) >= 95


def test_blocks_fit_free_time_and_never_overlap() -> None:
    ids = [uuid.uuid4() for _ in range(5)]
    r = run([PlanTask(i, 240) for i in ids])
    assert not r.unplaced
    assert validate(r.blocks, week()) == []
    for a, b in zip(r.blocks, r.blocks[1:], strict=False):
        assert b.start >= a.end + timedelta(minutes=10)  # break between blocks


def test_priority_and_deadline_come_first() -> None:
    low, crit = uuid.uuid4(), uuid.uuid4()
    r = run([PlanTask(low, 60, Priority.low), PlanTask(crit, 60, Priority.critical)])
    assert r.blocks[0].task_id == crit

    due = uuid.uuid4()
    r = run([PlanTask(due, 60, due_at=MON + timedelta(hours=2)), PlanTask(low, 60, Priority.high)])
    first = next(b for b in r.blocks if b.task_id == due)
    assert first.end <= MON + timedelta(hours=2) and not r.late


def test_impossible_deadline_is_reported_late() -> None:
    t = uuid.uuid4()
    r = run([PlanTask(t, 600, due_at=MON + timedelta(hours=2))])
    assert r.late[t] > 0 and not r.unplaced


def test_dependencies_are_ordered() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    r = run([PlanTask(b, 120, Priority.critical, depends_on=(a,)), PlanTask(a, 180, Priority.low)])
    last_a = max(x.end for x in r.blocks if x.task_id == a)
    first_b = min(x.start for x in r.blocks if x.task_id == b)
    assert first_b >= last_a


def test_daily_limit_and_existing_work_count() -> None:
    ids = [uuid.uuid4() for _ in range(4)]
    r = run([PlanTask(i, 180) for i in ids], daily_limit=120, planned_by_day={MON.date(): 60})
    per_day = Counter()
    for b in r.blocks:
        per_day[b.start.astimezone(IST).date()] += b.minutes
    assert per_day[MON.date()] <= 60
    assert max(per_day.values()) <= 120


def test_spreads_big_tasks_across_days() -> None:
    t = uuid.uuid4()
    r = run([PlanTask(t, 600)])
    per_day = Counter(b.start.astimezone(IST).date() for b in r.blocks)
    assert max(per_day.values()) <= 2


def test_overflow_is_unplaced() -> None:
    t = uuid.uuid4()
    r = plan([PlanTask(t, 600)], week(2, 1), MON, MON + timedelta(days=1), PlanSettings("UTC"))
    assert 0 < r.unplaced[t] < 600


def test_deterministic() -> None:
    ids = [uuid.UUID(int=i) for i in range(1, 8)]
    tasks = [PlanTask(i, 50 + 20 * n, list(Priority)[n % 4]) for n, i in enumerate(ids)]
    assert run(tasks).blocks == run(tasks).blocks


def test_validate_catches_conflicts() -> None:
    t = uuid.uuid4()
    a = Block(t, MON, MON + timedelta(hours=1))
    b = Block(t, MON + timedelta(minutes=30), MON + timedelta(hours=2))
    outside = Block(t, MON - timedelta(hours=1), MON)
    assert len(validate([a, b], week())) == 1
    assert len(validate([outside], week())) == 1


# --- API flow --------------------------------------------------------------------------


async def _always_available(client: AsyncClient) -> None:
    windows = [{"weekday": d, "start_time": "00:00", "end_time": "23:45"} for d in range(7)]
    r = await client.put("/me/availability", json={"windows": windows})
    assert r.status_code == 200, r.text


async def _feed_blocks(client: AsyncClient) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    r = await client.get(
        "/calendar/feed",
        params={
            "start": (now - timedelta(days=2)).isoformat(),
            "end": (now + timedelta(days=9)).isoformat(),
        },
    )
    return [i for i in r.json() if i["type"] == "work_block"]


async def test_propose_changes_nothing_until_approved(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    goal = await make("goals", title="Learn Postgres", horizon="monthly")
    t1 = await make("tasks", title="Read MVCC chapter", goal_id=goal["id"], estimated_minutes=120)
    await make("tasks", title="Index lab", goal_id=goal["id"], estimated_minutes=60)

    p = await make("planner/proposals", days=3, goal_id=goal["id"])
    assert p["status"] == "pending" and p["title"] == "Plan for “Learn Postgres”"
    creates = [i for i in p["items"] if i["action"] == "create"]
    assert sum(1 for i in creates if i["task_id"] == t1["id"]) >= 1
    assert p["total_minutes"] >= 180
    assert creates[0]["goal"]["id"] == goal["id"]
    assert await _feed_blocks(client) == []  # nothing written yet

    # Untick one block, approve the rest.
    skip = creates[-1]["id"]
    r = await client.patch(f"/planner/proposals/{p['id']}/items", json={"accepted": {skip: False}})
    assert r.status_code == 200
    r = await client.post(f"/planner/proposals/{p['id']}/approve")
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "approved"
    applied = [i for i in done["items"] if i["created_session_id"]]
    assert len(applied) == len(creates) - 1
    blocks = await _feed_blocks(client)
    assert len(blocks) == len(applied)

    # Already planned work is not planned again.
    again = await make("planner/proposals", days=3, goal_id=goal["id"])
    planned_again = sum(1 for i in again["items"] if i["action"] == "create" and i["id"] != skip)
    assert planned_again <= 1


async def test_approve_rejects_stale_plan(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    await make("tasks", title="Write report", estimated_minutes=60, priority="critical")
    p = await make("planner/proposals", days=2)
    item = next(i for i in p["items"] if i["action"] == "create")
    # A meeting lands on top of the proposed block.
    await make(
        "calendar/events",
        title="Surprise meeting",
        start_at=item["start_at"],
        end_at=item["end_at"],
    )
    r = await client.post(f"/planner/proposals/{p['id']}/approve")
    assert r.status_code == 409 and r.json()["code"] == "proposal_stale"
    assert await _feed_blocks(client) == []  # nothing half-applied


async def test_reject_and_supersede(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    await make("tasks", title="t", estimated_minutes=30)
    first = await make("planner/proposals", days=1)
    second = await make("planner/proposals", days=1)
    assert (await client.get(f"/planner/proposals/{first['id']}")).json()["status"] == "superseded"
    r = await client.post(f"/planner/proposals/{first['id']}/approve")
    assert r.json()["code"] == "proposal_not_pending"
    r = await client.post(f"/planner/proposals/{second['id']}/reject")
    assert r.json()["status"] == "rejected"
    listing = (await client.get("/planner/proposals")).json()
    assert [x["status"] for x in listing] == ["rejected", "superseded"]


async def test_missed_sessions_are_replanned(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    task = await make("tasks", title="Probability set", estimated_minutes=60)
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    old = await make(
        f"tasks/{task['id']}/sessions",
        start_at=(now - timedelta(hours=3)).isoformat(),
        end_at=(now - timedelta(hours=2)).isoformat(),
    )
    p = await make("planner/proposals", days=2)
    actions = Counter(i["action"] for i in p["items"])
    assert actions["mark_missed"] == 1 and actions["create"] >= 1
    await client.post(f"/planner/proposals/{p['id']}/approve")
    s = (await client.get(f"/sessions/{old['id']}")).json()
    assert s["status"] == "missed"


async def test_no_availability(client: AsyncClient, make: Make) -> None:
    await make("tasks", title="t", estimated_minutes=30)
    r = await client.post("/planner/proposals", json={"days": 2})
    assert r.status_code == 422 and r.json()["code"] == "no_availability"


async def test_blocked_tasks_are_skipped_with_warning(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    first = await make("tasks", title="Prereq", status="backlog")
    second = await make("tasks", title="Follow-up", estimated_minutes=30)
    r = await client.post(
        f"/tasks/{second['id']}/dependencies", json={"depends_on_task_id": first["id"]}
    )
    assert r.status_code in (200, 201, 204), r.text
    p = await make("planner/proposals", days=2)
    assert any(w["kind"] == "blocked" and w["task_id"] == second["id"] for w in p["warnings"])
    assert not any(i["task_id"] == second["id"] for i in p["items"])


async def test_other_users_cannot_see_proposals(
    client: AsyncClient, other: AsyncClient, make: Make
) -> None:
    await _always_available(client)
    await make("tasks", title="t", estimated_minutes=30)
    p = await make("planner/proposals", days=1)
    r = await other.get(f"/planner/proposals/{p['id']}")
    assert r.status_code == 404
