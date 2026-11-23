"""P6.2: two-way Google Calendar against an in-memory fake. Connecting (OAuth state,
encrypted tokens), pulling singles, series, moved and cancelled occurrences, incremental and
full resyncs (410), pushing new and edited events and occurrence edits, work blocks one way,
conflicts both ways, revoked tokens, unlinking, disconnecting, and privacy."""

import json
import urllib.parse
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from cryptography.fernet import Fernet
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.modules.calendar.models import CalendarEvent
from app.modules.integrations.google import api as gapi
from app.modules.integrations.google import mapping
from app.modules.integrations.models import Integration
from tests.fake_google import FakeGoogle, FakeOAuth

Make = Callable[..., Any]
IST = ZoneInfo("Asia/Kolkata")
PRIMARY = "me@example.com"


def soon(days: int, hh: int, mm: int = 0) -> datetime:
    d = datetime.now(IST).date() + timedelta(days=days)
    return datetime.combine(d, time(hh, mm), IST)


def g_time(dt: datetime) -> dict[str, str]:
    return {"dateTime": dt.isoformat(), "timeZone": "Asia/Kolkata"}


# --- pure mapping ------------------------------------------------------------------------


def test_mapping_from_google() -> None:
    ext = mapping.to_external(
        {
            "id": "s1",
            "etag": '"7"',
            "updated": "2026-11-20T10:00:00.000Z",
            "summary": "Standup",
            "start": {"dateTime": "2026-11-23T09:30:00+05:30", "timeZone": "Asia/Kolkata"},
            "end": {"dateTime": "2026-11-23T09:45:00+05:30", "timeZone": "Asia/Kolkata"},
            "recurrence": [
                "RRULE:FREQ=WEEKLY;BYDAY=MO,WE",
                "EXDATE;TZID=Asia/Kolkata:20261125T093000,20261202T093000",
            ],
            "transparency": "transparent",
        },
        PRIMARY,
        "UTC",
    )
    assert (
        ext.recurrence_rule == "FREQ=WEEKLY;BYDAY=MO,WE"
        and not ext.busy
        and ext.timezone == "Asia/Kolkata"
    )
    assert ext.exdates == [
        datetime(2026, 11, 25, 4, 0, tzinfo=UTC),
        datetime(2026, 12, 2, 4, 0, tzinfo=UTC),
    ]
    assert ext.updated == datetime(2026, 11, 20, 10, 0, tzinfo=UTC)

    allday = mapping.to_external(
        {
            "id": "a",
            "start": {"date": "2026-11-24"},
            "end": {"date": "2026-11-25"},
            "recurrence": ["RRULE:FREQ=YEARLY", "EXDATE;VALUE=DATE:20271124"],
        },
        PRIMARY,
        "Asia/Kolkata",
    )
    assert (
        allday.all_day
        and allday.start_date == date(2026, 11, 24)
        and allday.end_date == date(2026, 11, 25)
    )
    assert allday.exdates == [datetime(2027, 11, 23, 18, 30, tzinfo=UTC)]

    stub = mapping.to_external(
        {
            "id": "s1_20261130T040000Z",
            "status": "cancelled",
            "recurringEventId": "s1",
            "originalStartTime": {"dateTime": "2026-11-30T09:30:00+05:30"},
        },
        PRIMARY,
        "Asia/Kolkata",
    )
    assert stub.cancelled and stub.series_external_id == "s1"
    assert stub.original_start == datetime(2026, 11, 30, 4, 0, tzinfo=UTC)

    assert (
        mapping.instance_id("s1", datetime(2026, 11, 30, 4, 0, tzinfo=UTC), False)
        == "s1_20261130T040000Z"
    )
    assert (
        mapping.instance_id("s1", datetime(2026, 11, 23, 18, 30, tzinfo=UTC), True) == "s1_20261123"
    )


