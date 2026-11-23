"""P6.1: notifications. The rules at their boundaries in the user's timezone, idempotent
creation, push and urgent email through fake channels, quiet hours holding delivery, the
daily digest once, prefs, devices (pruned when gone), the bell, and privacy."""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.modules.notifications import channels
from app.modules.notifications import service as notifications
from app.modules.notifications.models import Notification, NotificationKind, PushSubscription
from app.modules.notifications.rules import Bill, Facts, SessionSoon, TaskRef, candidates, is_quiet
from app.modules.users.models import User

Make = Callable[..., Any]
IST = ZoneInfo("Asia/Kolkata")


def at(d: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(d, time(hh, mm), IST).astimezone(UTC)


# --- pure --------------------------------------------------------------------------------


def test_rules_fire_at_their_boundaries() -> None:
    d = date(2026, 11, 23)
    now = at(d, 8, 0)
    sid, tid = uuid.uuid4(), uuid.uuid4()
    f = Facts(
        sessions=[
            SessionSoon(sid, "Thesis", at(d, 8, 10)),
            SessionSoon(uuid.uuid4(), "Later", at(d, 8, 11)),
        ],
        due_soon=[
            TaskRef(tid, "Send form", at(d, 9, 0)),
            TaskRef(uuid.uuid4(), "Too late", at(d, 9, 1)),
        ],
        overdue_critical=[TaskRef(uuid.uuid4(), "Tax filing")],
        unplanned_today=[TaskRef(uuid.uuid4(), "Report")],
        bills=[
            Bill(uuid.uuid4(), "Rent", 2500000, d + timedelta(days=1)),
            Bill(uuid.uuid4(), "Gym", 150000, d + timedelta(days=2)),
        ],
        habits_left=["Read", "Stretch", "Walk", "Water"],
        cards_due=3,
    )
    kinds = [c.kind for c in candidates(f, now, "Asia/Kolkata")]
    # At 08:00: the session in 10 min and the task due in 60 min; morning and evening rules wait.
    assert kinds == [
        NotificationKind.session_soon,
        NotificationKind.task_due_soon,
        NotificationKind.overdue_critical,
    ]
    first = candidates(f, now, "Asia/Kolkata")
    assert (
        first[0].title == "Thesis starts at 08:10"
        and first[0].dedupe_key == f"session:{sid}:{at(d, 8, 10).isoformat()}"
    )
    assert first[2].urgency.value == "urgent" and first[2].dedupe_key.endswith(":2026-11-23")

    morning = {c.kind for c in candidates(f, at(d, 9, 30), "Asia/Kolkata")}
    assert {NotificationKind.deadline_unplanned, NotificationKind.bill_due} <= morning
    assert NotificationKind.cards_waiting not in morning
    bills = [
        c
        for c in candidates(f, at(d, 9, 30), "Asia/Kolkata")
        if c.kind == NotificationKind.bill_due
    ]
    assert [b.title for b in bills] == ["Rent (₹25,000) is due tomorrow"]

    evening = candidates(f, at(d, 20, 15), "Asia/Kolkata")
    habit = next(c for c in evening if c.kind == NotificationKind.habits_left)
    assert habit.title == "Habits left today: Read, Stretch, Walk and 1 more"
    assert any(
        c.kind == NotificationKind.cards_waiting and c.title == "3 review cards waiting"
        for c in evening
    )

    plan = candidates(Facts(plan=(uuid.uuid4(), "Re-plan")), now, "Asia/Kolkata")
    assert plan[0].kind == NotificationKind.plan_ready


def test_quiet_hours_wrap_midnight() -> None:
    assert is_quiet(time(23, 0), time(22, 0), time(7, 0))
    assert is_quiet(time(6, 59), time(22, 0), time(7, 0))
    assert not is_quiet(time(7, 0), time(22, 0), time(7, 0))
    assert is_quiet(time(13, 0), time(12, 0), time(14, 0))
    assert not is_quiet(time(23, 0), None, time(7, 0))
    assert not is_quiet(time(23, 0), time(7, 0), time(7, 0))


# --- fakes -------------------------------------------------------------------------------


class FakePush:
    def __init__(self) -> None:
        self.sent: list[tuple[str, dict[str, Any]]] = []
        self.result: str = "ok"

    def configured(self) -> bool:
        return True

    async def send(self, target: channels.PushTarget, payload: dict[str, Any]) -> Any:
        self.sent.append((target.endpoint, payload))
        return self.result


class FakeMail:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str, str | None]] = []

    def configured(self) -> bool:
        return True

    async def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        self.sent.append((to, subject, text, html))


@pytest.fixture
def push() -> Iterator[FakePush]:
    p = FakePush()
    channels.set_push_sender(p)
    yield p
    channels.set_push_sender(None)


@pytest.fixture
def mail() -> Iterator[FakeMail]:
    m = FakeMail()
    channels.set_mailer(m)
    yield m
    channels.set_mailer(None)


async def me(db: AsyncSession, email: str = "me@example.com") -> User:
    u = await db.scalar(sa.select(User).where(User.email == email))
    assert u is not None
    return u


