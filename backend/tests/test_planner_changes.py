"""P2.3: structured schedule changes → proposals (with `move` items), and what-if
simulations that never write anything."""

import uuid
from collections import Counter
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from httpx import AsyncClient

from app.core.time import local_today
from app.modules.planner.engine import GroupCap, PlanSettings, PlanTask, plan

Make = Callable[..., Any]
IST = ZoneInfo("Asia/Kolkata")
MON = datetime(2026, 11, 23, 3, 30, tzinfo=UTC)  # Monday 09:00 IST


def week(hours: int = 8, days: int = 7) -> list[tuple[datetime, datetime]]:
    return [(MON + timedelta(days=d), MON + timedelta(days=d, hours=hours)) for d in range(days)]


# --- engine ----------------------------------------------------------------------------


def test_windows_restrict_a_task() -> None:
    t = uuid.uuid4()
    window = (MON + timedelta(days=2, hours=1), MON + timedelta(days=2, hours=4))
    r = plan(
        [PlanTask(t, 120, windows=(window,))],
        week(),
        MON,
        MON + timedelta(days=7),
        PlanSettings("Asia/Kolkata"),
    )
    assert r.blocks and all(window[0] <= b.start and b.end <= window[1] for b in r.blocks)


def test_single_block_stays_near_preferred_start() -> None:
    t = uuid.uuid4()
    pref = MON + timedelta(days=3, hours=2)
    r = plan(
        [PlanTask(t, 150, single=True, preferred=pref)],
        week(),
        MON,
        MON + timedelta(days=7),
        PlanSettings("Asia/Kolkata", max_block=60),
    )
    assert len(r.blocks) == 1 and r.blocks[0].minutes == 150
    assert r.blocks[0].start == pref


def test_group_cap_limits_minutes_per_day() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    first = MON.astimezone(IST).date()
    r = plan(
        [PlanTask(a, 120), PlanTask(b, 120)],
        week(days=2),
        MON,
        MON + timedelta(days=2),
        PlanSettings(
            "Asia/Kolkata", group_caps=(GroupCap(frozenset({a, b}), 60, frozenset({first})),)
        ),
    )
    day1 = sum(x.minutes for x in r.blocks if x.start.astimezone(IST).date() == first)
    assert day1 <= 60
    assert sum(x.minutes for x in r.blocks) > 60  # the rest went to day two


# --- API -------------------------------------------------------------------------------


async def _always_available(client: AsyncClient) -> None:
    windows = [{"weekday": d, "start_time": "00:00", "end_time": "23:45"} for d in range(7)]
    r = await client.put("/me/availability", json={"windows": windows})
    assert r.status_code == 200, r.text


