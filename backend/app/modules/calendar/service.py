"""Calendar events: one-off events, recurring series with exceptions, and the work blocks
that the sessions module creates. Owns planned time, recurrence and fixed-vs-flexible.

Scoped edits on a recurring series (PLAN §4.3):
- this: insert or update an exception row keyed by (recurrence_parent_id, original_start_at).
- following: end the series just before the occurrence and start a new series there.
- all: edit the series row. When the timing or rule changes, existing exceptions are dropped
  because their original_start keys no longer line up with the new pattern."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import ensure_aware, utcnow
from app.modules.activity import service as activity
from app.modules.calendar import sync as _sync  # noqa: F401  (registers change marking)
from app.modules.calendar.expand import (
    Occurrence,
    Slot,
    compute_until,
    event_span,
    expand_series,
    free_slots,
    is_occurrence,
    series_dtstart,
    single,
)
from app.modules.calendar.external import (
    ExternalEvent,
    apply_external,
    calendar_rows,
    find_external,
    forget_provider,
    get_row,
    mark_pushed,
    pending_events,
)
from app.modules.calendar.models import CalendarEvent
from app.modules.calendar.schemas import EventCreate, EventPatch
from app.modules.calendar.sync import sync_writes
from app.modules.users import service as users
from app.shared import recurrence
from app.shared.enums import ActivityAction, Actor, EditScope, EventKind, Flexibility

__all__ = [
    "CalendarEvent",
    "ExternalEvent",
    "Occurrence",
    "Slot",
    "apply_external",
    "calendar_rows",
    "check_window",
    "find_external",
    "forget_provider",
    "get_row",
    "mark_pushed",
    "pending_events",
    "sync_writes",
]

EVENT_FIELDS = ["title", "kind", "flexibility", "all_day", "start_at", "end_at", "start_date"]
COPY_FIELDS = [
    "kind",
    "title",
    "description",
    "location",
    "area_id",
    "color",
    "flexibility",
    "busy",
    "all_day",
    "timezone",
    "source",
]
TIME_FIELDS = {"all_day", "start_at", "end_at", "start_date", "end_date", "timezone"}
WORK_BLOCK_EDITABLE = {"start_at", "end_at", "flexibility", "busy", "description", "color"}
# Exceptions can only drift so far from their slot; bounds the exception lookup per window.
MAX_EXCEPTION_DRIFT = timedelta(days=32)


MAX_WINDOW = timedelta(days=62)


def check_window(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    """Validate a read window (feed, free time). Naive datetimes are read as UTC."""
    start, end = ensure_aware(start), ensure_aware(end)
    if end <= start:
        raise Unprocessable("end must be after start.", code="invalid_window")
    if end - start > MAX_WINDOW:
        raise Unprocessable("The window may span at most 62 days.", code="window_too_large")
    return start, end


# --- lookups ---------------------------------------------------------------------------


async def get_event(db: AsyncSession, user_id: uuid.UUID, event_id: uuid.UUID) -> CalendarEvent:
    ev = await db.get(CalendarEvent, event_id)
    if ev is None or ev.user_id != user_id or ev.deleted_at is not None:
        raise NotFound("Event not found.", code="event_not_found")
    return ev


async def events_by_ids(
    db: AsyncSession, user_id: uuid.UUID, ids: set[uuid.UUID]
) -> dict[uuid.UUID, CalendarEvent]:
    if not ids:
        return {}
    rows = await db.scalars(
        sa.select(CalendarEvent).where(
            CalendarEvent.user_id == user_id,
            CalendarEvent.id.in_(ids),
            CalendarEvent.deleted_at.is_(None),
        )
    )
    return {e.id: e for e in rows.all()}


async def occurrences(
    db: AsyncSession, user_id: uuid.UUID, start: datetime, end: datetime
) -> list[Occurrence]:
    """Every non-cancelled occurrence (events and work blocks) overlapping [start, end)."""
    pad = timedelta(days=1)  # all-day spans shift by at most ±14h with the zone
    lo_date, hi_date = (start - pad).date(), (end + pad).date()
    base = sa.select(CalendarEvent).where(
        CalendarEvent.user_id == user_id, CalendarEvent.deleted_at.is_(None)
    )
    concrete = list(
        (
            await db.scalars(
                base.where(
                    CalendarEvent.recurrence_rule.is_(None),
                    CalendarEvent.is_cancelled.is_(False),
                    sa.or_(
                        sa.and_(
                            CalendarEvent.all_day.is_(False),
                            CalendarEvent.start_at < end,
                            CalendarEvent.end_at > start,
                        ),
                        sa.and_(
                            CalendarEvent.all_day.is_(True),
                            CalendarEvent.start_date < hi_date,
                            CalendarEvent.end_date > lo_date,
                        ),
                    ),
                )
            )
        ).all()
    )
    series = list(
        (
            await db.scalars(
                base.where(
                    CalendarEvent.recurrence_rule.is_not(None),
                    sa.or_(CalendarEvent.start_at < end, CalendarEvent.start_date < hi_date),
                    sa.or_(
                        CalendarEvent.recurrence_until.is_(None),
                        CalendarEvent.recurrence_until > start,
                    ),
                )
            )
        ).all()
    )
    live_series = {s.id for s in series}
    # Exceptions whose series was deleted must not show up on their own.
    parent_ids = {e.recurrence_parent_id for e in concrete if e.recurrence_parent_id}
    alive_parents = (
        set(
            (
                await db.scalars(
                    sa.select(CalendarEvent.id).where(
                        CalendarEvent.id.in_(parent_ids), CalendarEvent.deleted_at.is_(None)
                    )
                )
            ).all()
        )
        if parent_ids
        else set()
    )

    out: list[Occurrence] = []
    for ev in concrete:
        if ev.recurrence_parent_id and ev.recurrence_parent_id not in alive_parents:
            continue
        occ = single(ev)
        s, e = occ.span
        if s < end and e > start:
            out.append(occ)

    skips: dict[uuid.UUID, set[datetime]] = {}
    if live_series:
        rows = await db.execute(
            sa.select(CalendarEvent.recurrence_parent_id, CalendarEvent.original_start_at).where(
                CalendarEvent.recurrence_parent_id.in_(live_series),
                CalendarEvent.original_start_at >= start - MAX_EXCEPTION_DRIFT,
                CalendarEvent.original_start_at < end + MAX_EXCEPTION_DRIFT,
            )
        )
        for parent_id, original in rows:
            if parent_id is not None and original is not None:
                skips.setdefault(parent_id, set()).add(original)
    for ev in series:
        out.extend(expand_series(ev, start, end, skips.get(ev.id)))
    out.sort(key=lambda o: (o.span[0], o.occurrence_id))
    return out


async def free_time(
    db: AsyncSession, user: users.User, start: datetime, end: datetime, min_minutes: int = 5
) -> list[Slot]:
    """Availability windows minus busy events and work blocks, in the user's timezone."""
    windows = await users.get_availability(db, user.id)
    busy = [o.span for o in await occurrences(db, user.id, start, end) if o.row.busy]
    return free_slots(windows, busy, user.timezone, start, end, min_minutes)