# --- fixtures ----------------------------------------------------------------------------


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[FakeGoogle, FakeOAuth]]:
    monkeypatch.setenv("ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret")
    get_settings.cache_clear()
    fake, oauth = FakeGoogle(), FakeOAuth()
    gapi.set_fakes(fake.bind, oauth)
    yield fake, oauth
    gapi.set_fakes(None, None)


async def connect(client: AsyncClient) -> None:
    r = await client.post("/integrations/google/connect")
    assert r.status_code == 200, r.text
    url = urllib.parse.urlparse(r.json()["url"])
    q = urllib.parse.parse_qs(url.query)
    assert url.netloc == "accounts.google.com" and q["access_type"] == ["offline"]
    assert q["scope"] == [gapi.SCOPE] and q["client_id"] == ["cid.apps.googleusercontent.com"]
    r = await client.get(
        "/integrations/google/callback", params={"code": "abc", "state": q["state"][0]}
    )
    assert (
        r.status_code == 303
        and r.headers["location"] == "/settings?integration=google&status=connected#integrations"
    )


async def sync(client: AsyncClient) -> dict[str, Any]:
    r = await client.post("/integrations/google/sync")
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


async def feed(client: AsyncClient, days: int = 21) -> list[dict[str, Any]]:
    start = soon(-1, 0)
    r = await client.get(
        "/calendar/feed",
        params={"start": start.isoformat(), "end": (start + timedelta(days=days)).isoformat()},
    )
    assert r.status_code == 200, r.text
    return [i for i in r.json() if i["type"] != "due"]


def titles(items: list[dict[str, Any]]) -> list[str]:
    return sorted(i["title"] for i in items)


# --- connecting --------------------------------------------------------------------------


async def test_connect_stores_encrypted_tokens(
    client: AsyncClient, other: AsyncClient, db: AsyncSession, google: tuple[FakeGoogle, FakeOAuth]
) -> None:
    listed = {i["provider"]: i for i in (await client.get("/integrations")).json()}
    assert listed["google"]["available"] and not listed["google"]["connected"]

    # Someone else's state can't finish your connection.
    r = await other.post("/integrations/google/connect")
    state = urllib.parse.parse_qs(urllib.parse.urlparse(r.json()["url"]).query)["state"][0]
    r = await client.get("/integrations/google/callback", params={"code": "x", "state": state})
    assert "error=invalid_state" in r.headers["location"]
    r = await client.get("/integrations/google/callback", params={"error": "access_denied"})
    assert "error=access_denied" in r.headers["location"]

    await connect(client)
    listed = {i["provider"]: i for i in (await client.get("/integrations")).json()}
    assert listed["google"]["connected"] and listed["google"]["account"] == PRIMARY
    row = await db.scalar(sa.select(Integration))
    assert (
        row is not None
        and "refresh-1" not in row.credentials
        and "access-abc" not in row.credentials
    )

    s = (await client.get("/integrations/google/settings")).json()
    assert [c["id"] for c in s["calendars"] if c["synced"]] == [PRIMARY]
    assert s["default_calendar"] == PRIMARY and s["push_new"] and s["work_blocks"]
    assert (await other.get("/integrations/google/settings")).status_code == 404
    assert (await other.post("/integrations/google/sync")).status_code == 404


# --- pulling -----------------------------------------------------------------------------


