"""P3.4: habits. Streak and adherence rules (pure, fixed dates), the habit API, ticking
within the 7-day window, the dashboard's "Habits today", and goal health from habits."""

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import local_today
from app.modules.goals.progress import combine_health, habit_health
from app.modules.habits import stats
from app.modules.habits.models import Habit, HabitLog, HabitSchedule
from app.shared.enums import GoalStatus

Make = Callable[..., Any]
TZ = "Asia/Kolkata"
MON = date(2026, 11, 16)  # a Monday

daily = stats.Rule(HabitSchedule.daily)


def _counts(*days: date, n: int = 1) -> dict[date, int]:
    return dict.fromkeys(days, n)


# --- pure rules ------------------------------------------------------------------------


def test_daily_streak_counts_back_and_today_does_not_break_it() -> None:
    today = MON + timedelta(days=6)
    counts = _counts(*(today - timedelta(days=i) for i in range(1, 4)))  # 3 days before today
    assert stats.streak(daily, counts, MON, today) == 3  # today unticked: still 3
    counts[today] = 1
    assert stats.streak(daily, counts, MON, today) == 4
    del counts[today - timedelta(days=2)]
    assert stats.streak(daily, counts, MON, today) == 2  # a gap breaks it


def test_target_count_must_be_reached() -> None:
    rule = stats.Rule(HabitSchedule.daily, target_count=3)
    assert not stats.is_done(rule, {MON: 2}, MON)
    assert stats.is_done(rule, {MON: 3}, MON)
    assert stats.streak(rule, {MON: 2}, MON, MON) == 0


def test_weekday_habit_skips_unscheduled_days() -> None:
    rule = stats.Rule(HabitSchedule.weekdays, weekdays=[0, 2, 4])  # Mon, Wed, Fri
    today = MON + timedelta(days=7)  # next Monday, unticked
    counts = _counts(MON, MON + timedelta(days=2), MON + timedelta(days=4))
    assert stats.streak(rule, counts, MON, today) == 3
    # 3 scheduled days kept of 3 (today is open and unticked, so it isn't due yet).
    assert stats.adherence(rule, counts, MON, today, 30) == 1.0
    assert stats.on_today_list(rule, counts, today)
    assert not stats.on_today_list(rule, counts, MON + timedelta(days=1))


def test_weekly_streak_in_weeks() -> None:
    rule = stats.Rule(HabitSchedule.weekly, times_per_week=2)
    start = MON - timedelta(days=14)
    counts = _counts(
        start, start + timedelta(days=3), start + timedelta(days=8), start + timedelta(days=9)
    )
    today = MON + timedelta(days=2)  # current week has nothing yet
    assert stats.streak(rule, counts, start, today) == 2
    counts[MON] = counts[MON + timedelta(days=1)] = 1
    assert stats.streak(rule, counts, start, today) == 3
    # Week 2 only had one: the streak is just the current week.
    del counts[start + timedelta(days=9)]
    assert stats.streak(rule, counts, start, today) == 1


def test_weekly_first_partial_week_asks_for_less() -> None:
    rule = stats.Rule(HabitSchedule.weekly, times_per_week=3)
    start = MON + timedelta(days=5)  # created on a Saturday: only 2 days that week
    counts = _counts(start, start + timedelta(days=1))
    today = start + timedelta(days=2)  # next Monday
    assert stats.streak(rule, counts, start, today) == 1
    assert stats.adherence(rule, counts, start, today, 30) == 1.0


def test_adherence_windows_and_open_today() -> None:
    today = MON + timedelta(days=9)
    start = MON
    counts = _counts(*(MON + timedelta(days=i) for i in range(0, 9, 2)))  # days 0,2,4,6,8
    # 9 past days (0..8), 5 kept; today unticked is not due.
    assert stats.adherence(daily, counts, start, today, 30) == pytest.approx(5 / 9)
    counts[today] = 1
    assert stats.adherence(daily, counts, start, today, 30) == pytest.approx(6 / 10)
    # A 3-day window: days 7, 8, 9.
    assert stats.adherence(daily, counts, start, today, 3) == pytest.approx(2 / 3)
    assert stats.adherence(daily, {}, today, today, 30) is None  # nothing due yet