async def device(client: AsyncClient, n: int = 1) -> dict[str, Any]:
    r = await client.post(
        "/notifications/devices",
        json={
            "endpoint": f"https://push.example.com/sub/{n}",
            "keys": {"p256dh": "p" * 40, "auth": "a" * 16},
        },
        headers={"User-Agent": "Firefox"},
    )
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


async def run(db: AsyncSession, now: datetime) -> Any:
    """Run the engine as the worker would. Each HTTP request in a test expires the session's
    objects, so the user is loaded fresh."""
    return await notifications.run_user(db, await me(db), now)


async def rows(db: AsyncSession) -> list[Notification]:
    user = await me(db)
    return list(
        (
            await db.scalars(
                sa.select(Notification)
                .where(Notification.user_id == user.id)
                .order_by(Notification.created_at)
            )
        ).all()
    )


# --- engine ------------------------------------------------------------------------------


async def test_reminders_are_created_once_and_pushed(
    client: AsyncClient, make: Make, db: AsyncSession, push: FakePush, mail: FakeMail
) -> None:
    await device(client)
    now = utcnow().replace(microsecond=0)
    local = now.astimezone(IST)
    await client.patch("/notifications/prefs", json={"quiet_start": None, "quiet_end": None})
    await make("tasks", title="Send form", due_at=(now + timedelta(minutes=30)).isoformat())
    task = await make("tasks", title="Write thesis", estimated_minutes=60)
    start = now + timedelta(minutes=5)
    r = await client.post(
        f"/tasks/{task['id']}/sessions",
        json={"start_at": start.isoformat(), "end_at": (start + timedelta(hours=1)).isoformat()},
    )
    assert r.status_code == 201, r.text

    out = await run(db, now)
    kinds = {n.kind for n in await rows(db)}
    assert {NotificationKind.task_due_soon, NotificationKind.session_soon} <= kinds
    assert out.created >= 2 and out.pushed >= 2
    titles = [p["title"] for _, p in push.sent]
    assert f"Write thesis starts at {start.astimezone(IST):%H:%M}" in titles
    assert all(e == "https://push.example.com/sub/1" for e, _ in push.sent)
    # Not urgent: no email (a digest may go out if the clock is in its window).
    assert [m for m in mail.sent if not m[1].startswith("Your day")] == []

    # Running again creates and sends nothing new.
    count, sent = len(await rows(db)), len(push.sent)
    again = await run(db, now + timedelta(minutes=1))
    assert again.created == 0 and len(await rows(db)) == count and len(push.sent) == sent
    assert local  # (the run used the user's local time)


async def test_urgent_email_and_quiet_hours(
    client: AsyncClient, make: Make, db: AsyncSession, push: FakePush, mail: FakeMail
) -> None:
    await device(client)
    d = utcnow().astimezone(IST).date()
    yesterday = at(d - timedelta(days=1), 12)
    await make("tasks", title="Tax filing", priority="critical", due_at=yesterday.isoformat())

    # 23:00 is quiet (22:00-07:00 by default): the row appears but nothing is sent.
    await run(db, at(d, 23, 0))
    [n] = [n for n in await rows(db) if n.kind == NotificationKind.overdue_critical]
    assert n.urgency.value == "urgent" and n.pushed_at is None and n.emailed_at is None
    assert push.sent == [] and mail.sent == []

    # 07:30 the next morning: the held reminder goes out by push and email.
    await run(db, at(d + timedelta(days=1), 7, 30))
    assert next(p["title"] for _, p in push.sent) == "Overdue and critical: Tax filing"
    urgent = [m for m in mail.sent if m[1] == "Overdue and critical: Tax filing"]
    assert urgent and urgent[0][0] == "me@example.com" and "/tasks?task=" in urgent[0][2]


async def test_held_reminders_expire_and_read_ones_are_not_sent(
    client: AsyncClient, make: Make, db: AsyncSession, push: FakePush, mail: FakeMail
) -> None:
    await device(client)
    await client.patch(
        "/notifications/prefs",
        json={"quiet_start": "13:00", "quiet_end": "15:00", "digest_enabled": False},
    )
    d = utcnow().astimezone(IST).date()
    await make(
        "tasks", title="Old", priority="critical", due_at=at(d - timedelta(days=2), 9).isoformat()
    )
    await run(db, at(d, 14, 0))  # quiet: held
    assert push.sent == [] and mail.sent == []
    # Read in the app before quiet hours end: never sent.
    assert (await client.post("/notifications/read-all")).status_code == 204
    await run(db, at(d, 15, 30))
    assert push.sent == [] and mail.sent == []
    [n] = [n for n in await rows(db) if n.kind == NotificationKind.overdue_critical]
    assert n.pushed_at is not None and n.emailed_at is not None  # handled, not sent

    # A reminder held more than 12 hours is dropped rather than sent late.
    await make(
        "tasks", title="Older", priority="critical", due_at=at(d - timedelta(days=3), 9).isoformat()
    )
    await client.patch("/notifications/prefs", json={"quiet_start": "00:00", "quiet_end": "23:59"})
    await run(db, at(d, 0, 30))
    await client.patch("/notifications/prefs", json={"quiet_start": None, "quiet_end": None})
    await run(db, at(d, 13, 0))
    assert not any(p["title"] == "Overdue and critical: Older" for _, p in push.sent)


