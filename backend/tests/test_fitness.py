"""P4.3: fitness and health. Records (heaviest, Epley 1RM, most reps, fastest 1/5/10 km),
"last time" prefill, routines, runs, meals and saved meals, water, the body log, weekly
targets in IST, goal health from workouts, the journal's day summary and the dashboard."""

from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from httpx import AsyncClient

from app.core.time import local_today
from app.modules.fitness import stats
from app.modules.fitness.stats import RunLike, SetLike

Make = Callable[..., Any]
TZ = "Asia/Kolkata"
IST = ZoneInfo(TZ)


def _today() -> date:
    return local_today(TZ)


def _ist(d: date, hh: int, mm: int = 0) -> str:
    return datetime.combine(d, time(hh, mm), tzinfo=IST).astimezone(UTC).isoformat()


# --- pure ------------------------------------------------------------------------------


def test_epley_and_records() -> None:
    assert stats.epley(100, 1) == 100
    assert round(stats.epley(100, 5), 2) == 116.67
    assert stats.epley(100, 0) == 0
    r = stats.records([SetLike(5, 100), SetLike(1, 110), SetLike(12, None), SetLike(8, 90)])
    assert r.max_weight_kg == 110 and r.max_reps == 12
    assert r.best_e1rm_kg == 116.67  # 5 x 100 beats the 110 single and 8 x 90 (114)
    assert stats.volume([SetLike(5, 100), SetLike(10, None)]) == 500


def test_set_records_need_history() -> None:
    assert stats.set_records(SetLike(5, 100), []) == []
    prev = [SetLike(5, 100)]
    assert stats.set_records(SetLike(5, 105), prev) == ["weight", "e1rm"]
    assert stats.set_records(SetLike(8, 95), prev) == ["e1rm", "reps"]
    assert stats.set_records(SetLike(5, 100), prev) == []
    # Bodyweight: only reps.
    assert stats.set_records(SetLike(15, None), [SetLike(12, None)]) == ["reps"]
    assert stats.annotate_sets([SetLike(5, 100), SetLike(5, 105), SetLike(5, 100)]) == [
        [],
        ["weight", "e1rm"],
        [],
    ]


def test_run_records() -> None:
    five = RunLike(5000, 1500)  # 5:00 /km
    assert stats.pace_s_per_km(5000, 1500) == 300
    best = stats.best_efforts([five, RunLike(1000, 240), RunLike(10000, 3300)])
    assert best == {"1k": 240, "5k": 300, "10k": 330}
    # A 6 km run at 4:50 beats 5k (and 1k? no: 290 > 240).
    assert stats.run_records(RunLike(6000, 1740), [five, RunLike(1000, 240)]) == ["5k"]
    assert stats.run_records(RunLike(5000, 1400), []) == []
    assert stats.annotate_runs([five, RunLike(5000, 1450)]) == [[], ["1k", "5k"]]


def test_workout_adherence_by_week() -> None:
    sun = date(2026, 11, 22)  # a Sunday
    start = date(2026, 10, 1)
    per_day = {sun - timedelta(days=i): 1 for i in (0, 2, 4, 7, 9)}
    # This week: 3 of 3; last week: 2 of 3; earlier weeks in the window: 0 of 3.
    a = stats.workout_adherence(per_day, 3, start, sun, 30)
    assert a is not None and round(a, 4) == round(5 / 15, 4)
    # The open week only counts what's done; a fresh start has nothing due.
    assert stats.workout_adherence({}, 3, sun, sun) is None
    assert stats.workout_adherence({sun: 1}, 3, sun, sun) == 1.0
    assert stats.rolling_mean(
        [(sun - timedelta(days=8), 80), (sun - timedelta(days=1), 78), (sun, 77)]
    ) == [80, 78, 77.5]


# --- exercises and routines ------------------------------------------------------------