def test_weekly_adherence_caps_each_week() -> None:
    rule = stats.Rule(HabitSchedule.weekly, times_per_week=2)
    start = MON - timedelta(days=7)
    counts = _counts(*(start + timedelta(days=i) for i in range(7)))  # all 7 days of week 1
    today = MON + timedelta(days=6)  # week 2 last day, nothing done
    # Week 1: 2 of 2 (capped); week 2 is still open: nothing counted against.
    assert stats.adherence(rule, counts, start, today, 30) == 1.0
    today = MON + timedelta(days=7)  # week 2 closed with 0
    assert stats.adherence(rule, counts, start, today, 30) == pytest.approx(2 / 4)


def test_weekly_on_today_list_until_quota_met() -> None:
    rule = stats.Rule(HabitSchedule.weekly, times_per_week=2)
    wed = MON + timedelta(days=2)
    assert stats.on_today_list(rule, _counts(MON), wed)
    assert not stats.on_today_list(rule, _counts(MON, MON + timedelta(days=1)), wed)
    # Ticked today after the quota was met before: still shown (as done).
    assert stats.on_today_list(rule, _counts(MON, MON + timedelta(days=1), wed), wed)


def test_goal_health_combines_timeline_and_habits() -> None:
    assert habit_health(0.85) == "on_track"
    assert habit_health(0.7) == "at_risk"
    assert habit_health(0.3) == "off_track"
    active = GoalStatus.active
    assert combine_health("on_track", None, active) == "on_track"
    assert combine_health(None, 0.9, active) == "on_track"
    assert combine_health("on_track", 0.5, active) == "off_track"
    assert combine_health("off_track", 0.95, active) == "off_track"
    assert combine_health(None, 0.1, GoalStatus.completed) is None


# --- API -------------------------------------------------------------------------------


def _today() -> date:
    return local_today(TZ)


async def _put_log(
    client: AsyncClient, habit_id: str, day: date, count: int, expected: int = 200
) -> Any:
    r = await client.put(f"habits/{habit_id}/logs/{day.isoformat()}", json={"count": count})
    assert r.status_code == expected, r.text
    return r.json()


async def test_create_and_validate_schedules(client: AsyncClient, make: Make) -> None:
    h = await make("habits", name="Read 20 pages")
    assert h["schedule"] == "daily" and h["target_count"] == 1
    assert h["on_today_list"] and h["streak"] == 0 and h["adherence_30"] is None

    w = await make("habits", name="Gym", schedule="weekly", times_per_week=3, weekdays=[1])
    assert w["times_per_week"] == 3 and w["weekdays"] is None  # only the field the schedule uses

    await make("habits", 422, name="Bad", schedule="weekly")
    await make("habits", 422, name="Bad", schedule="weekdays", weekdays=[])
    await make("habits", 422, name="Bad", schedule="weekdays", weekdays=[7])
    r = await client.post("habits", json={"name": "read 20 PAGES"})
    assert r.status_code == 409 and r.json()["code"] == "habit_name_taken"

    wd = await make("habits", name="Swim", schedule="weekdays", weekdays=[4, 0, 0])
    assert wd["weekdays"] == [0, 4]
    # Switching schedule drops the old field and needs the new one.
    r = await client.patch(f"habits/{wd['id']}", json={"schedule": "weekly"})
    assert r.status_code == 422 and r.json()["code"] == "habit_schedule_invalid"
    r = await client.patch(f"habits/{wd['id']}", json={"schedule": "weekly", "times_per_week": 2})
    assert r.status_code == 200
    assert r.json()["weekdays"] is None and r.json()["times_per_week"] == 2


async def test_tick_increment_and_backfill_window(client: AsyncClient, make: Make) -> None:
    h = await make("habits", name="Water", target_count=3)
    today = _today()
    out = await _put_log(client, h["id"], today, 2)
    assert out["today_count"] == 2 and not out["done_today"]
    out = await _put_log(client, h["id"], today, 3)
    assert out["done_today"] and out["streak"] == 1

    # Back-fill the last days; the habit's start moves back with them.
    for i in range(1, 4):
        out = await _put_log(client, h["id"], today - timedelta(days=i), 3)
    assert out["streak"] == 4 and out["start_date"] == (today - timedelta(days=3)).isoformat()
    assert out["adherence_30"] == 1.0
    assert [d["day"] for d in out["days"]][-1] == today.isoformat()

    r = await client.put(
        f"habits/{h['id']}/logs/{(today - timedelta(days=8)).isoformat()}", json={"count": 1}
    )
    assert r.status_code == 422 and r.json()["code"] == "habit_day_out_of_range"
    r = await client.put(
        f"habits/{h['id']}/logs/{(today + timedelta(days=1)).isoformat()}", json={"count": 1}
    )
    assert r.status_code == 422

    out = await _put_log(client, h["id"], today - timedelta(days=2), 0)  # clears the day
    assert out["streak"] == 2

    acts = (await client.get(f"activity?entity_type=habit&entity_id={h['id']}")).json()
    items = acts["items"] if isinstance(acts, dict) else acts
    assert any(f"count@{today.isoformat()}" in (a["changes"] or {}) for a in items)


