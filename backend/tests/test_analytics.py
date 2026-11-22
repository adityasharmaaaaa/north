"""P3.5: focus and learning analytics (read models, user's timezone)."""

import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import local_midnight, local_today
from app.modules.learning.analytics import streaks
from app.modules.learning.models import CardReview, CardState, TopicRevision
from app.modules.learning.schemas import StudyDay
from app.modules.sessions.analytics import Span, best_hour, heatmap, week_start, window
from app.modules.sessions.schemas import HeatCell

Make = Callable[..., Any]
TZ = "Asia/Kolkata"


def _ist(d: date, hour: int, minute: int = 0) -> datetime:
    return local_midnight(d, TZ) + timedelta(hours=hour, minutes=minute)


# --- pure functions ----------------------------------------------------------------------


def test_window_is_whole_weeks_ending_with_this_one() -> None:
    wed = date(2026, 11, 25)
    assert week_start(wed, 0) == date(2026, 11, 23)
    assert week_start(wed, 6) == date(2026, 11, 22)  # weeks starting Sunday
    assert window(wed, 3, 0) == [date(2026, 11, 9), date(2026, 11, 16), date(2026, 11, 23)]


def test_heatmap_spreads_minutes_over_local_hours() -> None:
    mon = date(2026, 11, 23)
    # 09:30-11:00 IST (a half-hour offset from UTC), 90 focused minutes, rated 8.
    a = Span(_ist(mon, 9, 30), _ist(mon, 11), 90, 8)
    # 10:00-10:40 with a 10-minute pause: 30 focused minutes, unrated.
    b = Span(_ist(mon, 10), _ist(mon, 10, 40), 30, None)
    cells = {(c.weekday, c.hour): c for c in heatmap([a, b], TZ)}
    assert set(cells) == {(0, 9), (0, 10)}
    assert cells[(0, 9)].minutes == 30 and cells[(0, 9)].avg_rating == 8
    assert cells[(0, 10)].minutes == 90 and cells[(0, 10)].sessions == 2
    # The rating is weighted by rated minutes only.
    assert cells[(0, 10)].avg_rating == 8 and cells[(0, 10)].rated_minutes == 60

    # No end time: minutes run on from the start. Crossing midnight changes the weekday.
    late = Span(_ist(mon, 23, 30), None, 60, 4)
    cells = {(c.weekday, c.hour): c.minutes for c in heatmap([late], TZ)}
    assert cells == {(0, 23): 30, (1, 0): 30}


def test_best_hour_needs_enough_rated_focus() -> None:
    def cell(hour: int, minutes: int, rating: float | None) -> HeatCell:
        return HeatCell(
            weekday=0,
            hour=hour,
            minutes=minutes,
            sessions=1,
            avg_rating=rating,
            rated_minutes=minutes if rating else 0,
        )

    assert best_hour([cell(9, 30, 10)]) is None  # too little to judge
    assert best_hour([cell(9, 30, 10), cell(14, 120, 6), cell(20, 90, 7)]) == 20
    # Ties go to the hour with more focus.
    assert best_hour([cell(9, 60, 7), cell(14, 120, 7)]) == 14


def test_streaks_ignore_an_unstudied_today() -> None:
    today = date(2026, 11, 22)

    def days(*offsets: int) -> list[StudyDay]:
        return [StudyDay(day=today - timedelta(days=o), minutes=30) for o in offsets]

    assert streaks(days(1, 2, 3, 6, 7), today) == (3, 3)
    assert streaks(days(0, 1, 5, 6, 7, 8), today) == (2, 4)
    assert streaks(days(2, 3), today) == (0, 2)
    assert streaks([], today) == (0, 0)


# --- endpoints ---------------------------------------------------------------------------


async def test_focus_analytics(client: AsyncClient, make: Make) -> None:
    today = local_today(TZ)
    goal = await make("goals", title="Ship the thesis", horizon="quarterly")
    task = await make("tasks", title="Write chapter 2", goal_id=goal["id"])
    other = await make("tasks", title="Inbox zero")
    day = today - timedelta(days=2)
    await make(
        f"tasks/{task['id']}/sessions/log",
        actual_start_at=_ist(day, 9, 30).isoformat(),
        actual_end_at=_ist(day, 11).isoformat(),
    )
    await make(f"tasks/{other['id']}/sessions/log", actual_minutes=20)

    # A planned block that was missed, and one that was kept.
    for status in ("missed", "completed"):
        s = await make(
            f"tasks/{task['id']}/sessions",
            start_at=_ist(day, 14).isoformat(),
            end_at=_ist(day, 15).isoformat(),
        )
        body: dict[str, Any] = {"status": status}
        if status == "completed":
            body["actual_minutes"] = 45
        r = await client.patch(f"/sessions/{s['id']}", json=body)
        assert r.status_code == 200, r.text

    r = await client.get("/focus/analytics", params={"weeks": 4})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["weeks"] == 4 and len(a["weekly"]) == 4 and a["end"] == today.isoformat()
    assert a["total_minutes"] == 90 + 20 + 45 and a["sessions"] == 3
    assert sum(c["minutes"] for c in a["heatmap"]) == a["total_minutes"]
    assert sum(w["actual_minutes"] for w in a["weekly"]) == a["total_minutes"]
    assert sum(w["planned_minutes"] for w in a["weekly"]) == 120
    assert sum(w["blocks_resolved"] for w in a["weekly"]) == 2
    assert sum(w["blocks_kept"] for w in a["weekly"]) == 1
    by_goal = {(s["goal"] or {}).get("title"): s["minutes"] for s in a["by_goal"]}
    assert by_goal == {"Ship the thesis": 135, None: 20}

    assert (await client.get("/focus/analytics", params={"weeks": 0})).status_code == 422


