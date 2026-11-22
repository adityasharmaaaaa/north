from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from httpx import AsyncClient

Make = Callable[..., Any]
IST = ZoneInfo("Asia/Kolkata")
NY = ZoneInfo("America/New_York")
MON = datetime(2026, 1, 5, 9, 0, tzinfo=IST)  # a Monday


def iso(d: datetime) -> str:
    return d.isoformat()


async def feed(client: AsyncClient, start: datetime, end: datetime) -> list[dict[str, Any]]:
    r = await client.get("/calendar/feed", params={"start": iso(start), "end": iso(end)})
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


async def weekly(make: Make, **kw: Any) -> dict[str, Any]:
    body = {
        "title": "Lecture",
        "start_at": iso(MON),
        "end_at": iso(MON + timedelta(hours=1)),
        "recurrence_rule": "FREQ=WEEKLY;COUNT=4",
        **kw,
    }
    return await make("calendar/events", **body)  # type: ignore[no-any-return]


async def test_single_event_crud(client: AsyncClient, make: Make) -> None:
    ev = await make(
        "calendar/events",
        title="Dentist",
        start_at=iso(MON),
        end_at=iso(MON + timedelta(minutes=45)),
        flexibility="flexible",
    )
    assert ev["timezone"] == "Asia/Kolkata" and ev["kind"] == "event"
    r = await client.patch(
        f"/calendar/events/{ev['id']}", json={"start_at": iso(MON + timedelta(hours=2))}
    )
    moved = r.json()
    # Moving keeps the duration.
    assert datetime.fromisoformat(moved["end_at"]) - datetime.fromisoformat(
        moved["start_at"]
    ) == timedelta(minutes=45)
    assert (await client.delete(f"/calendar/events/{ev['id']}")).status_code == 204
    assert (await client.get(f"/calendar/events/{ev['id']}")).status_code == 404


async def test_event_validation(client: AsyncClient) -> None:
    r = await client.post(
        "/calendar/events",
        json={"title": "x", "start_at": iso(MON), "end_at": iso(MON - timedelta(hours=1))},
    )
    assert r.status_code == 422
    r = await client.post(
        "/calendar/events",
        json={
            "title": "x",
            "start_at": iso(MON),
            "end_at": iso(MON + timedelta(hours=1)),
            "recurrence_rule": "FREQ=MINUTELY",
        },
    )
    assert r.json()["code"] == "invalid_recurrence"


async def test_all_day_event(make: Make, client: AsyncClient) -> None:
    ev = await make("calendar/events", title="Holiday", all_day=True, start_date="2026-01-26")
    assert ev["end_date"] == "2026-01-27"
    items = await feed(client, datetime(2026, 1, 25, tzinfo=UTC), datetime(2026, 1, 28, tzinfo=UTC))
    assert [(i["title"], i["all_day"], i["start_date"]) for i in items] == [
        ("Holiday", True, "2026-01-26")
    ]


async def test_recurring_expansion_in_feed(make: Make, client: AsyncClient) -> None:
    ev = await weekly(make)
    assert ev["recurrence_until"] is not None
    items = await feed(client, MON - timedelta(days=1), MON + timedelta(days=60))
    assert len(items) == 4
    assert all(i["is_recurring"] and i["series_id"] == ev["id"] for i in items)
    assert items[1]["id"] == f"{ev['id']}:{(MON + timedelta(days=7)).astimezone(UTC).isoformat()}"


async def test_window_limits(client: AsyncClient) -> None:
    r = await client.get(
        "/calendar/feed", params={"start": iso(MON), "end": iso(MON + timedelta(days=90))}
    )
    assert r.json()["code"] == "window_too_large"
    r = await client.get("/calendar/feed", params={"start": iso(MON), "end": iso(MON)})
    assert r.json()["code"] == "invalid_window"


async def test_edit_this_occurrence(make: Make, client: AsyncClient) -> None:
    ev = await weekly(make, flexibility="flexible")
    second = MON + timedelta(days=7)
    r = await client.patch(
        f"/calendar/events/{ev['id']}",
        params={"scope": "this", "occurrence_start": iso(second)},
        json={"start_at": iso(second + timedelta(hours=3)), "title": "Moved lecture"},
    )
    assert r.status_code == 200, r.text
    exc = r.json()
    assert exc["recurrence_parent_id"] == ev["id"]
    items = await feed(client, MON - timedelta(days=1), MON + timedelta(days=60))
    assert len(items) == 4
    moved = [i for i in items if i["is_exception"]]
    assert len(moved) == 1 and moved[0]["title"] == "Moved lecture"
    assert datetime.fromisoformat(moved[0]["start_at"]) == second + timedelta(hours=3)

    # Editing the exception again with scope=this updates the same row.
    r = await client.patch(
        f"/calendar/events/{exc['id']}", params={"scope": "this"}, json={"title": "Again"}
    )
    assert r.json()["id"] == exc["id"]


async def test_occurrence_must_belong_to_series(make: Make, client: AsyncClient) -> None:
    ev = await weekly(make)
    r = await client.patch(
        f"/calendar/events/{ev['id']}",
        params={"scope": "this", "occurrence_start": iso(MON + timedelta(days=1))},
        json={"title": "x"},
    )
    assert r.json()["code"] == "invalid_occurrence"
    r = await client.patch(
        f"/calendar/events/{ev['id']}", params={"scope": "this"}, json={"title": "x"}
    )
    assert r.json()["code"] == "occurrence_required"


