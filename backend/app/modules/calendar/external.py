"""Calendar rows mirrored from an external calendar (P6.2), provider-neutral.

An integration turns a provider's event into an `ExternalEvent` and calls `apply_external`.
The model maps one to one onto ours:
- a single event or a recurring series is one row;
- a moved or edited occurrence is an exception row keyed by `original_start_at`;
- a cancelled occurrence is an exception with `is_cancelled`;
- a cancelled single event or series is soft-deleted, with its exceptions.

Conflicts: a row changed here and there since the last sync keeps the newer edit. When the
remote edit wins, the local one is noted in the activity log (ADR 0025)."""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Unprocessable
from app.core.time import utcnow
from app.modules.activity import service as activity
from app.modules.calendar.models import CalendarEvent
from app.modules.calendar.sync import sync_writes
from app.shared import recurrence
from app.shared.enums import ActivityAction, Actor, EventKind, EventSource, Flexibility

Outcome = Literal[
    "created", "updated", "deleted", "unchanged", "conflict_remote", "conflict_local", "skipped"
]


@dataclass
class ExternalEvent:
    provider: str
    calendar_id: str
    external_id: str
    etag: str | None
    updated: datetime | None
    cancelled: bool = False
    title: str | None = None
    description: str | None = None
    location: str | None = None
    busy: bool = True
    all_day: bool = False
    start_at: datetime | None = None
    end_at: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    timezone: str | None = None
    recurrence_rule: str | None = None
    # Occurrences removed from a series (EXDATE), as their original starts.
    exdates: list[datetime] = field(default_factory=list)
    # For an occurrence of a series: the series' external id and the original start.
    series_external_id: str | None = None
    original_start: datetime | None = None


async def find_external(
    db: AsyncSession, user_id: uuid.UUID, provider: str, calendar_id: str, external_id: str
) -> CalendarEvent | None:
    return await db.scalar(
        sa.select(CalendarEvent).where(
            CalendarEvent.user_id == user_id,
            CalendarEvent.external_provider == provider,
            CalendarEvent.external_calendar_id == calendar_id,
            CalendarEvent.external_id == external_id,
            CalendarEvent.deleted_at.is_(None),
        )
    )


def _times(ev: CalendarEvent, ext: ExternalEvent) -> None:
    if ext.all_day:
        if ext.start_date is None or ext.end_date is None or ext.end_date <= ext.start_date:
            raise Unprocessable("bad all-day span", code="external_bad_times")
        ev.all_day, ev.start_date, ev.end_date, ev.start_at, ev.end_at = (
            True,
            ext.start_date,
            ext.end_date,
            None,
            None,
        )
    else:
        if ext.start_at is None or ext.end_at is None or ext.end_at <= ext.start_at:
            raise Unprocessable("bad timed span", code="external_bad_times")
        ev.all_day, ev.start_at, ev.end_at, ev.start_date, ev.end_date = (
            False,
            ext.start_at,
            ext.end_at,
            None,
            None,
        )


def _fields(ev: CalendarEvent, ext: ExternalEvent, default_tz: str) -> None:
    ev.title = (ext.title or "(No title)")[:300]
    ev.description = ext.description
    ev.location = ext.location
    ev.busy = ext.busy
    ev.timezone = ext.timezone or ev.timezone or default_tz
    _times(ev, ext)


def _stamp(ev: CalendarEvent, ext: ExternalEvent) -> None:
    ev.external_provider = ext.provider
    ev.external_calendar_id = ext.calendar_id
    ev.external_id = ext.external_id
    ev.external_etag = ext.etag
    ev.external_updated_at = ext.updated
    ev.sync_state = "synced"


def _set_rule(ev: CalendarEvent, rule: str | None) -> None:
    from app.modules.calendar.expand import compute_until, series_dtstart

    if rule is None:
        ev.recurrence_rule, ev.recurrence_until = None, None
        return
    ev.recurrence_rule = recurrence.validate(rule, series_dtstart(ev))
    ev.recurrence_until = compute_until(ev)


async def _record(
    db: AsyncSession,
    ev: CalendarEvent,
    action: ActivityAction,
    changes: dict[str, list[object]] | None,
) -> None:
    await activity.record(
        db,
        user_id=ev.user_id,
        entity_type="calendar_event",
        entity_id=ev.id,
        action=action,
        actor=Actor.system,
        changes=changes,
    )


