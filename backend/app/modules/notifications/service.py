"""Notifications (P6.1): the reminder engine, the bell, and delivery by push and email.

Every 5 minutes (Celery beat) each user's facts are gathered from the owning modules, the
pure rules (rules.py) name the reminders that exist now, and new ones are inserted once
(`ON CONFLICT DO NOTHING` on the dedupe key). Then delivery runs over rows not yet handled:
- push when the kind wants it and you're outside quiet hours;
- email only for urgent kinds;
- the morning digest at your digest time.
A row created in quiet hours waits and goes out when they end, unless you've read it or 12
hours have passed (ADR 0024)."""

import uuid
from datetime import datetime, time, timedelta
from html import escape
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa
import structlog
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.errors import NotFound, ServiceUnavailable
from app.core.time import day_bounds, local_today, to_local_naive, utcnow
from app.modules.activity import service as activity
from app.modules.finance import service as finance
from app.modules.habits import service as habits
from app.modules.insights import service as insights
from app.modules.notifications import channels
from app.modules.notifications.models import (
    Notification,
    NotificationKind,
    NotificationPrefs,
    PushSubscription,
    Urgency,
)
from app.modules.notifications.rules import (
    Bill,
    Candidate,
    Facts,
    SessionSoon,
    TaskRef,
    candidates,
    is_quiet,
)
from app.modules.notifications.schemas import (
    CheckOut,
    DeviceOut,
    KindInfo,
    NotificationList,
    NotificationOut,
    PrefsIn,
    PrefsOut,
    SubscriptionIn,
    TestOut,
)
from app.modules.planner import service as planner
from app.modules.sessions import service as sessions
from app.modules.tasks import service as tasks
from app.modules.users import service as users
from app.shared.enums import ActivityAction, Actor, Priority, SessionStatus, TaskStatus

log = structlog.get_logger()

HOLD_FOR = timedelta(hours=12)
DIGEST_WINDOW = timedelta(hours=3)
MAX_FAILURES = 5

LABELS = {
    NotificationKind.session_soon: "A work session is about to start",
    NotificationKind.task_due_soon: "A task is due within the hour",
    NotificationKind.overdue_critical: "A critical task is overdue",
    NotificationKind.deadline_unplanned: "Due today with no time planned",
    NotificationKind.bill_due: "A bill is due tomorrow",
    NotificationKind.habits_left: "Habits left in the evening",
    NotificationKind.cards_waiting: "Review cards waiting",
    NotificationKind.plan_ready: "A new plan is ready",
    NotificationKind.digest: "Morning digest",
}
# Push for everything due now; email only for urgent kinds and the digest.
DEFAULTS: dict[NotificationKind, dict[str, bool]] = {
    NotificationKind.session_soon: {"push": True, "email": False},
    NotificationKind.task_due_soon: {"push": True, "email": False},
    NotificationKind.overdue_critical: {"push": True, "email": True},
    NotificationKind.deadline_unplanned: {"push": True, "email": True},
    NotificationKind.bill_due: {"push": True, "email": False},
    NotificationKind.habits_left: {"push": True, "email": False},
    NotificationKind.cards_waiting: {"push": True, "email": False},
    NotificationKind.plan_ready: {"push": True, "email": False},
    NotificationKind.digest: {"push": False, "email": True},
    NotificationKind.test: {"push": True, "email": True},
}
EMAIL_KINDS = {
    NotificationKind.overdue_critical,
    NotificationKind.deadline_unplanned,
    NotificationKind.digest,
    NotificationKind.test,
}


# --- prefs -------------------------------------------------------------------------------


async def get_prefs(db: AsyncSession, user_id: uuid.UUID) -> NotificationPrefs:
    """The user's prefs; a transient row with the defaults when none is saved."""
    row = await db.scalar(sa.select(NotificationPrefs).where(NotificationPrefs.user_id == user_id))
    if row is not None:
        return row
    return NotificationPrefs(
        user_id=user_id,
        push_enabled=True,
        email_enabled=True,
        email=None,
        digest_enabled=True,
        digest_time=time(7, 0),
        quiet_start=time(22, 0),
        quiet_end=time(7, 0),
        kinds={},
    )


