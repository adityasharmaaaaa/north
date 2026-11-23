"""P6.5: cross-domain analytics. Ranks and Spearman (ties, perfect, constant), lagged
pairing, week starts; then the endpoint over seeded days: weekly series, a sleep → deep work
association found only with enough days, time by area, goal pace, plan reliability, and
privacy."""

from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient

from app.modules.analytics import stats

Make = Callable[..., Any]
IST = ZoneInfo("Asia/Kolkata")


def test_ranks_and_spearman() -> None:
    assert stats.ranks([10, 20, 20, 5]) == [2.0, 3.5, 3.5, 1.0]
    assert stats.spearman([1, 2, 3, 4], [10, 20, 30, 1000]) == pytest.approx(1.0)
    assert stats.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert stats.spearman([1, 1, 1], [1, 2, 3]) is None
    assert stats.strength(0.65) == "strong" and stats.strength(-0.45) == "moderate"
    assert stats.strength(0.31) == "weak"


def test_pairing_and_weeks() -> None:
    d = date(2026, 11, 23)  # a Monday
    x = {d: 1.0, d + timedelta(days=1): 2.0}
    y = {d + timedelta(days=1): 5.0, d + timedelta(days=2): 7.0}
    assert stats.paired(x, y, 0) == ([2.0], [5.0])
    assert stats.paired(x, y, 1) == ([1.0, 2.0], [5.0, 7.0])
    assert stats.week_start(date(2026, 11, 26), 0) == d
    assert stats.week_start(date(2026, 11, 26), 6) == date(2026, 11, 22)  # Sunday starts


async def test_cross_domain_analytics(client: AsyncClient, other: AsyncClient, make: Make) -> None:
    today = datetime.now(IST).date()
    area = await make("areas", name="Career")
    goal = await make(
        "goals",
        title="Ship thesis",
        horizon="quarterly",
        area_id=area["id"],
        target_date=(today + timedelta(days=60)).isoformat(),
    )
    task = await make("tasks", title="Write", goal_id=goal["id"], estimated_minutes=600)
    done = await make("tasks", title="Outline", goal_id=goal["id"])
    await client.patch(f"/tasks/{done['id']}", json={"status": "completed"})

    # 20 days: more sleep, more deep work the same day; mood logged too.
    for n in range(20):
        day = today - timedelta(days=n + 1)
        sleep = 360 + (n % 5) * 30
        r = await client.put(f"/fitness/body/{day.isoformat()}", json={"sleep_minutes": sleep})
        assert r.status_code == 200, r.text
        start = datetime.combine(day, time(10, 0), IST)
        r = await client.post(
            f"/tasks/{task['id']}/sessions/log",
            json={"actual_start_at": start.isoformat(), "actual_minutes": sleep // 4},
        )
        assert r.status_code == 201, r.text
        r = await client.put(
            f"/journal/{day.isoformat()}", json={"mood": 2 + n % 3, "thoughts": "ok"}
        )
        assert r.status_code == 200, r.text

    # Plan reliability: one block kept, one missed, both in the past.
    when = datetime.combine(today - timedelta(days=1), time(15, 0), IST)
    kept = (
        await client.post(
            f"/tasks/{task['id']}/sessions",
            json={"start_at": when.isoformat(), "end_at": (when + timedelta(hours=1)).isoformat()},
        )
    ).json()
    later = when + timedelta(hours=2)
    (
        await client.post(
            f"/tasks/{task['id']}/sessions",
            json={
                "start_at": later.isoformat(),
                "end_at": (later + timedelta(hours=1)).isoformat(),
            },
        )
    ).json()
    r = await client.patch(
        f"/sessions/{kept['id']}", json={"status": "completed", "actual_minutes": 55}
    )
    assert r.status_code == 200, r.text

    r = await client.get("/analytics", params={"weeks": 4})
    assert r.status_code == 200, r.text
    a = r.json()
    assert len(a["weeks"]) == 4 and a["min_days"] == 14
    assert sum(w["deep_work_minutes"] for w in a["weeks"]) >= 20 * 90
    assert any(w["sleep_minutes_avg"] for w in a["weeks"]) and any(
        w["mood_avg"] for w in a["weeks"]
    )
    assert sum(w["tasks_done"] for w in a["weeks"]) == 1

    rel = {(x["x"], x["y"], x["lag_days"]): x for x in a["relationships"]}
    sleep_focus = rel[("sleep", "deep_work", 0)]
    assert (
        sleep_focus["rho"] > 0.9
        and sleep_focus["strength"] == "strong"
        and sleep_focus["days"] >= 14
    )

    [career] = [x for x in a["areas"] if x["name"] == "Career"]
    assert career["minutes"] >= 20 * 90 and career["active_goals"] == 1

    [pace] = a["goals"]
    assert (
        pace["title"] == "Ship thesis"
        and pace["tasks_done"] == 1
        and pace["tasks_per_week"] == 0.25
    )

    assert sum(c["planned"] for c in a["reliability"]) == 2
    assert a["kept_rate"] == 0.5
    cell = next(c for c in a["reliability"] if c["hour"] == 15)
    assert cell == {
        "weekday": (today - timedelta(days=1)).weekday(),
        "hour": 15,
        "planned": 1,
        "kept": 1,
    }

    theirs = (await other.get("/analytics")).json()
    assert (
        theirs["relationships"] == []
        and theirs["days_with_data"] == 0
        and theirs["kept_rate"] is None
    )
    assert (await client.get("/analytics", params={"weeks": 2})).status_code == 422


async def test_too_little_data_shows_no_relationships(client: AsyncClient) -> None:
    today = datetime.now(IST).date()
    for n in range(5):
        day = today - timedelta(days=n + 1)
        await client.put(f"/fitness/body/{day.isoformat()}", json={"sleep_minutes": 400 + n * 10})
        await client.put(f"/journal/{day.isoformat()}", json={"mood": 1 + n % 5, "thoughts": "x"})
    a = (await client.get("/analytics")).json()
    assert a["relationships"] == [] and a["days_with_data"] >= 5