def _remote_newer(ev: CalendarEvent, ext: ExternalEvent) -> bool:
    return ext.updated is not None and ext.updated >= ev.updated_at


async def _occurrence(
    db: AsyncSession, user_id: uuid.UUID, ext: ExternalEvent, default_tz: str
) -> Outcome:
    assert ext.series_external_id and ext.original_start
    parent = await find_external(db, user_id, ext.provider, ext.calendar_id, ext.series_external_id)
    if parent is None:
        return "skipped"  # the series isn't here (outside the synced window)
    original = ext.original_start.astimezone(UTC)
    row = await db.scalar(
        sa.select(CalendarEvent).where(
            CalendarEvent.recurrence_parent_id == parent.id,
            CalendarEvent.original_start_at == original,
        )
    )
    if row is not None and row.external_etag == ext.etag:
        return "unchanged"
    created = row is None
    if row is None:
        row = CalendarEvent(
            user_id=user_id,
            kind=EventKind.event,
            title=parent.title,
            timezone=parent.timezone,
            flexibility=parent.flexibility,
            busy=parent.busy,
            area_id=parent.area_id,
            color=parent.color,
            source=parent.source,
            recurrence_parent_id=parent.id,
            original_start_at=original,
        )
        db.add(row)
    elif row.sync_state == "pending" and not _remote_newer(row, ext):
        row.external_etag = ext.etag
        return "conflict_local"
    if ext.cancelled:
        row.is_cancelled = True
        if created:  # the times of the cancelled slot
            length = (
                (parent.end_date - parent.start_date)
                if parent.all_day and parent.end_date and parent.start_date
                else (parent.end_at - parent.start_at)
                if parent.end_at and parent.start_at
                else timedelta(hours=1)
            )
            if parent.all_day:
                day = original.astimezone(ZoneInfo(parent.timezone)).date()
                row.all_day, row.start_date, row.end_date = True, day, day + length
            else:
                row.start_at, row.end_at = original, original + length
    else:
        row.is_cancelled = False
        _fields(row, ext, default_tz)
    _stamp(row, ext)
    await db.flush()
    await _record(
        db,
        row,
        ActivityAction.created if created else ActivityAction.updated,
        {"synced_from": [None, ext.provider]},
    )
    return "created" if created else "updated"


async def apply_external(
    db: AsyncSession, user_id: uuid.UUID, default_tz: str, ext: ExternalEvent
) -> Outcome:
    """Bring the local copy in line with one external event. Idempotent: an unchanged etag
    is a no-op, so a full resync costs reads only."""
    with sync_writes(db):
        try:
            if ext.series_external_id and ext.original_start:
                return await _occurrence(db, user_id, ext, default_tz)
            row = await find_external(db, user_id, ext.provider, ext.calendar_id, ext.external_id)
            if ext.cancelled:
                if row is None:
                    return "unchanged"
                now = utcnow()
                row.deleted_at = now
                await db.execute(
                    sa.update(CalendarEvent)
                    .where(
                        CalendarEvent.recurrence_parent_id == row.id,
                        CalendarEvent.deleted_at.is_(None),
                    )
                    .values(deleted_at=now)
                )
                row.sync_state = "synced"
                await db.flush()
                await _record(
                    db, row, ActivityAction.deleted, {"synced_from": [None, ext.provider]}
                )
                return "deleted"
            if row is not None and row.external_etag == ext.etag:
                return "unchanged"
            outcome: Outcome = "updated"
            if row is None:
                row = CalendarEvent(
                    user_id=user_id,
                    kind=EventKind.event,
                    flexibility=Flexibility.fixed,
                    source=EventSource.google if ext.provider == "google" else EventSource.import_,
                    timezone=ext.timezone or default_tz,
                )
                db.add(row)
                outcome = "created"
            elif row.sync_state == "pending":
                if not _remote_newer(row, ext):
                    # Ours is newer: keep it; the push overwrites theirs with this etag.
                    row.external_etag = ext.etag
                    await db.flush()
                    return "conflict_local"
                await _record(
                    db,
                    row,
                    ActivityAction.updated,
                    {"conflict": ["local edit", "kept the newer edit from " + ext.provider]},
                )
                outcome = "conflict_remote"
            if row.kind == EventKind.work_block:
                return "skipped"  # work blocks only go out
            before = (row.title, row.start_at, row.start_date, row.recurrence_rule)
            _fields(row, ext, default_tz)
            _set_rule(row, ext.recurrence_rule)
            _stamp(row, ext)
            await db.flush()
            for exdate in ext.exdates:
                await _occurrence(
                    db,
                    user_id,
                    ExternalEvent(
                        provider=ext.provider,
                        calendar_id=ext.calendar_id,
                        external_id=f"{ext.external_id}#ex{exdate.isoformat()}",
                        etag=None,
                        updated=ext.updated,
                        cancelled=True,
                        series_external_id=ext.external_id,
                        original_start=exdate,
                    ),
                    default_tz,
                )
            if outcome == "created":
                await _record(
                    db, row, ActivityAction.created, {"synced_from": [None, ext.provider]}
                )
            elif before != (row.title, row.start_at, row.start_date, row.recurrence_rule):
                await _record(
                    db, row, ActivityAction.updated, {"synced_from": [None, ext.provider]}
                )
            return outcome
        except (Unprocessable, recurrence.RuleError):
            return "skipped"