# --- helpers ---------------------------------------------------------------------------


def _check_rule(ev: CalendarEvent) -> None:
    if ev.recurrence_rule is None:
        ev.recurrence_until = None
        return
    try:
        ev.recurrence_rule = recurrence.validate(ev.recurrence_rule, series_dtstart(ev))
    except recurrence.RuleError as exc:
        raise Unprocessable(str(exc), code="invalid_recurrence") from exc
    ev.recurrence_until = compute_until(ev)


def _apply(ev: CalendarEvent, data: dict[str, Any]) -> bool:
    """Apply a validated patch to a row. Returns True when its time span changed."""
    before = (event_span(ev), ev.all_day)
    for key in ("title", "description", "location", "area_id", "color", "flexibility", "busy"):
        if key in data:
            setattr(ev, key, data[key])
    if "timezone" in data:
        ev.timezone = data["timezone"]
    if "recurrence_rule" in data:
        ev.recurrence_rule = data["recurrence_rule"]

    all_day = data.get("all_day", ev.all_day)
    if all_day:
        length = 1
        if ev.all_day and ev.start_date and ev.end_date:
            length = (ev.end_date - ev.start_date).days
        start_date = data.get("start_date") or ev.start_date
        if start_date is None:
            assert ev.start_at is not None
            start_date = ev.start_at.astimezone(ZoneInfo(ev.timezone)).date()
        # Moving keeps the length; an explicit end_date resizes.
        end_date = data.get("end_date") or start_date + timedelta(days=length)
        ev.all_day, ev.start_date, ev.end_date, ev.start_at, ev.end_at = (
            True,
            start_date,
            end_date,
            None,
            None,
        )
        if end_date <= start_date:
            raise Unprocessable("end_date must be after start_date.", code="invalid_times")
    else:
        start_at = data.get("start_at") or ev.start_at
        end_at = data.get("end_at") or ev.end_at
        if start_at is None or end_at is None:
            raise Unprocessable("Timed events need start_at and end_at.", code="invalid_times")
        if "start_at" in data and "end_at" not in data and ev.start_at and ev.end_at:
            end_at = start_at + (ev.end_at - ev.start_at)  # moving keeps the duration
        ev.all_day, ev.start_at, ev.end_at, ev.start_date, ev.end_date = (
            False,
            start_at,
            end_at,
            None,
            None,
        )
        if end_at <= start_at:
            raise Unprocessable("end_at must be after start_at.", code="invalid_times")
    return (event_span(ev), ev.all_day) != before