def _at(d: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(d, time(hour, minute), tzinfo=IST)


def _day(iso: str) -> date:
    return datetime.fromisoformat(iso).astimezone(IST).date()


async def _session(
    make: Make, task_id: str, start: datetime, minutes: int = 60, **kw: Any
) -> dict[str, Any]:
    return await make(
        f"tasks/{task_id}/sessions",
        start_at=start.isoformat(),
        end_at=(start + timedelta(minutes=minutes)).isoformat(),
        **kw,
    )


TOMORROW = lambda: local_today("Asia/Kolkata") + timedelta(days=1)  # noqa: E731


async def test_keep_free_moves_sessions_off_the_day(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    task = await make("tasks", title="C++ templates", estimated_minutes=60)
    day = TOMORROW()
    s = await _session(make, task["id"], _at(day, 10))

    p = await make("planner/changes", changes=[{"kind": "keep_free", "dates": [day.isoformat()]}])
    moves = [i for i in p["items"] if i["action"] == "move"]
    assert len(moves) == 1 and moves[0]["session_id"] == s["id"]
    assert _day(moves[0]["start_at"]) != day
    assert datetime.fromisoformat(moves[0]["from_start_at"]) == _at(day, 10)
    assert not [i for i in p["items"] if i["action"] == "create"]

    # Nothing moved until approval; then the same session's block moves.
    assert (await client.get(f"/sessions/{s['id']}")).json()["planned_start_at"] == s[
        "planned_start_at"
    ]
    r = await client.post(f"/planner/proposals/{p['id']}/approve")
    assert r.status_code == 200, r.text
    after = (await client.get(f"/sessions/{s['id']}")).json()
    assert after["status"] == "planned"
    assert datetime.fromisoformat(after["planned_start_at"]) == datetime.fromisoformat(
        moves[0]["start_at"]
    )


async def test_move_session_to_another_day_same_time(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    task = await make("tasks", title="Probability", estimated_minutes=60)
    day = TOMORROW()
    s = await _session(make, task["id"], _at(day, 18, 30))
    target = day + timedelta(days=1)
    p = await make(
        "planner/changes",
        changes=[
            {"kind": "move_sessions", "session_ids": [s["id"]], "to_date": target.isoformat()}
        ],
    )
    (item,) = p["items"]
    assert item["action"] == "move"
    assert datetime.fromisoformat(item["start_at"]) == _at(target, 18, 30)


async def test_fixed_sessions_are_never_moved(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    task = await make("tasks", title="Lab exam prep", estimated_minutes=60)
    day = TOMORROW()
    await _session(make, task["id"], _at(day, 9), flexibility="fixed")
    p = await make("planner/changes", changes=[{"kind": "keep_free", "dates": [day.isoformat()]}])
    assert p["items"] == []
    assert [w["kind"] for w in p["warnings"]] == ["fixed"]


async def test_add_time_in_a_window(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    goal = await make("goals", title="Mathematics", horizon="monthly")
    await make("tasks", title="Linear algebra set", goal_id=goal["id"], estimated_minutes=300)
    days = [TOMORROW(), TOMORROW() + timedelta(days=1)]
    p = await make(
        "planner/changes",
        changes=[
            {
                "kind": "add_time",
                "goal_id": goal["id"],
                "minutes_per_day": 120,
                "dates": [d.isoformat() for d in days],
                "start_time": "06:00",
                "end_time": "12:00",
            }
        ],
    )
    creates = [i for i in p["items"] if i["action"] == "create"]
    per_day: Counter[date] = Counter()
    for i in creates:
        start = datetime.fromisoformat(i["start_at"]).astimezone(IST)
        end = datetime.fromisoformat(i["end_at"]).astimezone(IST)
        assert start.date() in days and time(6) <= start.time() and end.time() <= time(12)
        per_day[start.date()] += int((end - start).total_seconds() // 60)
    assert per_day == {days[0]: 120, days[1]: 120}
    assert p["warnings"] == []


async def test_limit_load_moves_the_excess(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    goal = await make("goals", title="Side project", horizon="monthly")
    task = await make("tasks", title="Build API", goal_id=goal["id"], estimated_minutes=180)
    day = TOMORROW()
    for hour in (9, 11, 14):
        await _session(make, task["id"], _at(day, hour))
    p = await make(
        "planner/changes",
        changes=[
            {
                "kind": "limit_load",
                "goal_id": goal["id"],
                "max_minutes_per_day": 60,
                "dates": [day.isoformat()],
            }
        ],
    )
    moves = [i for i in p["items"] if i["action"] == "move"]
    assert len(moves) == 2 and all(_day(i["start_at"]) != day for i in moves)


async def test_move_refused_when_session_changed(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    task = await make("tasks", title="Essay", estimated_minutes=60)
    day = TOMORROW()
    s = await _session(make, task["id"], _at(day, 10))
    p = await make("planner/changes", changes=[{"kind": "keep_free", "dates": [day.isoformat()]}])
    r = await client.patch(
        f"/calendar/events/{s['calendar_event_id']}",
        json={
            "start_at": _at(day, 15).isoformat(),
            "end_at": _at(day, 16).isoformat(),
        },
    )
    assert r.status_code == 200, r.text
    r = await client.post(f"/planner/proposals/{p['id']}/approve")
    assert r.status_code == 409 and r.json()["code"] == "proposal_stale"


async def test_change_validation(client: AsyncClient, make: Make, other: AsyncClient) -> None:
    await _always_available(client)
    far = local_today("Asia/Kolkata") + timedelta(days=60)
    r = await client.post(
        "/planner/changes", json={"changes": [{"kind": "keep_free", "dates": [far.isoformat()]}]}
    )
    assert r.status_code == 422 and r.json()["code"] == "change_out_of_range"

    r = await client.post(
        "/planner/changes",
        json={
            "changes": [
                {
                    "kind": "move_sessions",
                    "session_ids": [str(uuid.uuid4())],
                    "to_date": TOMORROW().isoformat(),
                }
            ]
        },
    )
    assert r.status_code == 422 and r.json()["code"] == "session_not_movable"

    goal = await make("goals", title="Mine", horizon="monthly")
    r = await other.post(
        "/planner/changes",
        json={"changes": [{"kind": "finish_earlier", "goal_id": goal["id"], "days": 3}]},
    )
    assert r.status_code == 404


async def test_finish_earlier_without_dates_warns(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    goal = await make("goals", title="Open-ended", horizon="monthly")
    await make("tasks", title="Something", goal_id=goal["id"], estimated_minutes=60)
    p = await make(
        "planner/changes", changes=[{"kind": "finish_earlier", "goal_id": goal["id"], "days": 5}]
    )
    assert [w["kind"] for w in p["warnings"]] == ["no_deadline"]


# --- what-if ---------------------------------------------------------------------------


async def test_what_if_compares_without_writing(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    target = local_today("Asia/Kolkata") + timedelta(days=6)
    goal = await make("goals", title="Ship app", horizon="monthly", target_date=target.isoformat())
    await make("tasks", title="Write tests", goal_id=goal["id"], estimated_minutes=240)

    r = await client.post(
        "/planner/what-if",
        json={
            "days": 7,
            "days_off": [TOMORROW().isoformat(), (TOMORROW() + timedelta(days=1)).isoformat()],
            "extra_work": [{"label": "C++", "minutes_per_week": 600}],
        },
    )
    assert r.status_code == 200, r.text
    out = r.json()
    base, scen = out["baseline"], out["scenario"]
    assert base["goals"][0]["goal"]["id"] == goal["id"]
    assert base["goals"][0]["on_track"] is True and base["unplaced_minutes"] == 0
    assert scen["free_minutes"] < base["free_minutes"]
    assert scen["extra"][0]["label"] == "C++" and scen["extra"][0]["requested_minutes"] == 600

    # Nothing was stored.
    assert (await client.get("/planner/proposals")).json() == []


async def test_what_if_reports_shortfall(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    r = await client.patch("/me/settings", json={"daily_work_limit_minutes": 60})
    assert r.status_code == 200, r.text
    goal = await make("goals", title="Huge", horizon="monthly")
    await make("tasks", title="Big", goal_id=goal["id"], estimated_minutes=480)
    out = (await client.post("/planner/what-if", json={"days": 2})).json()
    assert out["scenario"] is None
    assert out["baseline"]["unplaced_minutes"] > 0
    assert out["additional_minutes_needed"] > 0


async def test_time_by_goal(client: AsyncClient, make: Make) -> None:
    await _always_available(client)
    goal = await make("goals", title="Fitness", horizon="monthly")
    task = await make("tasks", title="Run", goal_id=goal["id"], estimated_minutes=60)
    await make(f"tasks/{task['id']}/sessions/log", actual_minutes=45)
    await _session(make, task["id"], _at(TOMORROW(), 7))
    out = (await client.post("/planner/what-if", json={"days": 7})).json()
    (row,) = out["time_by_goal"]
    assert row["goal"]["id"] == goal["id"]
    assert row["logged_minutes"] == 45 and row["planned_minutes"] == 60