def wants(prefs: NotificationPrefs, kind: NotificationKind, channel: str) -> bool:
    if channel == "email" and kind not in EMAIL_KINDS:
        return False
    master = prefs.push_enabled if channel == "push" else prefs.email_enabled
    if not master:
        return False
    if kind == NotificationKind.digest and channel == "email":
        return prefs.digest_enabled
    chosen = (prefs.kinds or {}).get(kind.value, {})
    return bool(chosen.get(channel, DEFAULTS[kind][channel]))


async def _devices(db: AsyncSession, user_id: uuid.UUID) -> list[PushSubscription]:
    rows = await db.scalars(
        sa.select(PushSubscription)
        .where(PushSubscription.user_id == user_id)
        .order_by(PushSubscription.created_at)
    )
    return list(rows.all())


async def prefs_out(db: AsyncSession, user: users.User) -> PrefsOut:
    p = await get_prefs(db, user.id)
    s = get_settings()
    return PrefsOut(
        push_enabled=p.push_enabled,
        email_enabled=p.email_enabled,
        email=p.email or user.email,
        digest_enabled=p.digest_enabled,
        digest_time=p.digest_time,
        quiet_start=p.quiet_start,
        quiet_end=p.quiet_end,
        kinds=[
            KindInfo(
                kind=k,
                label=label,
                email_allowed=k in EMAIL_KINDS,
                push=bool((p.kinds or {}).get(k.value, {}).get("push", DEFAULTS[k]["push"])),
                email=bool((p.kinds or {}).get(k.value, {}).get("email", DEFAULTS[k]["email"]))
                and k in EMAIL_KINDS,
            )
            for k, label in LABELS.items()
        ],
        push_available=channels.push_sender().configured(),
        email_available=channels.mailer().configured(),
        vapid_public_key=s.vapid_public_key,
        devices=len(await _devices(db, user.id)),
    )


async def update_prefs(db: AsyncSession, user: users.User, data: PrefsIn) -> PrefsOut:
    p = await get_prefs(db, user.id)
    if p.id is None or p not in db:
        db.add(p)
    changes = data.model_dump(exclude_unset=True)
    kinds = changes.pop("kinds", None)
    before = {k: getattr(p, k) for k in changes}
    for k, v in changes.items():
        if k in ("push_enabled", "email_enabled", "digest_enabled", "digest_time") and v is None:
            continue
        setattr(p, k, v)
    if kinds is not None:
        merged = dict(p.kinds or {})
        for k, v in kinds.items():
            merged[NotificationKind(k).value] = {"push": v["push"], "email": v["email"]}
        p.kinds = merged
    await db.flush()
    await activity.record(
        db,
        user_id=user.id,
        entity_type="notification_prefs",
        entity_id=p.id,
        action=ActivityAction.updated,
        actor=Actor.user,
        changes={k: [str(before[k]), str(getattr(p, k))] for k in before}
        | ({"kinds": [None, list(kinds)]} if kinds else {}),
    )
    return await prefs_out(db, user)


# --- facts -------------------------------------------------------------------------------


async def gather(db: AsyncSession, user: users.User, now: datetime) -> Facts:
    tz = user.timezone
    today = local_today(tz, now)
    soon = await sessions.list_sessions(
        db, user, start=now, end=now + timedelta(minutes=15), status=[SessionStatus.planned]
    )
    due = await tasks.due_between(db, user.id, now, now + timedelta(minutes=65))
    overdue = await tasks.overdue_tasks(db, user, limit=20)
    start, end = day_bounds(today, tz)
    due_today = [
        t
        for t in await tasks.decorate(db, user, await tasks.due_between(db, user.id, start, end))
        if t.status not in (TaskStatus.completed, TaskStatus.archived)
    ]
    fin = await finance.today(db, user)
    hab = await habits.today(db, user)
    daily = await insights.daily_facts(db, user)
    plan = await planner.pending_plan(db, user.id)
    return Facts(
        sessions=[
            SessionSoon(s.id, s.task.title if s.task else "Focus session", s.planned_start_at)
            for s in soon
            if s.planned_start_at
        ],
        due_soon=[
            TaskRef(t.id, t.title, t.due_at)
            for t in due
            if t.due_at
            and not t.due_all_day
            and t.status not in (TaskStatus.completed, TaskStatus.archived)
        ],
        overdue_critical=[
            TaskRef(t.id, t.title) for t in overdue if t.priority == Priority.critical
        ],
        # Work that needs time (has an estimate), is still ahead, and has none planned.
        unplanned_today=[
            TaskRef(t.id, t.title)
            for t in due_today
            if t.estimated_minutes
            and t.due_at is not None
            and t.due_at > now
            and t.planned_minutes == 0
            and t.actual_minutes == 0
        ],
        bills=[Bill(r.id, r.name, r.amount_paise, r.next_due) for r in fin.due],
        habits_left=[h.name for h in hab.habits if h.on_today_list and not h.done_today],
        cards_due=daily.cards_due,
        plan=(plan.id, plan.title) if plan else None,
    )