def _clean_patch(ev: CalendarEvent, patch: EventPatch) -> dict[str, Any]:
    data = patch.model_dump(exclude_unset=True, exclude={"confirm_fixed"})
    for key in ("flexibility", "busy", "all_day", "timezone"):
        if key in data and data[key] is None:
            raise Unprocessable(f"{key} cannot be null.", code="null_not_allowed")
    if ev.kind == EventKind.event and "title" in data and not data["title"]:
        raise Unprocessable("Events need a title.", code="null_not_allowed")
    if ev.kind == EventKind.work_block:
        forbidden = set(data) - WORK_BLOCK_EDITABLE
        if forbidden:
            raise Unprocessable(
                "Work blocks take their title from the task and cannot recur or be all-day: "
                + ", ".join(sorted(forbidden)),
                code="work_block_field",
            )
    return data


def _guard_fixed(ev: CalendarEvent, data: dict[str, Any], confirm: bool) -> None:
    """Invariant 6: nothing moves a fixed event without explicit confirmation."""
    if ev.flexibility != Flexibility.fixed or confirm:
        return
    if TIME_FIELDS & set(data) or "recurrence_rule" in data:
        probe = _clone(
            ev,
            recurrence_rule=ev.recurrence_rule,
            start_at=ev.start_at,
            end_at=ev.end_at,
            start_date=ev.start_date,
            end_date=ev.end_date,
        )
        if _apply(probe, data) or probe.recurrence_rule != ev.recurrence_rule:
            raise Conflict(
                "This event is fixed. Confirm to move it.",
                code="fixed_event_requires_confirmation",
            )


async def _record(
    db: AsyncSession,
    user_id: uuid.UUID,
    ev: CalendarEvent,
    action: ActivityAction,
    changes: dict[str, Any] | None,
    actor: Actor,
) -> None:
    await activity.record(
        db,
        user_id=user_id,
        entity_type="calendar_event",
        entity_id=ev.id,
        action=action,
        actor=actor,
        changes=changes,
    )


def _clone(ev: CalendarEvent, **overrides: Any) -> CalendarEvent:
    values = {f: getattr(ev, f) for f in COPY_FIELDS}
    values.update(user_id=ev.user_id, recurrence_rule=None)
    values.update(overrides)
    return CalendarEvent(**values)


