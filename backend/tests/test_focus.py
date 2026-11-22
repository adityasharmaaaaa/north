"""P3.1: the focus timer (start → pause/resume → stop with reflection, or discard), one
running session per user, and the focus summary."""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient

from app.modules.sessions import focus
from app.modules.sessions.models import WorkSession
from app.shared.enums import SessionStatus

Make = Callable[..., Any]


class Clock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC).replace(microsecond=0)

    def __call__(self) -> datetime:
        return self.now

    def tick(self, minutes: float) -> None:
        self.now += timedelta(minutes=minutes)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Iterator[Clock]:
    c = Clock()
    monkeypatch.setattr(focus, "utcnow", c)
    yield c


async def _start(client: AsyncClient, expected: int = 201, **body: Any) -> dict[str, Any]:
    r = await client.post("/focus/start", json=body)
    assert r.status_code == expected, r.text
    return r.json()  # type: ignore[no-any-return]


async def _post(client: AsyncClient, path: str, expected: int = 200, **body: Any) -> Any:
    r = await client.post(path, json=body)
    assert r.status_code == expected, r.text
    return r.json() if r.content else None


def test_focused_seconds_excludes_pauses() -> None:
    t0 = datetime(2026, 11, 23, 4, 0, tzinfo=UTC)
    s = WorkSession(status=SessionStatus.in_progress, actual_start_at=t0, paused_seconds=300)
    assert focus.focused_seconds(s, t0 + timedelta(minutes=30)) == 25 * 60
    s.paused_at = t0 + timedelta(minutes=20)  # paused 10 min ago, still paused
    assert focus.focused_seconds(s, t0 + timedelta(minutes=30)) == 15 * 60
    assert focus.focused_seconds(WorkSession(), t0) == 0


async def test_ad_hoc_session_with_pauses_and_reflection(client: AsyncClient, clock: Clock) -> None:
    assert (await client.get("/focus/current")).json() is None
    s = await _start(client, mode="stopwatch")
    assert s["status"] == "in_progress" and s["task_id"] is None and s["mode"] == "stopwatch"
    assert (await client.get("/focus/current")).json()["id"] == s["id"]

    clock.tick(10)
    paused = await _post(client, f"/focus/{s['id']}/pause")
    assert paused["paused_at"] is not None
    clock.tick(5)
    resumed = await _post(client, f"/focus/{s['id']}/resume")
    assert resumed["paused_at"] is None and resumed["paused_seconds"] == 300
    clock.tick(25)

    done = await _post(
        client,
        f"/focus/{s['id']}/stop",
        focus_rating=8,
        distractions=2,
        distraction_notes="phone",
        difficulty=4,
        productivity=5,
        work_done="Proved the lemma",
    )
    assert done["status"] == "completed" and done["actual_minutes"] == 35
    assert done["focus_rating"] == 8 and done["distractions"] == 2
    assert done["work_done"] == "Proved the lemma"
    assert (await client.get("/focus/current")).json() is None


async def test_stopping_while_paused_counts_the_pause(client: AsyncClient, clock: Clock) -> None:
    s = await _start(client)
    clock.tick(20)
    await _post(client, f"/focus/{s['id']}/pause")
    clock.tick(30)
    done = await _post(client, f"/focus/{s['id']}/stop", status="partial")
    assert done["status"] == "partial" and done["actual_minutes"] == 20


async def test_only_one_running_session(client: AsyncClient, make: Make, clock: Clock) -> None:
    await _start(client)
    r = await client.post("/focus/start", json={})
    assert r.status_code == 409 and r.json()["code"] == "focus_already_running"

    task = await make("tasks", title="Other")
    tomorrow = clock.now + timedelta(days=1)
    planned = await make(
        f"tasks/{task['id']}/sessions",
        start_at=tomorrow.isoformat(),
        end_at=(tomorrow + timedelta(hours=1)).isoformat(),
    )
    r = await client.patch(f"/sessions/{planned['id']}", json={"status": "in_progress"})
    assert r.status_code == 409 and r.json()["code"] == "focus_already_running"


async def test_running_planned_block_is_adopted(
    client: AsyncClient, make: Make, clock: Clock
) -> None:
    task = await make("tasks", title="Linear algebra", estimated_minutes=60)
    planned = await make(
        f"tasks/{task['id']}/sessions",
        start_at=(clock.now + timedelta(minutes=5)).isoformat(),
        end_at=(clock.now + timedelta(minutes=65)).isoformat(),
    )
    s = await _start(client, task_id=task["id"])
    assert s["id"] == planned["id"] and s["calendar_event_id"] == planned["calendar_event_id"]

    # Discarding puts it back to planned, block intact.
    await _post(client, f"/focus/{s['id']}/discard", expected=204)
    back = (await client.get(f"/sessions/{s['id']}")).json()
    assert back["status"] == "planned" and back["actual_start_at"] is None
    assert back["planned_start_at"] == planned["planned_start_at"] and back["mode"] is None

    s = await _start(client, session_id=planned["id"], mode="countdown", target_minutes=45)
    assert s["id"] == planned["id"] and s["target_minutes"] == 45
    clock.tick(40)
    await _post(client, f"/focus/{s['id']}/stop")
    t = (await client.get(f"/tasks/{task['id']}")).json()
    assert t["actual_minutes"] == 40


