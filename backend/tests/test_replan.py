"""P2.4: background re-planning. The job notices missed sessions and sessions that clash
with the calendar or availability, and *prepares* a proposal; nothing changes until the user
approves it. It never overrides a plan the user is reviewing, and never repeats itself."""

from collections import Counter
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.time import local_today
from app.modules.planner import replan

Make = Callable[..., Any]
IST = ZoneInfo("Asia/Kolkata")


async def _available(client: AsyncClient, start: str = "00:00", end: str = "23:45") -> None:
    windows = [{"weekday": d, "start_time": start, "end_time": end} for d in range(7)]
    r = await client.put("/me/availability", json={"windows": windows})
    assert r.status_code == 200, r.text


def _at(d: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(d, time(hour, minute), tzinfo=IST)


def _tomorrow() -> date:
    return local_today("Asia/Kolkata") + timedelta(days=1)


async def _session(
    make: Make, task_id: str, start: datetime, minutes: int = 60, **kw: Any
) -> dict[str, Any]:
    return await make(
        f"tasks/{task_id}/sessions",
        start_at=start.isoformat(),
        end_at=(start + timedelta(minutes=minutes)).isoformat(),
        **kw,
    )


async def _past_session(make: Make, task_id: str, ended_minutes_ago: int) -> dict[str, Any]:
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    return await _session(make, task_id, now - timedelta(minutes=ended_minutes_ago + 60))


async def _check(client: AsyncClient) -> dict[str, Any]:
    r = await client.post("/planner/replan")
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


async def _proposal(client: AsyncClient, pid: str) -> dict[str, Any]:
    return (await client.get(f"/planner/proposals/{pid}")).json()  # type: ignore[no-any-return]


async def test_nothing_to_do(client: AsyncClient, make: Make) -> None:
    await _available(client)
    task = await make("tasks", title="Read", estimated_minutes=60)
    await _session(make, task["id"], _at(_tomorrow(), 10))
    r = await _check(client)
    assert r == {"missed": 0, "conflicts": 0, "proposal_id": None, "skipped": "nothing_to_do"}
    assert (await client.get("/planner/proposals")).json() == []
    assert (await client.get("/dashboard/today")).json()["pending_plan"] is None


async def test_missed_session_prepares_a_proposal(client: AsyncClient, make: Make) -> None:
    await _available(client)
    task = await make("tasks", title="Probability set", estimated_minutes=60)
    old = await _past_session(make, task["id"], ended_minutes_ago=120)

    r = await _check(client)
    assert r["missed"] == 1 and r["conflicts"] == 0 and r["proposal_id"]
    p = await _proposal(client, r["proposal_id"])
    assert p["status"] == "pending" and p["title"] == "Re-plan: 1 missed session"
    assert p["request"]["kind"] == "auto"
    actions = Counter(i["action"] for i in p["items"])
    assert actions["mark_missed"] == 1 and actions["create"] >= 1

    # Nothing changed yet; the dashboard shows the badge.
    assert (await client.get(f"/sessions/{old['id']}")).json()["status"] == "planned"
    badge = (await client.get("/dashboard/today")).json()["pending_plan"]
    assert badge["id"] == p["id"] and badge["automatic"] is True
    assert badge["item_count"] == len(p["items"])

    # Prepared by the system, recorded as such.
    log = (
        await client.get(
            "/activity", params={"entity_type": "schedule_proposal", "entity_id": p["id"]}
        )
    ).json()["items"]
    assert log and log[0]["actor"] == "system"

    r = await client.post(f"/planner/proposals/{p['id']}/approve")
    assert r.status_code == 200, r.text
    assert (await client.get(f"/sessions/{old['id']}")).json()["status"] == "missed"
    assert (await _check(client))["skipped"] == "nothing_to_do"
    assert (await client.get("/dashboard/today")).json()["pending_plan"] is None


async def test_recently_ended_sessions_get_a_grace_period(client: AsyncClient, make: Make) -> None:
    await _available(client)
    task = await make("tasks", title="Essay", estimated_minutes=60)
    await _past_session(make, task["id"], ended_minutes_ago=5)
    assert (await _check(client))["skipped"] == "nothing_to_do"


async def test_completed_tasks_are_ignored(client: AsyncClient, make: Make) -> None:
    await _available(client)
    task = await make("tasks", title="Done already", estimated_minutes=60)
    await _past_session(make, task["id"], ended_minutes_ago=120)
    r = await client.patch(f"/tasks/{task['id']}", json={"status": "completed"})
    assert r.status_code == 200, r.text
    assert (await _check(client))["skipped"] == "nothing_to_do"


async def test_never_repeats_the_same_problems(client: AsyncClient, make: Make) -> None:
    await _available(client)
    task = await make("tasks", title="Lab report", estimated_minutes=120)
    await _past_session(make, task["id"], ended_minutes_ago=120)

    first = await _check(client)
    assert (await _check(client))["skipped"] == "already_proposed"
    await client.post(f"/planner/proposals/{first['proposal_id']}/reject")
    # A rejected automatic plan stays rejected while nothing changes.
    assert (await _check(client))["skipped"] == "already_proposed"

    # New trouble → a fresh proposal.
    await _past_session(make, task["id"], ended_minutes_ago=300)
    second = await _check(client)
    assert second["missed"] == 2 and second["proposal_id"] not in (None, first["proposal_id"])


async def test_new_trouble_replaces_an_automatic_plan(client: AsyncClient, make: Make) -> None:
    await _available(client)
    task = await make("tasks", title="Flashcards", estimated_minutes=120)
    await _past_session(make, task["id"], ended_minutes_ago=120)
    first = await _check(client)
    await _past_session(make, task["id"], ended_minutes_ago=300)
    second = await _check(client)
    assert second["proposal_id"] != first["proposal_id"]
    assert (await _proposal(client, first["proposal_id"]))["status"] == "superseded"


async def test_leaves_a_plan_the_user_is_reviewing(client: AsyncClient, make: Make) -> None:
    await _available(client)
    task = await make("tasks", title="Graph theory", estimated_minutes=60)
    other = await make("tasks", title="Lecture notes", estimated_minutes=60)
    mine = await make("planner/proposals", days=2, task_ids=[other["id"]])
    await _past_session(make, task["id"], ended_minutes_ago=120)

    r = await _check(client)
    assert r["skipped"] == "user_reviewing" and r["missed"] == 1
    assert (await _proposal(client, mine["id"]))["status"] == "pending"
    badge = (await client.get("/dashboard/today")).json()["pending_plan"]
    assert badge["id"] == mine["id"] and badge["automatic"] is False


async def test_clash_with_a_new_event_is_moved(client: AsyncClient, make: Make) -> None:
    await _available(client)
    task = await make("tasks", title="C++ templates", estimated_minutes=60)
    day = _tomorrow()
    s = await _session(make, task["id"], _at(day, 10))
    await make(
        "calendar/events",
        title="Dentist",
        start_at=_at(day, 10, 30).isoformat(),
        end_at=_at(day, 11, 30).isoformat(),
    )

    r = await _check(client)
    assert r["conflicts"] == 1 and r["missed"] == 0
    p = await _proposal(client, r["proposal_id"])
    assert p["title"] == "Re-plan: 1 clash with your calendar"
    [move] = p["items"]
    assert move["action"] == "move" and move["session_id"] == s["id"]
    new_start = datetime.fromisoformat(move["start_at"])
    assert not (new_start < _at(day, 11, 30) and new_start + timedelta(hours=1) > _at(day, 10, 30))

    r2 = await client.post(f"/planner/proposals/{p['id']}/approve")
    assert r2.status_code == 200, r2.text
    after = (await client.get(f"/sessions/{s['id']}")).json()
    assert datetime.fromisoformat(after["planned_start_at"]) == new_start
    assert (await _check(client))["skipped"] == "nothing_to_do"


async def test_availability_change_is_noticed(client: AsyncClient, make: Make) -> None:
    await _available(client)
    task = await make("tasks", title="Evening reading", estimated_minutes=60)
    day = _tomorrow()
    s = await _session(make, task["id"], _at(day, 20))
    assert (await _check(client))["skipped"] == "nothing_to_do"

    await _available(client, "09:00", "17:00")
    r = await _check(client)
    assert r["conflicts"] == 1
    [move] = (await _proposal(client, r["proposal_id"]))["items"]
    assert move["session_id"] == s["id"]
    local = datetime.fromisoformat(move["start_at"]).astimezone(IST)
    assert time(9) <= local.time() and (local + timedelta(hours=1)).time() <= time(17)


async def test_fixed_sessions_are_left_alone(client: AsyncClient, make: Make) -> None:
    await _available(client, "09:00", "17:00")
    task = await make("tasks", title="Exam", estimated_minutes=60)
    await _session(make, task["id"], _at(_tomorrow(), 20), flexibility="fixed")
    assert (await _check(client))["skipped"] == "nothing_to_do"


async def test_without_availability_only_missed_counts(client: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="Anything", estimated_minutes=60)
    await _session(make, task["id"], _at(_tomorrow(), 10))
    assert (await _check(client))["skipped"] == "nothing_to_do"


async def test_run_all_checks_every_user(
    db: AsyncSession, client: AsyncClient, other: AsyncClient, make: Make
) -> None:
    await _available(client)
    task = await make("tasks", title="Missed work", estimated_minutes=60)
    await _past_session(make, task["id"], ended_minutes_ago=120)

    maker = async_sessionmaker(
        bind=db.bind, expire_on_commit=False, join_transaction_mode="create_savepoint"
    )
    stats = await replan.run_all(maker)
    assert stats["users"] >= 2 and stats["proposals"] == 1 and stats["errors"] == 0
    assert (await client.get("/dashboard/today")).json()["pending_plan"]["automatic"] is True
    assert (await other.get("/dashboard/today")).json()["pending_plan"] is None
    # Idempotent: a second run prepares nothing new.
    assert (await replan.run_all(maker))["proposals"] == 0


def test_celery_wiring() -> None:
    from app.worker import celery_app

    assert "planner.replan_all" in celery_app.tasks
    entry = celery_app.conf.beat_schedule["replan-every-interval"]
    assert entry["task"] == "planner.replan_all" and entry["schedule"] == 30 * 60