def _occurrence_times(ev: CalendarEvent, original: datetime) -> dict[str, Any]:
    """Concrete times of the series occurrence that starts at `original`."""
    if ev.all_day:
        assert ev.start_date and ev.end_date
        day = original.astimezone(ZoneInfo(ev.timezone)).date()
        return {"start_date": day, "end_date": day + (ev.end_date - ev.start_date)}
    assert ev.start_at and ev.end_at
    return {"start_at": original, "end_at": original + (ev.end_at - ev.start_at)}


async def _require_occurrence(ev: CalendarEvent, occurrence_start: datetime | None) -> datetime:
    if occurrence_start is None:
        raise Unprocessable(
            "occurrence_start is required for this scope on a recurring event.",
            code="occurrence_required",
        )
    original = occurrence_start.astimezone(UTC)
    if not is_occurrence(ev, original):
        raise Unprocessable(
            "occurrence_start is not an occurrence of this series.", code="invalid_occurrence"
        )
    return original


async def _exception_for(
    db: AsyncSession, series: CalendarEvent, original: datetime
) -> CalendarEvent | None:
    return await db.scalar(
        sa.select(CalendarEvent).where(
            CalendarEvent.recurrence_parent_id == series.id,
            CalendarEvent.original_start_at == original,
        )
    )


async def _drop_exceptions(
    db: AsyncSession, series: CalendarEvent, from_original: datetime | None = None
) -> None:
    stmt = sa.delete(CalendarEvent).where(CalendarEvent.recurrence_parent_id == series.id)
    if from_original is not None:
        stmt = stmt.where(CalendarEvent.original_start_at >= from_original)
    await db.execute(stmt)


# --- writes ----------------------------------------------------------------------------


async def create_event(
    db: AsyncSession, user: users.User, data: EventCreate, actor: Actor = Actor.user
) -> CalendarEvent:
    await users.ensure_area(db, user.id, data.area_id)
    ev = CalendarEvent(
        user_id=user.id,
        kind=EventKind.event,
        timezone=data.timezone or user.timezone,
        **data.model_dump(exclude={"timezone"}),
    )
    _check_rule(ev)
    db.add(ev)
    await db.flush()
    await _record(
        db, user.id, ev, ActivityAction.created, activity.snapshot(ev, EVENT_FIELDS), actor
    )
    return ev


async def create_work_block(
    db: AsyncSession,
    user: users.User,
    start_at: datetime,
    end_at: datetime,
    *,
    actor: Actor = Actor.user,
    flexibility: Flexibility = Flexibility.flexible,
) -> CalendarEvent:
    if end_at <= start_at:
        raise Unprocessable("end_at must be after start_at.", code="invalid_times")
    ev = CalendarEvent(
        user_id=user.id,
        kind=EventKind.work_block,
        title=None,
        flexibility=flexibility,
        busy=True,
        all_day=False,
        start_at=start_at,
        end_at=end_at,
        timezone=user.timezone,
    )
    db.add(ev)
    await db.flush()
    await _record(
        db, user.id, ev, ActivityAction.created, activity.snapshot(ev, EVENT_FIELDS), actor
    )
    return ev


async def delete_work_block(
    db: AsyncSession, user_id: uuid.UUID, event_id: uuid.UUID, actor: Actor = Actor.user
) -> None:
    ev = await db.get(CalendarEvent, event_id)
    if ev is None or ev.user_id != user_id or ev.deleted_at is not None:
        return
    ev.deleted_at = utcnow()
    await db.flush()
    await _record(db, user_id, ev, ActivityAction.deleted, None, actor)