async def test_pull_singles_series_and_occurrence_changes(
    client: AsyncClient, google: tuple[FakeGoogle, FakeOAuth]
) -> None:
    fake, _ = google
    await connect(client)
    fake.put(
        PRIMARY,
        {
            "id": "dentist",
            "summary": "Dentist",
            "start": g_time(soon(2, 10)),
            "end": g_time(soon(2, 11)),
        },
    )
    s = soon(1, 9)
    fake.put(
        PRIMARY,
        {
            "id": "standup",
            "summary": "Standup",
            "start": g_time(s),
            "end": g_time(s + timedelta(minutes=15)),
            "recurrence": ["RRULE:FREQ=DAILY;COUNT=5"],
        },
    )
    # Day 3 moved to 11:00, day 4 cancelled.
    moved_from = s + timedelta(days=2)
    fake.put(
        PRIMARY,
        {
            "id": f"standup_{moved_from.astimezone(UTC):%Y%m%dT%H%M%SZ}",
            "recurringEventId": "standup",
            "originalStartTime": g_time(moved_from),
            "summary": "Standup (late)",
            "start": g_time(moved_from + timedelta(hours=2)),
            "end": g_time(moved_from + timedelta(hours=2, minutes=15)),
        },
    )
    gone = s + timedelta(days=3)
    fake.put(
        PRIMARY,
        {
            "id": f"standup_{gone.astimezone(UTC):%Y%m%dT%H%M%SZ}",
            "recurringEventId": "standup",
            "originalStartTime": g_time(gone),
            "status": "cancelled",
        },
    )

    out = await sync(client)
    assert out["pulled"] >= 3 and out["errors"] == [] and out["status"] == "ok"
    items = await feed(client)
    assert titles(items).count("Standup") == 3  # 5 days, one moved, one cancelled
    late = next(i for i in items if i["title"] == "Standup (late)")
    assert datetime.fromisoformat(late["start_at"]).astimezone(IST).hour == 11
    assert "Dentist" in titles(items)

    # Incremental: nothing new, nothing pulled.
    assert (await sync(client))["pulled"] == 0

    # Edits and deletions in Google arrive.
    fake.edit(
        PRIMARY,
        "dentist",
        summary="Dentist (moved)",
        start=g_time(soon(3, 10)),
        end=g_time(soon(3, 11)),
    )
    out = await sync(client)
    assert out["pulled"] == 1 and "Dentist (moved)" in titles(await feed(client))
    fake.edit(PRIMARY, "dentist", status="cancelled")
    assert (await sync(client))["deleted"] == 1
    assert "Dentist (moved)" not in titles(await feed(client))


async def test_full_resync_after_410_drops_vanished_events(
    client: AsyncClient, google: tuple[FakeGoogle, FakeOAuth]
) -> None:
    fake, _ = google
    await connect(client)
    for n in range(5):  # more than a page
        fake.put(
            PRIMARY,
            {
                "id": f"e{n}",
                "summary": f"E{n}",
                "start": g_time(soon(1, 8 + n)),
                "end": g_time(soon(1, 9 + n)),
            },
        )
    await sync(client)
    assert len(await feed(client)) == 5
    fake.purge(PRIMARY, "e0")
    fake.expire_tokens = True
    out = await sync(client)
    assert out["deleted"] == 1 and "E0" not in titles(await feed(client))


# --- pushing -----------------------------------------------------------------------------


async def test_push_new_edited_and_deleted_events(
    client: AsyncClient, make: Make, google: tuple[FakeGoogle, FakeOAuth]
) -> None:
    fake, _ = google
    await connect(client)
    await sync(client)
    ev = await make(
        "calendar/events",
        title="Gym",
        start_at=soon(1, 7).isoformat(),
        end_at=soon(1, 8).isoformat(),
    )
    out = await sync(client)
    assert out["pushed"] == 1
    remote = fake.by_summary(PRIMARY, "Gym")
    assert remote["extendedProperties"]["private"]["command_center_id"] == ev["id"]
    assert remote["start"]["timeZone"] == "Asia/Kolkata"
    # Our own push comes back in the next pull as "unchanged" (no echo).
    assert (await sync(client))["pulled"] == 0

    r = await client.patch(f"/calendar/events/{ev['id']}", json={"title": "Gym (legs)"})
    assert r.status_code == 200, r.text
    assert (await sync(client))["pushed"] == 1
    assert fake.events(PRIMARY)[remote["id"]]["summary"] == "Gym (legs)"

    assert (await client.delete(f"/calendar/events/{ev['id']}")).status_code == 204
    out = await sync(client)
    assert out["deleted"] == 1 and fake.events(PRIMARY)[remote["id"]]["status"] == "cancelled"

    # Events from before connecting stay local unless edited in a synced calendar.
    await client.patch("/integrations/google/settings", json={"push_new": False})
    await make(
        "calendar/events",
        title="Private",
        start_at=soon(2, 7).isoformat(),
        end_at=soon(2, 8).isoformat(),
    )
    await sync(client)
    assert not any(e.get("summary") == "Private" for e in fake.events(PRIMARY).values())