# --- engine ------------------------------------------------------------------------------


async def _insert(
    db: AsyncSession, user_id: uuid.UUID, cands: list[Candidate], now: datetime
) -> int:
    if not cands:
        return 0
    rows = [
        {
            "user_id": user_id,
            "kind": c.kind,
            "urgency": c.urgency,
            "title": c.title[:300],
            "body": c.body,
            "link": c.link,
            "dedupe_key": c.dedupe_key,
            # The run's clock, so holding and expiry agree with the rules that made it.
            "created_at": now,
        }
        for c in cands
    ]
    result = await db.execute(
        insert(Notification)
        .values(rows)
        .on_conflict_do_nothing(constraint="uq_notifications_dedupe")
        .returning(Notification.id)
    )
    return len(result.all())


def _payload(n: Notification) -> dict[str, Any]:
    return {
        "title": n.title,
        "body": n.body,
        "link": n.link or "/dashboard",
        "id": str(n.id),
        "tag": n.kind.value,
    }


async def _push(db: AsyncSession, user_id: uuid.UUID, n: Notification, now: datetime) -> int:
    sender = channels.push_sender()
    sent = 0
    for sub in await _devices(db, user_id):
        result = await sender.send(
            channels.PushTarget(sub.endpoint, sub.p256dh, sub.auth), _payload(n)
        )
        if result == "ok":
            sub.last_ok_at, sub.failures = now, 0
            sent += 1
        elif result == "gone" or sub.failures + 1 >= MAX_FAILURES:
            await db.delete(sub)
        else:
            sub.failures += 1
    return sent


def _link(path: str | None) -> str:
    return get_settings().public_url.rstrip("/") + (path or "/dashboard")


async def _email(user: users.User, prefs: NotificationPrefs, n: Notification) -> None:
    to = prefs.email or user.email
    text = f"{n.title}\n\n{n.body}\n\nOpen: {_link(n.link)}\n".strip()
    html = (
        f"<p><strong>{escape(n.title)}</strong></p><p>{escape(n.body)}</p>"
        f'<p><a href="{escape(_link(n.link))}">Open in Command Center</a></p>'
    )
    await channels.mailer().send(to, n.title, text, html)


async def deliver(
    db: AsyncSession, user: users.User, prefs: NotificationPrefs, now: datetime
) -> tuple[int, int]:
    """Send what is waiting. Returns (pushed, emailed) counts of notifications."""
    local = to_local_naive(now, user.timezone).time()
    quiet = is_quiet(local, prefs.quiet_start, prefs.quiet_end)
    push_ok = channels.push_sender().configured()
    mail_ok = channels.mailer().configured()
    rows = (
        await db.scalars(
            sa.select(Notification).where(
                Notification.user_id == user.id,
                sa.or_(Notification.pushed_at.is_(None), Notification.emailed_at.is_(None)),
            )
        )
    ).all()
    pushed = emailed = 0
    for n in rows:
        stale = n.created_at < now - HOLD_FOR or n.read_at is not None
        test = n.kind == NotificationKind.test
        if n.pushed_at is None:
            if stale or not (push_ok and wants(prefs, n.kind, "push")):
                n.pushed_at = now  # decided: nothing to send
            elif not quiet or test:
                if await _push(db, user.id, n, now):
                    pushed += 1
                n.pushed_at = now
        if n.emailed_at is None:
            if stale or not (mail_ok and wants(prefs, n.kind, "email")):
                n.emailed_at = now
            elif not quiet or test or n.kind == NotificationKind.digest:
                try:
                    if n.kind == NotificationKind.digest:
                        await _send_digest(db, user, prefs, n)
                    else:
                        await _email(user, prefs, n)
                    emailed += 1
                except Exception as exc:  # SMTP trouble: retried next run, then dropped
                    log.warning("notifications.email_failed", error=str(exc)[:200])
                    continue
                n.emailed_at = now
    await db.flush()
    return pushed, emailed