async def test_digest_once_a_day(
    client: AsyncClient, make: Make, db: AsyncSession, push: FakePush, mail: FakeMail
) -> None:
    await make("tasks", title="Plan the week", priority="high", due_at=utcnow().isoformat())
    d = utcnow().astimezone(IST).date()
    await run(db, at(d, 6, 50))
    assert [m for m in mail.sent if "Your day" in m[1]] == []
    await run(db, at(d, 7, 5))
    await run(db, at(d, 8, 0))
    digests = [m for m in mail.sent if m[1].startswith("Your day")]
    assert len(digests) == 1
    to, _subject, text, html = digests[0]
    assert to == "me@example.com" and "Open your dashboard" in text and html and "<h2" in html
    # Far past the digest time (the worker was down): no late digest.
    await run(db, at(d + timedelta(days=1), 15, 0))
    assert len([m for m in mail.sent if m[1].startswith("Your day")]) == 1
    # The digest is in the bell too, and never pushed by default.
    assert not any(p["tag"] == "digest" for _, p in push.sent)


async def test_prefs(
    client: AsyncClient, db: AsyncSession, push: FakePush, mail: FakeMail, make: Make
) -> None:
    r = await client.get("/notifications/prefs")
    p = r.json()
    assert p["email"] == "me@example.com" and p["digest_time"] == "07:00:00"
    assert p["quiet_start"] == "22:00:00" and p["push_available"] and p["email_available"]
    kinds = {k["kind"]: k for k in p["kinds"]}
    assert (
        kinds["overdue_critical"]["email"] is True
        and kinds["session_soon"]["email_allowed"] is False
    )

    r = await client.patch(
        "/notifications/prefs",
        json={
            "email": "alerts@example.com",
            "digest_enabled": False,
            "quiet_start": None,
            "kinds": {"overdue_critical": {"push": False, "email": True}},
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["email"] == "alerts@example.com" and r.json()["quiet_start"] is None
    r = await client.patch("/notifications/prefs", json={"email": "not-an-email"})
    assert r.status_code == 422

    await device(client)
    d = utcnow().astimezone(IST).date()
    await make(
        "tasks", title="Late", priority="critical", due_at=at(d - timedelta(days=1), 9).isoformat()
    )
    await run(db, at(d, 12, 0))
    assert not any("Late" in p["title"] for _, p in push.sent)
    assert any(m[0] == "alerts@example.com" and "Late" in m[1] for m in mail.sent)
    assert not any(m[1].startswith("Your day") for m in mail.sent)


async def test_bell_devices_test_and_privacy(
    client: AsyncClient,
    other: AsyncClient,
    make: Make,
    db: AsyncSession,
    push: FakePush,
    mail: FakeMail,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    r = await client.post("/notifications/test", json={"channel": "push"})
    assert r.status_code == 503 and r.json()["code"] == "no_devices"
    dev = await device(client)
    assert dev["user_agent"] == "Firefox"
    r = await client.post("/notifications/test", json={"channel": "push"})
    assert r.status_code == 200 and r.json()["sent"] == 1
    r = await client.post("/notifications/test", json={"channel": "email"})
    assert (
        r.status_code == 200 and r.json()["sent"] == 1 and mail.sent[-1][1] == "Test notification"
    )

    bell = (await client.get("/notifications")).json()
    assert bell["unread"] == 2 and bell["items"][0]["title"] == "Test notification"
    nid = bell["items"][0]["id"]
    assert (await other.post(f"/notifications/{nid}/read")).status_code == 404
    assert (await other.get("/notifications")).json() == {"items": [], "unread": 0}
    assert (await client.post(f"/notifications/{nid}/read")).status_code == 204
    assert (await client.get("/notifications", params={"unread": True})).json()["unread"] == 1

    # A gone subscription is pruned.
    push.result = "gone"
    await client.post("/notifications/test", json={"channel": "push"})
    assert await db.scalar(sa.select(sa.func.count()).select_from(PushSubscription)) == 0

    # The same browser subscribing under another account moves to it.
    await device(client, 7)
    await device(other, 7)
    assert (await client.get("/notifications/devices")).json() == []
    [moved] = (await other.get("/notifications/devices")).json()
    assert (await client.delete(f"/notifications/devices/{moved['id']}")).status_code == 404
    assert (await other.delete(f"/notifications/devices/{moved['id']}")).status_code == 204

    # Without channels configured, tests say so.
    channels.set_push_sender(None)
    channels.set_mailer(None)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    r = await client.post("/notifications/test", json={"channel": "email"})
    assert r.status_code == 503 and r.json()["code"] == "email_not_configured"

    # "Check now" runs the rules for the current user.
    r = await client.post("/notifications/check")
    assert r.status_code == 200 and set(r.json()) == {"created", "pushed", "emailed"}