async def test_push_series_and_occurrence_edits(
    client: AsyncClient, make: Make, google: tuple[FakeGoogle, FakeOAuth]
) -> None:
    fake, _ = google
    await connect(client)
    start = soon(1, 18)
    ev = await make(
        "calendar/events",
        title="Swim",
        start_at=start.isoformat(),
        end_at=(start + timedelta(hours=1)).isoformat(),
        recurrence_rule="FREQ=DAILY;COUNT=4",
    )
    await sync(client)
    series = fake.by_summary(PRIMARY, "Swim")
    assert series["recurrence"] == ["RRULE:FREQ=DAILY;COUNT=4"]

    second = start + timedelta(days=1)
    r = await client.patch(
        f"/calendar/events/{ev['id']}",
        params={"scope": "this", "occurrence_start": second.isoformat()},
        json={"title": "Swim (pool closed early)"},
    )
    assert r.status_code == 200, r.text
    third = start + timedelta(days=2)
    r = await client.delete(
        f"/calendar/events/{ev['id']}",
        params={"scope": "this", "occurrence_start": third.isoformat()},
    )
    assert r.status_code == 204
    out = await sync(client)
    assert out["pushed"] == 2 and out["errors"] == []
    inst = fake.events(PRIMARY)[f"{series['id']}_{second.astimezone(UTC):%Y%m%dT%H%M%SZ}"]
    assert (
        inst["summary"] == "Swim (pool closed early)" and inst["recurringEventId"] == series["id"]
    )
    assert (
        fake.events(PRIMARY)[f"{series['id']}_{third.astimezone(UTC):%Y%m%dT%H%M%SZ}"]["status"]
        == "cancelled"
    )
    # Pulling those instances back changes nothing locally.
    await sync(client)
    names = titles(await feed(client))
    assert names.count("Swim") == 2 and names.count("Swim (pool closed early)") == 1


async def test_work_blocks_go_one_way(
    client: AsyncClient, make: Make, db: AsyncSession, google: tuple[FakeGoogle, FakeOAuth]
) -> None:
    fake, _ = google
    await connect(client)
    task = await make("tasks", title="Write chapter 2", estimated_minutes=90)
    start = soon(1, 14)
    r = await client.post(
        f"/tasks/{task['id']}/sessions",
        json={"start_at": start.isoformat(), "end_at": (start + timedelta(hours=1)).isoformat()},
    )
    assert r.status_code == 201, r.text
    await sync(client)
    work = next(c for c in fake.calendars.values() if c["summary"] == "Command Center")
    [block] = list(work["events"].values())
    assert block["summary"] == "Write chapter 2"
    # The work calendar isn't offered for two-way sync and isn't pulled.
    cals = (await client.get("/integrations/google/settings")).json()["calendars"]
    assert "Command Center" not in [c["summary"] for c in cals]
    fake.edit(work["id"], block["id"], summary="Edited on phone")
    await sync(client)
    assert "Edited on phone" not in [i["title"] for i in await feed(client)]