async def test_library_and_exercises(client: AsyncClient, make: Make, other: AsyncClient) -> None:
    lib = (await client.get("fitness/exercises")).json()
    names = {e["name"] for e in lib}
    assert {"Bench press", "Squat", "Pull-up", "Plank"} <= names
    # Seeded once.
    assert len((await client.get("fitness/exercises")).json()) == len(lib)

    e = await make("fitness/exercises", name="Face pull", muscle_group="shoulders")
    assert e["kind"] == "strength" and e["set_count"] == 0
    r = await client.post("fitness/exercises", json={"name": "face PULL", "muscle_group": "back"})
    assert r.status_code == 409 and r.json()["code"] == "exercise_name_taken"
    assert (await other.get(f"fitness/exercises/{e['id']}")).status_code == 404

    # Used exercises can't be deleted, only archived.
    w = await make("fitness/workouts", name="Pull day")
    await make(f"fitness/workouts/{w['id']}/sets", exercise_id=e["id"], reps=15, weight_kg=20)
    r = await client.delete(f"fitness/exercises/{e['id']}")
    assert r.status_code == 409 and r.json()["code"] == "exercise_in_use"
    r = await client.patch(f"fitness/exercises/{e['id']}", json={"archived": True})
    assert r.json()["archived_at"] is not None and r.json()["set_count"] == 1
    assert e["id"] not in {x["id"] for x in (await client.get("fitness/exercises")).json()}
    unused = await make("fitness/exercises", name="Cable fly", muscle_group="chest")
    assert (await client.delete(f"fitness/exercises/{unused['id']}")).status_code == 204


async def _ex(client: AsyncClient, name: str) -> str:
    lib = (await client.get("fitness/exercises")).json()
    return next(e["id"] for e in lib if e["name"] == name)


async def test_routines(client: AsyncClient, make: Make) -> None:
    bench, row = await _ex(client, "Bench press"), await _ex(client, "Barbell row")
    r = await make(
        "fitness/routines",
        name="Upper A",
        exercises=[
            {"exercise_id": bench, "target_sets": 3, "target_reps": 5, "target_weight_kg": 80},
            {"exercise_id": row, "target_sets": 4, "target_reps": 8},
        ],
    )
    assert [i["exercise"]["name"] for i in r["exercises"]] == ["Bench press", "Barbell row"]
    assert r["exercises"][0]["target_weight_kg"] == 80 and r["last_done"] is None

    r2 = await client.patch(
        f"fitness/routines/{r['id']}", json={"exercises": [{"exercise_id": row}]}
    )
    assert [i["target_sets"] for i in r2.json()["exercises"]] == [3]
    bad = await client.post(
        "fitness/routines",
        json={
            "name": "Bad",
            "exercises": [{"exercise_id": "0190a0b0-0000-7000-8000-000000000000"}],
        },
    )
    assert bad.status_code == 404 and bad.json()["code"] == "exercise_not_found"
    dup = await client.post("fitness/routines", json={"name": "upper a"})
    assert dup.status_code == 409


# --- workouts, sets and records --------------------------------------------------------


