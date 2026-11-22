"""P4.2: daily journal. Upsert per local day, blank entries removed, no future days,
up to three of tomorrow's priorities (real tasks) showing on the next day and on the
dashboard, the read-only day summary, streaks and the mood/energy trend."""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from httpx import AsyncClient

from app.core.time import local_today
from app.modules.journal.service import streaks

Make = Callable[..., Any]
TZ = "Asia/Kolkata"


def _today() -> date:
    return local_today(TZ)


def test_streaks() -> None:
    t = date(2026, 11, 22)
    d = lambda n: t - timedelta(days=n)  # noqa: E731
    assert streaks(set(), t) == (0, 0)
    assert streaks({t, d(1), d(2), d(5), d(6)}, t) == (3, 3)
    # Today not written yet: the streak through yesterday is still alive.
    assert streaks({d(1), d(2)}, t) == (2, 2)
    assert streaks({d(2), d(3)}, t) == (0, 2)
    assert streaks({d(10), d(9), d(8), d(7), t}, t) == (1, 4)


async def test_entry_upsert_and_validation(client: AsyncClient) -> None:
    day = _today().isoformat()
    r = await client.get(f"/journal/{day}")
    assert r.status_code == 200
    assert r.json()["entry"]["exists"] is False and r.json()["entry"]["day"] == day

    body = {"accomplished": "Shipped notes", "learned": "  ", "mood": 4, "energy": 3}
    r = await client.put(f"/journal/{day}", json=body)
    assert r.status_code == 200, r.text
    e = r.json()["entry"]
    assert e["exists"] is True and e["accomplished"] == "Shipped notes"
    assert e["learned"] is None and e["mood"] == 4

    r = await client.put(f"/journal/{day}", json={"thoughts": "Calm day", "mood": 5})
    e = r.json()["entry"]
    assert e["accomplished"] is None and e["thoughts"] == "Calm day" and e["energy"] is None

    for bad in ({"mood": 6}, {"energy": 0}):
        assert (await client.put(f"/journal/{day}", json=bad)).status_code == 422
    tomorrow = (_today() + timedelta(days=1)).isoformat()
    r = await client.put(f"/journal/{tomorrow}", json={"mood": 3})
    assert r.status_code == 422 and r.json()["code"] == "journal_future_day"

    # Saving an empty entry removes it.
    r = await client.put(f"/journal/{day}", json={})
    assert r.json()["entry"]["exists"] is False
    assert (await client.get("/journal")).json() == []
    assert (await client.delete(f"/journal/{day}")).status_code == 404


async def test_priorities_carry_to_the_next_day_and_dashboard(
    client: AsyncClient, make: Make
) -> None:
    today = _today()
    yesterday = (today - timedelta(days=1)).isoformat()
    a = await make("tasks", title="Write ADR")
    b = await make("tasks", title="Fix login bug", kind="bug")
    c = await make("tasks", title="c")
    d = await make("tasks", title="d")

    r = await client.put(
        f"/journal/{yesterday}", json={"priority_task_ids": [a["id"], b["id"], c["id"], d["id"]]}
    )
    assert r.status_code == 422
    r = await client.put(f"/journal/{yesterday}", json={"priority_task_ids": [a["id"], a["id"]]})
    assert r.status_code == 422
    r = await client.put(
        f"/journal/{yesterday}",
        json={"priority_task_ids": ["00000000-0000-0000-0000-000000000000"]},
    )
    assert r.status_code == 404 and r.json()["code"] == "task_not_found"

    r = await client.put(f"/journal/{yesterday}", json={"priority_task_ids": [b["id"], a["id"]]})
    assert [t["title"] for t in r.json()["entry"]["priorities"]] == ["Fix login bug", "Write ADR"]

    r = await client.get(f"/journal/{today.isoformat()}")
    assert [t["title"] for t in r.json()["todays_priorities"]] == ["Fix login bug", "Write ADR"]

    dash = (await client.get("/dashboard/today")).json()
    assert dash["journal"]["written"] is False and dash["journal"]["streak"] == 1
    assert [t["title"] for t in dash["journal"]["priorities"]] == ["Fix login bug", "Write ADR"]

    # Priorities are real tasks: completing or deleting one shows here too.
    await client.patch(f"/tasks/{a['id']}", json={"status": "completed"})
    await client.delete(f"/tasks/{b['id']}")
    dash = (await client.get("/dashboard/today")).json()
    assert [(t["title"], t["status"]) for t in dash["journal"]["priorities"]] == [
        ("Write ADR", "completed")
    ]
    items = (await client.get("/journal")).json()
    assert items[0]["day"] == yesterday and items[0]["priority_count"] == 2


async def test_day_summary(client: AsyncClient, make: Make) -> None:
    day = _today().isoformat()
    t = await make("tasks", title="Read paper")
    await client.patch(f"/tasks/{t['id']}", json={"status": "completed"})
    await make(f"tasks/{t['id']}/sessions/log", actual_minutes=45)
    h = await make("habits", name="Meditate")
    await make("habits", name="Stretch")
    await client.put(f"/habits/{h['id']}/logs/{day}", json={"count": 1})

    s = (await client.get(f"/journal/{day}")).json()["summary"]
    assert [x["title"] for x in s["tasks_completed"]] == ["Read paper"]
    assert s["focus_minutes"] == 45
    assert s["habits_done"] == ["Meditate"] and s["habits_total"] == 2

    past = (_today() - timedelta(days=3)).isoformat()
    s = (await client.get(f"/journal/{past}")).json()["summary"]
    assert s == {
        "tasks_completed": [],
        "focus_minutes": 0,
        "habits_done": [],
        "habits_total": None,
        "workouts": [],
        "run_km": 0,
    }


async def test_insights_and_privacy(client: AsyncClient, other: AsyncClient) -> None:
    today = _today()
    for i, (mood, energy) in enumerate([(4, 3), (2, 2), (None, 5)]):
        day = (today - timedelta(days=i)).isoformat()
        r = await client.put(f"/journal/{day}", json={"mood": mood, "energy": energy})
        assert r.status_code == 200
    await client.put(
        f"/journal/{(today - timedelta(days=20)).isoformat()}", json={"thoughts": "old"}
    )

    r = (await client.get("/journal/insights", params={"days": 30})).json()
    assert r["streak"] == 3 and r["longest_streak"] == 3 and r["entries"] == 4
    assert r["avg_mood_7d"] == 3.0 and r["avg_energy_7d"] == 3.33
    assert [p["mood"] for p in r["series"]] == [None, None, 2, 4]

    items = (await client.get("/journal", params={"limit": 2})).json()
    assert [i["day"] for i in items] == [today.isoformat(), (today - timedelta(days=1)).isoformat()]
    older = (await client.get("/journal", params={"before": items[-1]["day"]})).json()
    assert len(older) == 2 and older[-1]["preview"] == "old"

    assert (await other.get("/journal")).json() == []
    r = (await other.get(f"/journal/{today.isoformat()}")).json()
    assert r["entry"]["exists"] is False
    t = (await client.post("/tasks", json={"title": "mine"})).json()
    r = await other.put(f"/journal/{today.isoformat()}", json={"priority_task_ids": [t["id"]]})
    assert r.status_code == 404
