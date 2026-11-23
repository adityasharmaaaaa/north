"""Which reminders exist right now. Pure: facts and the time in, candidates out.

Every candidate has a `dedupe_key`, so running the rules every few minutes creates each
reminder once. Daily reminders key on the local date and only appear from a local hour, so
they fire once, at a sensible time, in your timezone (ADR 0024)."""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.modules.notifications.models import NotificationKind as K
from app.modules.notifications.models import Urgency

SESSION_LEAD = timedelta(minutes=10)
DUE_LEAD = timedelta(minutes=60)
MORNING = time(9, 0)
CARDS_AT = time(18, 0)
HABITS_AT = time(20, 0)


@dataclass(frozen=True)
class Candidate:
    kind: K
    dedupe_key: str
    title: str
    body: str = ""
    link: str | None = None
    urgency: Urgency = Urgency.normal


@dataclass(frozen=True)
class SessionSoon:
    id: uuid.UUID
    title: str
    start: datetime


@dataclass(frozen=True)
class TaskRef:
    id: uuid.UUID
    title: str
    due_at: datetime | None = None


@dataclass(frozen=True)
class Bill:
    id: uuid.UUID
    name: str
    amount_paise: int
    next_due: date


@dataclass
class Facts:
    sessions: list[SessionSoon] = field(default_factory=list)
    due_soon: list[TaskRef] = field(default_factory=list)
    overdue_critical: list[TaskRef] = field(default_factory=list)
    unplanned_today: list[TaskRef] = field(default_factory=list)
    bills: list[Bill] = field(default_factory=list)
    habits_left: list[str] = field(default_factory=list)
    cards_due: int = 0
    plan: tuple[uuid.UUID, str] | None = None


def _hm(dt: datetime, zone: ZoneInfo) -> str:
    return dt.astimezone(zone).strftime("%H:%M")


def _rupees(paise: int) -> str:
    return f"₹{paise / 100:,.0f}" if paise % 100 == 0 else f"₹{paise / 100:,.2f}"


def _names(items: list[str], n: int = 3) -> str:
    shown = ", ".join(items[:n])
    return shown + (f" and {len(items) - n} more" if len(items) > n else "")


def candidates(f: Facts, now: datetime, tz: str) -> list[Candidate]:
    zone = ZoneInfo(tz)
    local = now.astimezone(zone)
    today = local.date()
    clock = local.time()
    out: list[Candidate] = []

    for s in f.sessions:
        if now < s.start <= now + SESSION_LEAD:
            out.append(
                Candidate(
                    K.session_soon,
                    f"session:{s.id}:{s.start.isoformat()}",
                    f"{s.title} starts at {_hm(s.start, zone)}",
                    "Your planned work block is about to begin.",
                    "/focus",
                )
            )
    for t in f.due_soon:
        if t.due_at and now < t.due_at <= now + DUE_LEAD:
            out.append(
                Candidate(
                    K.task_due_soon,
                    f"due:{t.id}:{t.due_at.isoformat()}",
                    f"Due at {_hm(t.due_at, zone)}: {t.title}",
                    link=f"/tasks?task={t.id}",
                )
            )
    for t in f.overdue_critical:
        out.append(
            Candidate(
                K.overdue_critical,
                f"overdue:{t.id}:{today}",
                f"Overdue and critical: {t.title}",
                "Do it, reschedule it, or lower its priority.",
                f"/tasks?task={t.id}",
                Urgency.urgent,
            )
        )
    if clock >= MORNING:
        for t in f.unplanned_today:
            out.append(
                Candidate(
                    K.deadline_unplanned,
                    f"unplanned:{t.id}:{today}",
                    f"Due today with no time planned: {t.title}",
                    "Plan a block for it or move the deadline.",
                    "/planner",
                    Urgency.urgent,
                )
            )
        for b in f.bills:
            if b.next_due == today + timedelta(days=1):
                out.append(
                    Candidate(
                        K.bill_due,
                        f"bill:{b.id}:{b.next_due}",
                        f"{b.name} ({_rupees(b.amount_paise)}) is due tomorrow",
                        link="/finance",
                    )
                )
    if clock >= CARDS_AT and f.cards_due > 0:
        out.append(
            Candidate(
                K.cards_waiting,
                f"cards:{today}",
                f"{f.cards_due} review card{'s' if f.cards_due != 1 else ''} waiting",
                "A few minutes now keeps them from piling up.",
                "/learning/review",
            )
        )
    if clock >= HABITS_AT and f.habits_left:
        out.append(
            Candidate(
                K.habits_left,
                f"habits:{today}",
                f"Habits left today: {_names(f.habits_left)}",
                link="/habits",
            )
        )
    if f.plan is not None:
        pid, title = f.plan
        out.append(
            Candidate(
                K.plan_ready,
                f"plan:{pid}",
                f"A new plan is ready to review: {title}",
                link="/planner",
            )
        )
    return out


def is_quiet(local: time, start: time | None, end: time | None) -> bool:
    """Inside quiet hours; a range like 22:00 to 07:00 wraps past midnight."""
    if start is None or end is None or start == end:
        return False
    if start < end:
        return start <= local < end
    return local >= start or local < end