async def test_conflicts_keep_the_newer_edit(
    client: AsyncClient, make: Make, db: AsyncSession, google: tuple[FakeGoogle, FakeOAuth]
) -> None:
    fake, _ = google
    await connect(client)
    ev = await make(
        "calendar/events",
        title="Review",
        start_at=soon(1, 16).isoformat(),
        end_at=soon(1, 17).isoformat(),
    )
    await sync(client)
    gid = fake.by_summary(PRIMARY, "Review")["id"]

    # Both sides change; Google's edit is older: ours wins and overwrites it.
    fake.edit(
        PRIMARY, gid, updated=datetime.now(UTC) - timedelta(hours=1), summary="Review (google)"
    )
    await client.patch(f"/calendar/events/{ev['id']}", json={"title": "Review (here)"})
    out = await sync(client)
    assert out["conflicts"] >= 1 and fake.events(PRIMARY)[gid]["summary"] == "Review (here)"
    assert "Review (here)" in titles(await feed(client))

    # Both change again; now Google's edit is newer: it wins here.
    fake.edit(
        PRIMARY,
        gid,
        updated=datetime.now(UTC) + timedelta(hours=1),
        summary="Review (google, later)",
    )
    await client.patch(f"/calendar/events/{ev['id']}", json={"title": "Review (here, earlier)"})
    out = await sync(client)
    assert out["conflicts"] >= 1
    assert "Review (google, later)" in titles(await feed(client))
    assert fake.events(PRIMARY)[gid]["summary"] == "Review (google, later)"


async def test_token_refresh_and_revocation(
    client: AsyncClient, db: AsyncSession, google: tuple[FakeGoogle, FakeOAuth]
) -> None:
    fake, oauth = google
    await connect(client)
    fake.force_401 = True
    await sync(client)
    assert oauth.refreshes >= 1
    oauth.refuse = True
    r = await client.post("/integrations/google/sync")
    assert r.status_code == 200 and r.json()["status"] == "revoked"
    # Recorded, so the next attempt (and the background job) stops until you reconnect.
    r = await client.post("/integrations/google/sync")
    assert r.status_code == 409 and r.json()["code"] == "integration_revoked"
    listed = {i["provider"]: i for i in (await client.get("/integrations")).json()}
    assert listed["google"]["status"] == "revoked"


async def test_unlink_and_disconnect(
    client: AsyncClient, make: Make, db: AsyncSession, google: tuple[FakeGoogle, FakeOAuth]
) -> None:
    fake, oauth = google
    await connect(client)
    fake.put(
        "team@example.com",
        {
            "id": "t1",
            "summary": "Team sync",
            "start": g_time(soon(1, 12)),
            "end": g_time(soon(1, 13)),
        },
    )
    fake.put(
        PRIMARY,
        {"id": "p1", "summary": "Lunch", "start": g_time(soon(1, 13)), "end": g_time(soon(1, 14))},
    )
    r = await client.patch(
        "/integrations/google/settings", json={"synced": [PRIMARY, "team@example.com"]}
    )
    assert r.status_code == 200 and sum(c["synced"] for c in r.json()["calendars"]) == 2
    mine = await make(
        "calendar/events",
        title="Mine",
        start_at=soon(2, 9).isoformat(),
        end_at=soon(2, 10).isoformat(),
    )
    await sync(client)
    assert {"Team sync", "Lunch", "Mine"} <= set(titles(await feed(client)))

    await client.patch("/integrations/google/settings", json={"synced": [PRIMARY]})
    assert "Team sync" not in titles(await feed(client))
    r = await client.patch("/integrations/google/settings", json={"synced": ["nope@example.com"]})
    assert r.status_code == 422 and r.json()["code"] == "unknown_calendar"

    assert (await client.delete("/integrations/google")).status_code == 204
    assert oauth.revoked == ["refresh-1"]
    names = titles(await feed(client))
    assert "Lunch" not in names and "Mine" in names
    row = await db.get(CalendarEvent, uuid.UUID(mine["id"]))
    assert row is not None and row.external_id is None and row.sync_state is None
    assert (await client.post("/integrations/google/sync")).status_code == 404
    assert (
        json.loads(json.dumps((await client.get("/integrations")).json()))[0]["connected"] is False
    )


async def test_not_configured(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.setenv("ENCRYPTION_KEY", Fernet.generate_key().decode())
    get_settings.cache_clear()
    assert not (await client.get("/integrations")).json()[0]["available"]
    r = await client.post("/integrations/google/connect")
    assert r.status_code == 503 and r.json()["code"] == "google_not_configured"