async def test_workout_from_routine_last_time_and_records(client: AsyncClient, make: Make) -> None:
    bench = await _ex(client, "Bench press")
    pullup = await _ex(client, "Pull-up")
    routine = await make(
        "fitness/routines",
        name="Push",
        exercises=[{"exercise_id": bench, "target_sets": 3, "target_reps": 5}],
    )
    d = _today() - timedelta(days=3)
    w1 = await make(
        "fitness/workouts",
        routine_id=routine["id"],
        started_at=_ist(d, 7),
        ended_at=_ist(d, 8),
    )
    assert w1["name"] == "Push" and w1["day"] == d.isoformat()
    assert w1["exercises"][0]["target_reps"] == 5 and w1["exercises"][0]["sets"] == []
    for kg in (80, 80, 82.5):
        s = await make(f"fitness/workouts/{w1['id']}/sets", exercise_id=bench, reps=5, weight_kg=kg)
    # 82.5 beat the 80s logged before it in the same workout.
    assert s["records"] == ["weight", "e1rm"] and s["weight_kg"] == 82.5
    await make(f"fitness/workouts/{w1['id']}/sets", exercise_id=pullup, reps=8)

    w2 = await make("fitness/workouts", routine_id=routine["id"])
    block = w2["exercises"][0]
    assert block["last_time"]["day"] == d.isoformat()
    assert [x["weight_kg"] for x in block["last_time"]["sets"]] == [80, 80, 82.5]
    # The pull-ups weren't in the routine, so they don't show until logged.
    assert len(w2["exercises"]) == 1

    s = await make(f"fitness/workouts/{w2['id']}/sets", exercise_id=bench, reps=8, weight_kg=80)
    assert s["records"] == ["e1rm", "reps"]
    s = await make(f"fitness/workouts/{w2['id']}/sets", exercise_id=pullup, reps=10)
    assert s["records"] == ["reps"]
    detail = (await client.get(f"fitness/workouts/{w2['id']}")).json()
    assert [b["exercise"]["name"] for b in detail["exercises"]] == ["Bench press", "Pull-up"]
    assert detail["exercises"][1]["last_time"]["sets"][0]["reps"] == 8
    assert detail["record_count"] == 2 and detail["volume_kg"] == 640

    # Editing a set re-computes its badge; an empty set is refused.
    r = await client.patch(f"fitness/sets/{s['id']}", json={"reps": 6})
    assert r.json()["records"] == []
    r = await client.patch(f"fitness/sets/{s['id']}", json={"reps": None})
    assert r.status_code == 422 and r.json()["code"] == "set_empty"
    r = await client.post(f"fitness/workouts/{w2['id']}/sets", json={"exercise_id": bench})
    assert r.status_code == 422

    ex = (await client.get(f"fitness/exercises/{bench}")).json()
    assert ex["records"]["max_weight_kg"] == 82.5 and ex["records"]["max_reps"] == 8
    assert ex["records"]["best_e1rm_kg"] == round(80 * (1 + 8 / 30), 2)
    assert ex["last_time"]["workout_id"] == w2["id"]

    # Finish, list and delete.
    r = await client.patch(f"fitness/workouts/{w2['id']}", json={"ended_at": _ist(d, 6)})
    assert r.status_code == 422 and r.json()["code"] == "workout_ends_before_start"
    r = await client.post(
        "fitness/workouts",
        json={"started_at": (datetime.now(UTC) + timedelta(hours=2)).isoformat()},
    )
    assert r.status_code == 422 and r.json()["code"] == "workout_in_future"
    listed = (await client.get(f"fitness/workouts?from={d.isoformat()}")).json()
    assert [x["id"] for x in listed] == [w2["id"], w1["id"]]
    assert listed[1]["exercise_names"] == ["Bench press", "Pull-up"]
    assert (await client.delete(f"fitness/workouts/{w1['id']}")).status_code == 204
    # With w1 gone, w2's sets are the first history: no badges.
    detail = (await client.get(f"fitness/workouts/{w2['id']}")).json()
    assert detail["record_count"] == 0


# --- runs ------------------------------------------------------------------------------


async def test_runs_and_pace_records(client: AsyncClient, make: Make) -> None:
    t = _today()
    r1 = await make(
        "fitness/runs", day=(t - timedelta(days=2)).isoformat(), distance_m=5000, duration_s=1800
    )
    assert r1["pace_s_per_km"] == 360 and r1["records"] == []
    r2 = await make("fitness/runs", day=t.isoformat(), distance_m=5200, duration_s=1690)
    assert r2["records"] == ["1k", "5k"]
    future = await client.post(
        "fitness/runs",
        json={"day": (t + timedelta(days=1)).isoformat(), "distance_m": 1000, "duration_s": 300},
    )
    assert future.status_code == 422 and future.json()["code"] == "run_in_future"
    r = await client.patch(f"fitness/runs/{r2['id']}", json={"duration_s": 2000})
    assert r.json()["records"] == []
    assert len((await client.get(f"fitness/runs?from={t.isoformat()}")).json()) == 1