# --- the outbound side -------------------------------------------------------------------


async def pending_events(
    db: AsyncSession, user_id: uuid.UUID, limit: int = 200
) -> list[CalendarEvent]:
    """Rows changed here since their last push, deleted ones included. Series and single
    events come before their exceptions (an exception needs its series' remote id)."""
    rows = await db.scalars(
        sa.select(CalendarEvent)
        .where(CalendarEvent.user_id == user_id, CalendarEvent.sync_state == "pending")
        .order_by(CalendarEvent.recurrence_parent_id.is_not(None), CalendarEvent.created_at)
        .limit(limit)
    )
    return list(rows.all())


async def get_row(
    db: AsyncSession, user_id: uuid.UUID, event_id: uuid.UUID
) -> CalendarEvent | None:
    ev = await db.get(CalendarEvent, event_id)
    return ev if ev is not None and ev.user_id == user_id else None


async def mark_pushed(
    db: AsyncSession,
    ev: CalendarEvent,
    *,
    provider: str | None = None,
    calendar_id: str | None = None,
    external_id: str | None = None,
    etag: str | None = None,
    updated: datetime | None = None,
    state: str | None = "synced",
) -> None:
    """Record the remote copy after a push (or that the row isn't synced: state None)."""
    with sync_writes(db):
        if external_id is not None:
            ev.external_provider, ev.external_calendar_id, ev.external_id = (
                provider,
                calendar_id,
                external_id,
            )
        if etag is not None:
            ev.external_etag = etag
        if updated is not None:
            ev.external_updated_at = updated
        ev.sync_state = state
        await db.flush()


async def calendar_rows(
    db: AsyncSession, user_id: uuid.UUID, provider: str, calendar_id: str
) -> list[CalendarEvent]:
    """Live local copies of one external calendar (series, singles and exceptions)."""
    rows = await db.scalars(
        sa.select(CalendarEvent).where(
            CalendarEvent.user_id == user_id,
            CalendarEvent.external_provider == provider,
            CalendarEvent.external_calendar_id == calendar_id,
            CalendarEvent.deleted_at.is_(None),
        )
    )
    return list(rows.all())


async def forget_provider(
    db: AsyncSession,
    user_id: uuid.UUID,
    provider: str,
    imported: EventSource,
    calendar_id: str | None = None,
) -> int:
    """Disconnecting (or unlinking one calendar): imported copies go; your own events stay
    and lose their remote link."""
    now = utcnow()
    scope = [CalendarEvent.user_id == user_id, CalendarEvent.external_provider == provider]
    if calendar_id is not None:
        scope.append(CalendarEvent.external_calendar_id == calendar_id)
    with sync_writes(db):
        removed = await db.execute(
            sa.update(CalendarEvent)
            .where(*scope, CalendarEvent.source == imported, CalendarEvent.deleted_at.is_(None))
            .values(deleted_at=now)
        )
        await db.execute(
            sa.update(CalendarEvent)
            .where(*scope)
            .values(
                external_provider=None,
                external_calendar_id=None,
                external_id=None,
                external_etag=None,
                external_updated_at=None,
                sync_state=None,
            )
        )
    return int(removed.rowcount or 0)  # type: ignore[attr-defined]