async def update_event(
    db: AsyncSession,
    user: users.User,
    event_id: uuid.UUID,
    patch: EventPatch,
    scope: EditScope = EditScope.all,
    occurrence_start: datetime | None = None,
    actor: Actor = Actor.user,
) -> CalendarEvent:
    """Returns the row that now represents the edited event or occurrence."""
    ev = await get_event(db, user.id, event_id)
    data = _clean_patch(ev, patch)
    if "area_id" in data:
        await users.ensure_area(db, user.id, data["area_id"])

    if ev.recurrence_parent_id is not None:  # an exception row
        if scope == EditScope.this:
            if "recurrence_rule" in data:
                raise Unprocessable(
                    "A single occurrence cannot have its own recurrence.",
                    code="recurrence_on_occurrence",
                )
            return await _update_row(db, user, ev, data, patch.confirm_fixed, actor)
        return await update_event(
            db, user, ev.recurrence_parent_id, patch, scope, ev.original_start_at, actor
        )

    if ev.recurrence_rule is None:
        return await _update_row(db, user, ev, data, patch.confirm_fixed, actor)

    if scope == EditScope.all:
        return await _update_series(
            db, user, ev, data, occurrence_start, patch.confirm_fixed, actor
        )
    original = await _require_occurrence(ev, occurrence_start)
    if scope == EditScope.this:
        if "recurrence_rule" in data:
            raise Unprocessable(
                "A single occurrence cannot have its own recurrence.",
                code="recurrence_on_occurrence",
            )
        exc = await _exception_for(db, ev, original)
        if exc is None:
            exc = _clone(
                ev,
                recurrence_parent_id=ev.id,
                original_start_at=original,
                **_occurrence_times(ev, original),
            )
            db.add(exc)
            await db.flush()
            await _record(
                db,
                user.id,
                exc,
                ActivityAction.created,
                {
                    "exception_of": [None, str(ev.id)],
                    "original_start_at": [None, original.isoformat()],
                },
                actor,
            )
        exc.is_cancelled = False
        return await _update_row(db, user, exc, data, patch.confirm_fixed, actor)

    # scope == following
    if original <= series_dtstart(ev).astimezone(UTC):
        return await _update_series(db, user, ev, data, original, patch.confirm_fixed, actor)
    assert ev.recurrence_rule
    dtstart = series_dtstart(ev)
    new = _clone(
        ev,
        recurrence_rule=recurrence.remaining_rule(ev.recurrence_rule, dtstart, original),
        **_occurrence_times(ev, original),
    )
    _guard_fixed(new, data, patch.confirm_fixed)
    truncated = recurrence.truncate_before(ev.recurrence_rule, dtstart, original)
    ev.recurrence_rule = truncated
    _check_rule(ev)
    timing_changed = _apply(new, data)
    _check_rule(new)
    db.add(new)
    await db.flush()
    if timing_changed or "recurrence_rule" in data:
        await _drop_exceptions(db, ev, original)
    else:
        await db.execute(
            sa.update(CalendarEvent)
            .where(
                CalendarEvent.recurrence_parent_id == ev.id,
                CalendarEvent.original_start_at >= original,
            )
            .values(recurrence_parent_id=new.id)
        )
    await db.flush()
    await _record(
        db,
        user.id,
        ev,
        ActivityAction.updated,
        {"split_at": [None, original.isoformat()], "continued_as": [None, str(new.id)]},
        actor,
    )
    await _record(
        db, user.id, new, ActivityAction.created, activity.snapshot(new, EVENT_FIELDS), actor
    )
    return new


async def _update_row(
    db: AsyncSession,
    user: users.User,
    ev: CalendarEvent,
    data: dict[str, Any],
    confirm_fixed: bool,
    actor: Actor,
) -> CalendarEvent:
    _guard_fixed(ev, data, confirm_fixed)
    changes = activity.diff(ev, data)
    _apply(ev, data)
    _check_rule(ev)
    await db.flush()
    if changes:
        await _record(db, user.id, ev, ActivityAction.updated, changes, actor)
    return ev