# --- nutrition, water, body ------------------------------------------------------------


async def test_meals_in_local_days_and_saved_meals(client: AsyncClient, make: Make) -> None:
    y = _today() - timedelta(days=1)
    # 23:30 IST is 18:00 UTC: it belongs to that local day, not the next.
    await make(
        "fitness/meals",
        name="Dal rice",
        eaten_at=_ist(y, 23, 30),
        kcal=600,
        protein_g=22,
        carbs_g=90,
        fat_g=12,
    )
    await make("fitness/meals", name="Oats", eaten_at=_ist(y, 0, 10), kcal=350, protein_g=12.5)
    meals = (await client.get(f"fitness/meals?day={y.isoformat()}")).json()
    assert [m["name"] for m in meals] == ["Oats", "Dal rice"]
    assert (await client.get(f"fitness/meals?day={_today().isoformat()}")).json() == []

    m = await make("fitness/meals", name="Whey shake", kcal=120, protein_g=24, save=True)
    saved = (await client.get("fitness/saved-meals")).json()
    assert [s["name"] for s in saved] == ["Whey shake"] and saved[0]["protein_g"] == 24
    logged = await make(f"fitness/saved-meals/{saved[0]['id']}/log")
    assert logged["kcal"] == 120 and logged["id"] != m["id"]
    r = await client.post("fitness/saved-meals", json={"name": "whey SHAKE"})
    assert r.status_code == 409

    today = (await client.get("fitness/today")).json()
    assert today["totals"]["kcal"] == 240 and today["totals"]["protein_g"] == 48
    r = await client.patch(f"fitness/meals/{m['id']}", json={"kcal": 130})
    assert r.json()["kcal"] == 130
    assert (await client.delete(f"fitness/meals/{m['id']}")).status_code == 204


async def test_water_and_body_log(client: AsyncClient) -> None:
    t = _today().isoformat()
    assert (await client.put(f"fitness/water/{t}", json={"ml": 750})).json()["ml"] == 750
    assert (await client.put(f"fitness/water/{t}", json={"ml": 1500})).json()["ml"] == 1500
    assert (await client.get("fitness/today")).json()["water_ml"] == 1500
    await client.put(f"fitness/water/{t}", json={"ml": 0})
    assert (await client.get("fitness/today")).json()["water_ml"] == 0

    body = {"weight_kg": 74.6, "sleep_minutes": 435, "measurements": {" Waist ": 82.04}}
    r = await client.put(f"fitness/body/{t}", json=body)
    out = r.json()
    assert out["exists"] and out["measurements"] == {"waist": 82.0} and out["weight_kg"] == 74.6
    r = await client.put(f"fitness/body/{t}", json={"weight_kg": 10})
    assert r.status_code == 422
    tomorrow = (_today() + timedelta(days=1)).isoformat()
    r = await client.put(f"fitness/body/{tomorrow}", json={"weight_kg": 74})
    assert r.status_code == 422 and r.json()["code"] == "body_in_future"
    assert (await client.put(f"fitness/body/{t}", json={})).json()["exists"] is False
    assert (await client.get(f"fitness/body?from={t}&to={t}")).json() == []


# --- targets, goal health, today, insights, journal, dashboard -------------------------