async def test_task_without_running_block_gets_a_new_session(
    client: AsyncClient, make: Make, clock: Clock
) -> None:
    task = await make("tasks", title="Kafka internals")
    later = clock.now + timedelta(hours=3)
    planned = await make(
        f"tasks/{task['id']}/sessions",
        start_at=later.isoformat(),
        end_at=(later + timedelta(hours=1)).isoformat(),
    )
    s = await _start(client, task_id=task["id"])
    assert s["id"] != planned["id"] and s["calendar_event_id"] is None
    assert s["task"]["title"] == "Kafka internals"
    # An ad-hoc session is deleted on discard.
    await _post(client, f"/focus/{s['id']}/discard", expected=204)
    assert (await client.get(f"/sessions/{s['id']}")).status_code == 404


async def test_validation(client: AsyncClient, make: Make, other: AsyncClient) -> None:
    r = await client.post("/focus/start", json={"mode": "countdown"})
    assert r.status_code == 422

    done = await make("tasks", title="Finished")
    await client.patch(f"/tasks/{done['id']}", json={"status": "completed"})
    r = await client.post("/focus/start", json={"task_id": done["id"]})
    assert r.status_code == 422 and r.json()["code"] == "task_closed"

    # Pomodoro takes its interval from settings.
    await client.patch("/me/settings", json={"pomodoro_work_minutes": 50})
    s = await _start(client)
    assert s["mode"] == "pomodoro" and s["target_minutes"] == 50

    r = await client.post(f"/focus/{s['id']}/stop", json={"focus_rating": 11})
    assert r.status_code == 422
    # Someone else can't touch it.
    r = await other.post(f"/focus/{s['id']}/pause")
    assert r.status_code == 404

    await _post(client, f"/focus/{s['id']}/stop")
    r = await client.post(f"/focus/{s['id']}/pause")
    assert r.status_code == 409 and r.json()["code"] == "focus_not_running"
    r = await client.post(
        "/focus/start", json={"session_id": s["id"]}
    )  # already completed → not startable
    assert r.status_code == 422 and r.json()["code"] == "session_not_startable"


async def test_summary(client: AsyncClient, clock: Clock) -> None:
    empty = (await client.get("/focus/summary")).json()
    assert empty == {
        "today_minutes": 0,
        "week_minutes": 0,
        "daily_target_minutes": None,
        "weekly_target_minutes": None,
        "sessions_today": 0,
        "avg_focus_rating_7d": None,
    }
    r = await client.patch(
        "/me/settings",
        json={"daily_focus_target_minutes": 180, "weekly_focus_target_minutes": 900},
    )
    assert r.status_code == 200, r.text
    clock.now = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=50)
    for rating in (6, 9):
        s = await _start(client, mode="stopwatch")
        clock.tick(20)
        await _post(client, f"/focus/{s['id']}/stop", focus_rating=rating)
    out = (await client.get("/focus/summary")).json()
    assert out["daily_target_minutes"] == 180 and out["weekly_target_minutes"] == 900
    assert out["avg_focus_rating_7d"] == 7.5 and out["week_minutes"] >= 40
    # Sessions straddling local midnight may land on yesterday; the count matches minutes.
    assert out["today_minutes"] == 20 * out["sessions_today"]


async def test_pomodoro_rounds(client: AsyncClient, clock: Clock) -> None:
    s = await _start(client, mode="pomodoro", target_minutes=25)
    assert s["cycles"] == 0 and s["interval_started_at"] is not None

    # A short pause mid-round is not a finished round.
    clock.tick(10)
    assert (await _post(client, f"/focus/{s['id']}/pause"))["cycles"] == 0
    clock.tick(2)
    resumed = await _post(client, f"/focus/{s['id']}/resume")
    assert datetime.fromisoformat(resumed["interval_started_at"]) == clock.now

    # A full round (a few seconds late, as a throttled tab would be) counts.
    clock.tick(25.2)
    on_break = await _post(client, f"/focus/{s['id']}/pause")
    assert on_break["cycles"] == 1
    clock.tick(5)
    await _post(client, f"/focus/{s['id']}/resume")
    clock.tick(24.5)
    assert (await _post(client, f"/focus/{s['id']}/pause"))["cycles"] == 2

    done = await _post(client, f"/focus/{s['id']}/stop")
    assert done["actual_minutes"] == round(10 + 25.2 + 24.5)