async def test_learning_analytics(client: AsyncClient, make: Make, db: AsyncSession) -> None:
    today = local_today(TZ)
    me = (await client.get("/auth/me")).json()
    user_id = uuid.UUID(me["id"])
    subject = await make("subjects", name="Probability")
    archived = await make("subjects", name="Latin")
    rv = await make(f"subjects/{subject['id']}/topics", title="Random variables", confidence=2)
    ex = await make(f"subjects/{subject['id']}/topics", title="Expectation")
    old = await make(f"subjects/{archived['id']}/topics", title="Declensions", confidence=5)

    task = await make("tasks", title="Study: Random variables", topic_id=rv["id"])
    await make(
        f"tasks/{task['id']}/sessions/log",
        actual_start_at=_ist(today, 0).isoformat(),
        actual_minutes=25,
    )
    for back in (1, 2):
        await make(
            f"tasks/{task['id']}/sessions/log",
            actual_start_at=_ist(today - timedelta(days=back), 8).isoformat(),
            actual_minutes=40,
        )
    # Ad-hoc study on the archived subject still counts and brings the subject along.
    r = await client.post("/focus/start", json={"mode": "stopwatch", "topic_id": old["id"]})
    assert r.status_code == 201
    focus = r.json()
    await client.post(f"/focus/{focus['id']}/stop", json={})
    await client.patch(f"/sessions/{focus['id']}", json={"actual_minutes": 15})
    assert (await client.patch(f"/subjects/{archived['id']}", json={"archived": True})).is_success
    # Work that isn't study doesn't count.
    plain = await make("tasks", title="Taxes")
    await make(f"tasks/{plain['id']}/sessions/log", actual_minutes=60)

    r = await client.patch(f"/topics/{rv['id']}", json={"status": "completed"})
    assert r.status_code == 200, r.text

    # Card history: a first review, a late review, and an on-time lapse.
    card = await make(f"topics/{rv['id']}/cards", prompt="E[X]?", answer="Mean")
    card_id = uuid.UUID(card["id"])
    d = lambda n: _ist(today - timedelta(days=n), 12)  # noqa: E731
    for at, rating, state, next_due in [
        (d(10), 3, CardState.learning, d(7)),
        (d(6), 3, CardState.review, d(2)),
        (d(3), 1, CardState.review, d(2)),
    ]:
        db.add(
            CardReview(
                user_id=user_id,
                card_id=card_id,
                rating=rating,
                reviewed_at=at,
                state_before=state,
                next_due=next_due,
            )
        )
    # A revision done a day late, and one overdue now.
    for due, done in [(today - timedelta(days=6), d(5)), (today - timedelta(days=2), None)]:
        db.add(
            TopicRevision(
                user_id=user_id,
                topic_id=uuid.UUID(ex["id"]) if done is None else uuid.UUID(old["id"]),
                step=0,
                interval_days=1,
                due_on=due,
                done_at=done,
                recall=3 if done else None,
            )
        )
    await db.flush()

    r = await client.get("/learning/analytics", params={"weeks": 4})
    assert r.status_code == 200, r.text
    a = r.json()
    assert [s["name"] for s in a["subjects"]] == ["Probability", "Latin"]
    assert a["total_minutes"] == 25 + 40 + 40 + 15
    assert a["week_minutes"] == a["weekly"][-1]["minutes"]
    per_subject: dict[str, int] = {}
    for w in a["weekly"]:
        for s in w["by_subject"]:
            per_subject[s["subject_id"]] = per_subject.get(s["subject_id"], 0) + s["minutes"]
    assert per_subject == {subject["id"]: 105, archived["id"]: 15}

    # Confidence covers active subjects only.
    conf = {c["confidence"]: c["topics"] for c in a["confidence"]}
    assert conf == {None: 1, 1: 0, 2: 1, 3: 0, 4: 0, 5: 0} and a["topics_total"] == 2
    assert a["topics_completed"] == 1 and a["topics_completed_before"] == 0

    assert a["card_reviews"] == 3 and a["retention"] == 0.5
    assert a["card_adherence"] == {"on_time": 1, "total": 2}
    assert a["revision_adherence"] == {"on_time": 0, "total": 1}
    assert a["overdue_revisions"] == 1

    assert len(a["days"]) == (today - date.fromisoformat(a["start"])).days + 1
    assert a["current_streak"] == 3 and a["study_days"] >= 3

    dash = (await client.get("/dashboard/today")).json()
    assert dash["learning_week_minutes"] == a["week_minutes"]
    assert "learning" in [w["id"] for w in dash["layout"]["widgets"]]


async def test_analytics_are_per_user(client: AsyncClient, other: AsyncClient, make: Make) -> None:
    task = await make("tasks", title="Mine")
    await make(f"tasks/{task['id']}/sessions/log", actual_minutes=30)
    a = (await other.get("/focus/analytics")).json()
    assert a["total_minutes"] == 0 and a["heatmap"] == [] and a["best_hour"] is None
    b = (await other.get("/learning/analytics")).json()
    assert b["total_minutes"] == 0 and b["retention"] is None and b["current_streak"] == 0