async def test_targets_and_goal_health(client: AsyncClient, make: Make) -> None:
    goal = await make("goals", title="Get strong", horizon="quarterly")
    r = await client.patch(
        "fitness/targets",
        json={
            "weekly_workout_target": 3,
            "daily_protein_g_target": 140,
            "workout_goal_id": goal["id"],
        },
    )
    assert r.status_code == 200 and r.json()["workout_goal"]["title"] == "Get strong"
    # Nothing done this week yet: the open week asks for nothing.
    g = (await client.get(f"goals/{goal['id']}")).json()
    assert g["workout_adherence"] is None
    await make("fitness/workouts", name="Legs")
    g = (await client.get(f"goals/{goal['id']}")).json()
    assert g["workout_adherence"] == 1.0 and g["health"] == "on_track"

    r = await client.patch("fitness/targets", json={"daily_protein_g_target": None})
    assert r.json()["daily_protein_g_target"] is None and r.json()["weekly_workout_target"] == 3
    bad = await client.patch(
        "fitness/targets", json={"workout_goal_id": "0190a0b0-0000-7000-8000-000000000000"}
    )
    assert bad.status_code == 404
    assert (await client.delete(f"goals/{goal['id']}")).status_code == 204
    assert (await client.get("fitness/targets")).json()["workout_goal_id"] is None


async def test_today_insights_journal_and_dashboard(client: AsyncClient, make: Make) -> None:
    t = _today()
    bench = await _ex(client, "Bench press")
    w = await make("fitness/workouts", name="Push")
    await make(f"fitness/workouts/{w['id']}/sets", exercise_id=bench, reps=5, weight_kg=60)
    await make("fitness/runs", day=t.isoformat(), distance_m=3000, duration_s=1000)
    await client.put(f"fitness/body/{t.isoformat()}", json={"weight_kg": 75})
    await make("fitness/meals", name="Lunch", kcal=700, protein_g=35)
    await client.patch("fitness/targets", json={"weekly_workout_target": 4})

    today = (await client.get("fitness/today")).json()
    assert today["week_workouts"] == 1 and today["week_run_km"] == 3
    assert today["open_workout"]["id"] == w["id"] and today["workouts"][0]["volume_kg"] == 300
    assert today["targets"]["weekly_workout_target"] == 4 and today["body"]["weight_kg"] == 75

    ins = (await client.get("fitness/insights?weeks=4")).json()
    assert len(ins["weeks"]) == 4 and ins["weeks"][-1]["workouts"] == 1
    assert ins["weeks"][-1]["volume_kg"] == 300 and ins["weeks"][-1]["run_km"] == 3
    assert ins["weight"] == [{"day": t.isoformat(), "weight_kg": 75, "avg_7": 75}]
    assert ins["nutrition"][0]["kcal"] == 700
    assert ins["exercise_records"][0]["records"]["max_weight_kg"] == 60
    assert [r["distance"] for r in ins["run_records"]] == ["1k"]

    day = (await client.get(f"journal/{t.isoformat()}")).json()
    assert day["summary"]["workouts"] == ["Push"] and day["summary"]["run_km"] == 3

    dash = (await client.get("dashboard/today")).json()
    assert dash["fitness"]["week_workouts"] == 1
    assert "fitness" in {wd["id"] for wd in dash["layout"]["widgets"]}


async def test_isolation(client: AsyncClient, other: AsyncClient, make: Make) -> None:
    w = await make("fitness/workouts", name="Mine")
    run = await make("fitness/runs", day=_today().isoformat(), distance_m=1000, duration_s=300)
    meal = await make("fitness/meals", name="Mine", kcal=1)
    assert (await other.get(f"fitness/workouts/{w['id']}")).status_code == 404
    assert (await other.delete(f"fitness/runs/{run['id']}")).status_code == 404
    assert (await other.patch(f"fitness/meals/{meal['id']}", json={"kcal": 2})).status_code == 404
    mine = await _ex(client, "Squat")
    r = await other.post(f"fitness/workouts/{w['id']}/sets", json={"exercise_id": mine, "reps": 5})
    assert r.status_code == 404
    ow = (await other.post("fitness/workouts", json={})).json()
    r = await other.post(f"fitness/workouts/{ow['id']}/sets", json={"exercise_id": mine, "reps": 5})
    assert r.status_code == 404 and r.json()["code"] == "exercise_not_found"