async def _digest_due(
    db: AsyncSession, user: users.User, prefs: NotificationPrefs, now: datetime
) -> Candidate | None:
    if not prefs.digest_enabled:
        return None
    local = to_local_naive(now, user.timezone)
    at = datetime.combine(local.date(), prefs.digest_time)
    if not (at <= local < at + DIGEST_WINDOW):
        return None
    return Candidate(
        NotificationKind.digest,
        f"digest:{local.date()}",
        f"Your day, {local:%A %d %B}",
        "Today's priorities, agenda and deadlines.",
        "/dashboard",
    )


async def _send_digest(
    db: AsyncSession, user: users.User, prefs: NotificationPrefs, n: Notification
) -> None:
    f = await insights.daily_facts(db, user)
    lines: list[str] = []
    html: list[str] = [f"<h2 style='font-family:Georgia,serif'>{escape(n.title)}</h2>"]

    def section(title: str, items: list[str]) -> None:
        if not items:
            return
        lines.append(f"{title}:")
        lines.extend(f"  - {i}" for i in items)
        lines.append("")
        html.append(
            f"<h3>{escape(title)}</h3><ul>"
            + "".join(f"<li>{escape(i)}</li>" for i in items)
            + "</ul>"
        )

    zone = ZoneInfo(user.timezone)
    section("Top priorities", [t.title for t in f.priorities])
    section(
        "Agenda",
        [
            f"{e.start_at.astimezone(zone):%H:%M} {e.title}"
            if e.start_at and not e.all_day
            else e.title
            for e in f.agenda
        ],
    )
    section(
        "Deadlines this week",
        [f"{t.title} ({t.due_date:%a})" if t.due_date else t.title for t in f.deadlines],
    )
    section("Overdue", [t.title for t in f.overdue])
    section("Goals needing attention", [g.title for g in f.goals_attention])
    extras = []
    if f.cards_due:
        extras.append(f"{f.cards_due} review cards due")
    if f.payments_due:
        extras.append("Payments due: " + ", ".join(f.payments_due))
    extras.append(f"{f.free_minutes_left // 60}h {f.free_minutes_left % 60}m free today")
    section("Also", extras)
    text = "\n".join(lines) + f"\nOpen your dashboard: {_link('/dashboard')}\n"
    html.append(f'<p><a href="{escape(_link("/dashboard"))}">Open your dashboard</a></p>')
    await channels.mailer().send(prefs.email or user.email, n.title, text, "".join(html))


async def run_user(db: AsyncSession, user: users.User, now: datetime | None = None) -> CheckOut:
    now = now or utcnow()
    prefs = await get_prefs(db, user.id)
    cands = candidates(await gather(db, user, now), now, user.timezone)
    digest = await _digest_due(db, user, prefs, now)
    if digest:
        cands.append(digest)
    created = await _insert(db, user.id, cands, now)
    pushed, emailed = await deliver(db, user, prefs, now)
    return CheckOut(created=created, pushed=pushed, emailed=emailed)