async def test_delete_this_occurrence(make: Make, client: AsyncClient) -> None:
    ev = await weekly(make)
    r = await client.delete(
        f"/calendar/events/{ev['id']}",
        params={"scope": "this", "occurrence_start": iso(MON + timedelta(days=14))},
    )
    assert r.status_code == 204
    items = await feed(client, MON - timedelta(days=1), MON + timedelta(days=60))
    assert len(items) == 3


async def test_edit_this_and_following(make: Make, client: AsyncClient) -> None:
    ev = await weekly(make, flexibility="flexible")
    third = MON + timedelta(days=14)
    r = await client.patch(
        f"/calendar/events/{ev['id']}",
        params={"scope": "following", "occurrence_start": iso(third)},
        json={"title": "Advanced lecture"},
    )
    new = r.json()
    assert new["id"] != ev["id"] and new["recurrence_rule"] == "FREQ=WEEKLY;COUNT=2"
    items = await feed(client, MON - timedelta(days=1), MON + timedelta(days=60))
    assert [i["title"] for i in items] == ["Lecture", "Lecture", "Advanced lecture"] * 1 + [
        "Advanced lecture"
    ]


async def test_delete_this_and_following(make: Make, client: AsyncClient) -> None:
    ev = await weekly(make)
    await client.delete(
        f"/calendar/events/{ev['id']}",
        params={"scope": "following", "occurrence_start": iso(MON + timedelta(days=7))},
    )
    items = await feed(client, MON - timedelta(days=1), MON + timedelta(days=60))
    assert len(items) == 1


async def test_edit_all_shifts_series_and_drops_exceptions(make: Make, client: AsyncClient) -> None:
    ev = await weekly(make, flexibility="flexible")
    second = MON + timedelta(days=7)
    await client.patch(
        f"/calendar/events/{ev['id']}",
        params={"scope": "this", "occurrence_start": iso(second)},
        json={"title": "Special"},
    )
    # Dragging the 2nd occurrence by +1h with scope=all moves every occurrence by +1h.
    r = await client.patch(
        f"/calendar/events/{ev['id']}",
        params={"scope": "all", "occurrence_start": iso(second)},
        json={"start_at": iso(second + timedelta(hours=1))},
    )
    assert r.status_code == 200, r.text
    items = await feed(client, MON - timedelta(days=1), MON + timedelta(days=60))
    assert [datetime.fromisoformat(i["start_at"]).astimezone(IST).hour for i in items] == [10] * 4
    assert all(i["title"] == "Lecture" for i in items)


async def test_fixed_events_need_confirmation(make: Make, client: AsyncClient) -> None:
    ev = await make(
        "calendar/events", title="Exam", start_at=iso(MON), end_at=iso(MON + timedelta(hours=3))
    )
    assert ev["flexibility"] == "fixed"
    r = await client.patch(
        f"/calendar/events/{ev['id']}", json={"start_at": iso(MON + timedelta(days=1))}
    )
    assert r.status_code == 409
    assert r.json()["code"] == "fixed_event_requires_confirmation"
    # Non-time edits are fine.
    r = await client.patch(f"/calendar/events/{ev['id']}", json={"location": "Hall B"})
    assert r.status_code == 200
    r = await client.patch(
        f"/calendar/events/{ev['id']}",
        json={"start_at": iso(MON + timedelta(days=1)), "confirm_fixed": True},
    )
    assert r.status_code == 200


async def test_dst_zone_recurrence(client: AsyncClient, make: Make) -> None:
    start = datetime(2026, 3, 2, 9, 0, tzinfo=NY)
    await make(
        "calendar/events",
        title="Standup",
        start_at=iso(start),
        end_at=iso(start + timedelta(minutes=15)),
        timezone="America/New_York",
        recurrence_rule="FREQ=WEEKLY;COUNT=3",
    )
    items = await feed(client, start - timedelta(days=1), start + timedelta(days=20))
    assert [datetime.fromisoformat(i["start_at"]).astimezone(NY).hour for i in items] == [9] * 3


async def test_free_time(client: AsyncClient, make: Make) -> None:
    r = await client.put(
        "/me/availability",
        json={"windows": [{"weekday": 0, "start_time": "09:00", "end_time": "12:00"}]},
    )
    assert r.status_code == 200
    await make(
        "calendar/events",
        title="Call",
        start_at=iso(MON + timedelta(hours=1)),
        end_at=iso(MON + timedelta(hours=1, minutes=30)),
    )
    await make(
        "calendar/events",
        title="Not busy",
        busy=False,
        start_at=iso(MON),
        end_at=iso(MON + timedelta(hours=1)),
    )
    day = datetime.combine(date(2026, 1, 5), datetime.min.time(), tzinfo=IST)
    r = await client.get(
        "/calendar/free-time", params={"start": iso(day), "end": iso(day + timedelta(days=1))}
    )
    body = r.json()
    assert body["total_minutes"] == 150
    assert [s["minutes"] for s in body["slots"]] == [60, 90]