async def test_archive_hides_and_blocks_ticks(client: AsyncClient, make: Make) -> None:
    h = await make("habits", name="Journal")
    await client.patch(f"habits/{h['id']}", json={"archived": True})
    assert (await client.get("habits")).json() == []
    assert len((await client.get("habits?include_archived=true")).json()) == 1
    r = await client.put(f"habits/{h['id']}/logs/{_today().isoformat()}", json={"count": 1})
    assert r.status_code == 409 and r.json()["code"] == "habit_archived"


async def test_reorder_delete_and_isolation(
    client: AsyncClient, other: AsyncClient, make: Make
) -> None:
    a = await make("habits", name="A")
    b = await make("habits", name="B")
    r = await client.post(f"habits/{b['id']}/move", json={"before_id": a["id"]})
    assert r.status_code == 200
    assert [h["name"] for h in (await client.get("habits")).json()] == ["B", "A"]

    assert (await other.get(f"habits/{a['id']}")).status_code == 404
    r = await other.put(f"habits/{a['id']}/logs/{_today().isoformat()}", json={"count": 1})
    assert r.status_code == 404

    assert (await client.delete(f"habits/{a['id']}")).status_code == 204
    assert (await client.get(f"habits/{a['id']}")).status_code == 404


async def test_dashboard_habits_today(client: AsyncClient, make: Make) -> None:
    today = _today()
    d = await make("habits", name="Meditate")
    not_today = [(today.weekday() + 1) % 7]
    await make("habits", name="Long run", schedule="weekdays", weekdays=not_today)
    await _put_log(client, d["id"], today, 1)

    body = (await client.get("dashboard/today")).json()
    assert [h["name"] for h in body["habits"]["habits"]] == ["Meditate"]
    assert body["habits"]["done"] == 1 and body["habits"]["total"] == 1
    assert "habits" in [w["id"] for w in body["layout"]["widgets"]]


async def test_habit_adherence_counts_toward_goal_health(
    client: AsyncClient, make: Make, db: AsyncSession
) -> None:
    goal = await make("goals", title="Get fit", horizon="quarterly")
    assert goal["health"] is None  # no target date, no habits

    h = await make("habits", name="Stretch", goal_id=goal["id"])
    # Created 10 days ago and kept on 3 of the 10 past days: 30% → off track.
    today = _today()
    await db.execute(
        sa.update(Habit)
        .where(Habit.id == h["id"])
        .values(created_at=datetime.now(UTC) - timedelta(days=10))
    )
    me = (await client.get("auth/me")).json()
    for i in (1, 2, 3):
        db.add(HabitLog(user_id=me["id"], habit_id=h["id"], day=today - timedelta(days=i), count=1))
    await db.flush()

    g = (await client.get(f"goals/{goal['id']}")).json()
    assert g["habit_adherence"] == pytest.approx(0.3, abs=0.01)
    assert g["health"] == "off_track"

    # Deleting the goal unlinks the habit.
    assert (await client.delete(f"goals/{goal['id']}")).status_code == 204
    assert (await client.get(f"habits/{h['id']}")).json()["goal_id"] is None


def test_weekly_adherence_uses_whole_weeks() -> None:
    rule = stats.Rule(HabitSchedule.weekly, times_per_week=2)
    start = MON - timedelta(days=14)
    counts = _counts(
        start, start + timedelta(days=1), MON - timedelta(days=7), MON - timedelta(days=6)
    )
    today = MON + timedelta(days=2)
    # A 5-day window starts on Saturday of last week; that week is judged as a whole (met).
    assert stats.adherence(rule, counts, start, today, 5) == 1.0