async def _update_series(
    db: AsyncSession,
    user: users.User,
    ev: CalendarEvent,
    data: dict[str, Any],
    occurrence_start: datetime | None,
    confirm_fixed: bool,
    actor: Actor,
) -> CalendarEvent:
    """scope=all. When the patch moves one occurrence (occurrence_start given), the whole
    series shifts by the same offset and takes the new duration."""
    if occurrence_start is not None and ("start_at" in data or "start_date" in data):
        original = await _require_occurrence(ev, occurrence_start)
        occ = _occurrence_times(ev, original)
        if not ev.all_day and "start_at" in data and not data.get("all_day"):
            delta = data["start_at"] - occ["start_at"]
            duration = (data.get("end_at") or (occ["end_at"] + delta)) - data["start_at"]
            assert ev.start_at
            data["start_at"] = ev.start_at + delta
            data["end_at"] = data["start_at"] + duration
        elif ev.all_day and data.get("all_day", True) and "start_date" in data:
            delta_days = data["start_date"] - occ["start_date"]
            length = (data.get("end_date") or (occ["end_date"] + delta_days)) - data["start_date"]
            assert ev.start_date
            data["start_date"] = ev.start_date + delta_days
            data["end_date"] = data["start_date"] + length
    _guard_fixed(ev, data, confirm_fixed)
    old_rule = ev.recurrence_rule
    changes = activity.diff(ev, data)
    timing_changed = _apply(ev, data)
    _check_rule(ev)
    if timing_changed or ev.recurrence_rule != old_rule:
        await _drop_exceptions(db, ev)
    await db.flush()
    if changes:
        await _record(db, user.id, ev, ActivityAction.updated, changes, actor)
    return ev


async def delete_event(
    db: AsyncSession,
    user: users.User,
    event_id: uuid.UUID,
    scope: EditScope = EditScope.all,
    occurrence_start: datetime | None = None,
    actor: Actor = Actor.user,
) -> None:
    ev = await get_event(db, user.id, event_id)
    if ev.kind == EventKind.work_block:
        raise Conflict(
            "Work blocks belong to a work session. Delete the session instead.",
            code="work_block_owned_by_session",
        )
    now = utcnow()
    if ev.recurrence_parent_id is not None:
        if scope == EditScope.this:
            ev.is_cancelled = True
            await db.flush()
            await _record(db, user.id, ev, ActivityAction.deleted, None, actor)
            return
        return await delete_event(
            db, user, ev.recurrence_parent_id, scope, ev.original_start_at, actor
        )

    if ev.recurrence_rule is None or scope == EditScope.all:
        ev.deleted_at = now
        await db.execute(
            sa.update(CalendarEvent)
            .where(CalendarEvent.recurrence_parent_id == ev.id, CalendarEvent.deleted_at.is_(None))
            .values(deleted_at=now)
        )
        await db.flush()
        await _record(db, user.id, ev, ActivityAction.deleted, None, actor)
        return

    original = await _require_occurrence(ev, occurrence_start)
    if scope == EditScope.this:
        exc = await _exception_for(db, ev, original)
        if exc is None:
            exc = _clone(
                ev,
                recurrence_parent_id=ev.id,
                original_start_at=original,
                **_occurrence_times(ev, original),
            )
            db.add(exc)
        exc.is_cancelled = True
        await db.flush()
        await _record(
            db,
            user.id,
            ev,
            ActivityAction.updated,
            {"cancelled_occurrence": [None, original.isoformat()]},
            actor,
        )
        return

    # following
    assert ev.recurrence_rule
    dtstart = series_dtstart(ev)
    truncated = recurrence.truncate_before(ev.recurrence_rule, dtstart, original)
    if truncated is None:
        return await delete_event(db, user, ev.id, EditScope.all, None, actor)
    old_rule = ev.recurrence_rule
    ev.recurrence_rule = truncated
    _check_rule(ev)
    await _drop_exceptions(db, ev, original)
    await db.flush()
    await _record(
        db,
        user.id,
        ev,
        ActivityAction.updated,
        {"recurrence_rule": [old_rule, ev.recurrence_rule]},
        actor,
    )