async def run_all(sessionmaker: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    """The 5-minute job; each user in their own transaction."""
    stats = {"users": 0, "created": 0, "errors": 0}
    async with sessionmaker() as db:
        user_ids = await users.list_user_ids(db)
    stats["users"] = len(user_ids)
    for user_id in user_ids:
        try:
            async with sessionmaker() as db, db.begin():
                user = await users.get_user(db, user_id)
                if user is not None:
                    stats["created"] += (await run_user(db, user)).created
        except Exception:
            stats["errors"] += 1
            log.exception("notifications.run_failed", user_id=str(user_id))
    return stats


# --- the bell ----------------------------------------------------------------------------


async def list_notifications(
    db: AsyncSession, user_id: uuid.UUID, *, unread_only: bool = False, limit: int = 30
) -> NotificationList:
    stmt = sa.select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    rows = await db.scalars(
        stmt.order_by(Notification.created_at.desc(), Notification.id).limit(limit)
    )
    unread = await db.scalar(
        sa.select(sa.func.count()).where(
            Notification.user_id == user_id, Notification.read_at.is_(None)
        )
    )
    return NotificationList(
        items=[NotificationOut.model_validate(n) for n in rows.all()], unread=unread or 0
    )


async def mark_read(db: AsyncSession, user_id: uuid.UUID, notification_id: uuid.UUID | None) -> int:
    stmt = sa.update(Notification).where(
        Notification.user_id == user_id, Notification.read_at.is_(None)
    )
    if notification_id is not None:
        n = await db.get(Notification, notification_id)
        if n is None or n.user_id != user_id:
            raise NotFound("Notification not found.", code="notification_not_found")
        stmt = stmt.where(Notification.id == notification_id)
    result = await db.execute(stmt.values(read_at=utcnow()))
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


# --- devices -----------------------------------------------------------------------------


async def subscribe(
    db: AsyncSession, user: users.User, data: SubscriptionIn, user_agent: str | None
) -> DeviceOut:
    existing = await db.scalar(
        sa.select(PushSubscription).where(PushSubscription.endpoint == data.endpoint)
    )
    if existing is not None and existing.user_id != user.id:
        # The browser moved to another account: it belongs to whoever subscribed last.
        await db.delete(existing)
        await db.flush()
        existing = None
    if existing is None:
        existing = PushSubscription(user_id=user.id, endpoint=data.endpoint)
        db.add(existing)
    existing.p256dh, existing.auth = data.keys.p256dh, data.keys.auth
    existing.user_agent, existing.failures = (user_agent or "")[:300] or None, 0
    await db.flush()
    await activity.record(
        db,
        user_id=user.id,
        entity_type="push_subscription",
        entity_id=existing.id,
        action=ActivityAction.created,
        actor=Actor.user,
        changes={"user_agent": [None, existing.user_agent]},
    )
    return DeviceOut.model_validate(existing)


async def list_devices(db: AsyncSession, user_id: uuid.UUID) -> list[DeviceOut]:
    return [DeviceOut.model_validate(d) for d in await _devices(db, user_id)]


async def remove_device(db: AsyncSession, user: users.User, device_id: uuid.UUID) -> None:
    d = await db.get(PushSubscription, device_id)
    if d is None or d.user_id != user.id:
        raise NotFound("Device not found.", code="device_not_found")
    await activity.record(
        db,
        user_id=user.id,
        entity_type="push_subscription",
        entity_id=d.id,
        action=ActivityAction.deleted,
        actor=Actor.user,
        changes=None,
    )
    await db.delete(d)
    await db.flush()


async def send_test(db: AsyncSession, user: users.User, channel: str) -> TestOut:
    now = utcnow()
    if channel == "push":
        if not channels.push_sender().configured():
            raise ServiceUnavailable(
                "Push isn't set up on the server (run `make vapid`).", code="push_not_configured"
            )
        if not await _devices(db, user.id):
            raise ServiceUnavailable(
                "Allow notifications in this browser first.", code="no_devices"
            )
    elif not channels.mailer().configured():
        raise ServiceUnavailable(
            "Email isn't set up on the server (SMTP_HOST).", code="email_not_configured"
        )
    n = Notification(
        user_id=user.id,
        kind=NotificationKind.test,
        urgency=Urgency.normal,
        title="Test notification",
        body=f"Sent {to_local_naive(now, user.timezone):%H:%M}. Notifications work.",
        link="/settings",
        dedupe_key=f"test:{uuid.uuid4()}",
        # The other channel is not part of this test.
        pushed_at=now if channel == "email" else None,
        emailed_at=now if channel == "push" else None,
    )
    db.add(n)
    await db.flush()
    pushed, emailed = await deliver(db, user, await get_prefs(db, user.id), now)
    sent = pushed if channel == "push" else emailed
    return TestOut(
        sent=sent,
        detail="Sent." if sent else "Nothing was delivered; check the device or SMTP settings.",
    )
