"""Two-way Google Calendar sync (P6.2, ADR 0025). Push first, then pull.

Push sends every local row marked pending (calendar/sync.py):
- a row already linked to Google is patched with `If-Match` on its etag;
- an occurrence edit patches (or, if cancelled, deletes) the Google instance
  `{series}_{original start}`;
- a deleted row is deleted there;
- a new event of yours goes to your default calendar (if you chose to push new events);
- a work block goes one way to the "Command Center" calendar.
On a 412 the newer edit wins: Google's is pulled in, or ours is sent again without the etag.

Pull reads each linked calendar incrementally with its sync token (a full read the first
time and after a 410) and applies each change through the calendar module."""

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.modules.calendar import service as calendar
from app.modules.integrations.google import mapping
from app.modules.integrations.google.api import (
    CalendarApi,
    GoogleError,
    PreconditionFailed,
    Revoked,
    SyncTokenExpired,
)
from app.modules.integrations.models import CalendarLink, Integration
from app.modules.sessions import service as sessions
from app.modules.users import service as users
from app.shared.enums import EventKind, EventSource

log = structlog.get_logger()

INITIAL_WINDOW = timedelta(days=60)
WORK_CALENDAR = "Command Center"


@dataclass
class Stats:
    pushed: int = 0
    pulled: int = 0
    deleted: int = 0
    conflicts: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


def _target(ev: calendar.CalendarEvent, integ: Integration) -> str | None:
    """Which Google calendar a pending row belongs in, or None if it isn't synced."""
    if ev.external_calendar_id and ev.external_provider == mapping.PROVIDER:
        return ev.external_calendar_id
    s = integ.settings or {}
    if ev.kind == EventKind.work_block:
        return s.get("work_calendar") if s.get("work_blocks", True) else None
    if ev.recurrence_parent_id is not None:
        return None  # an exception follows its series (handled with the parent)
    if (
        s.get("push_new", True)
        and s.get("default_calendar")
        and ev.source != EventSource.google
        and ev.created_at >= integ.connected_at
    ):
        return str(s["default_calendar"])
    return None


async def _ensure_work_calendar(api: CalendarApi, integ: Integration, tz: str) -> None:
    s = dict(integ.settings or {})
    if s.get("work_blocks", True) and not s.get("work_calendar"):
        cal = await api.create_calendar(WORK_CALENDAR, tz)
        s["work_calendar"] = cal["id"]
        integ.settings = s


async def push(
    db: AsyncSession, user: users.User, integ: Integration, api: CalendarApi, stats: Stats
) -> None:
    await _ensure_work_calendar(api, integ, user.timezone)
    pending = await calendar.pending_events(db, user.id)
    blocks = [e.id for e in pending if e.kind == EventKind.work_block]
    titles = await sessions.block_titles(db, user.id, blocks)
    for ev in pending:
        try:
            await _push_one(db, user, integ, api, ev, titles.get(ev.id), stats)
        except Revoked:
            raise
        except GoogleError as exc:
            stats.errors.append(f"push {ev.id}: {exc}")
            log.warning("google.push_failed", event_id=str(ev.id), status=exc.status)


async def _push_one(
    db: AsyncSession,
    user: users.User,
    integ: Integration,
    api: CalendarApi,
    ev: calendar.CalendarEvent,
    title: str | None,
    stats: Stats,
) -> None:
    if ev.recurrence_parent_id is not None:
        parent = await calendar.get_row(db, user.id, ev.recurrence_parent_id)
        if parent is None or parent.external_id is None or parent.external_calendar_id is None:
            # The series isn't on Google (or not yet): nothing to send for this occurrence.
            await calendar.mark_pushed(
                db,
                ev,
                state=None if parent is None or parent.sync_state != "pending" else "pending",
            )
            return
        assert ev.original_start_at is not None
        iid = mapping.instance_id(parent.external_id, ev.original_start_at, parent.all_day)
        cal_id = parent.external_calendar_id
        if ev.is_cancelled or ev.deleted_at is not None:
            await api.delete_event(cal_id, iid)
            await calendar.mark_pushed(
                db, ev, provider=mapping.PROVIDER, calendar_id=cal_id, external_id=iid
            )
        else:
            item = await api.patch_event(cal_id, iid, mapping.to_google(ev, title), None)
            await calendar.mark_pushed(
                db,
                ev,
                provider=mapping.PROVIDER,
                calendar_id=cal_id,
                external_id=item["id"],
                etag=item.get("etag"),
                updated=mapping.updated_of(item),
            )
        stats.pushed += 1
        return

    target = _target(ev, integ)
    if target is None:
        await calendar.mark_pushed(db, ev, state=None)
        return
    cal_id = target
    if ev.deleted_at is not None:
        if ev.external_id:
            await api.delete_event(cal_id, ev.external_id)
            stats.deleted += 1
        await calendar.mark_pushed(db, ev)
        return
    body = mapping.to_google(ev, title)
    if ev.external_id:
        try:
            item = await api.patch_event(cal_id, ev.external_id, body, ev.external_etag)
        except PreconditionFailed:
            stats.conflicts += 1
            remote = await api.get_event(cal_id, ev.external_id)
            remote_updated = mapping.updated_of(remote) if remote else None
            if (
                remote is not None
                and remote_updated is not None
                and remote_updated >= ev.updated_at
            ):
                # Theirs is newer: take it.
                await calendar.apply_external(
                    db, user.id, user.timezone, mapping.to_external(remote, cal_id, ev.timezone)
                )
                return
            item = await api.patch_event(cal_id, ev.external_id, body, None)
    else:
        item = await api.insert_event(cal_id, body)
    await calendar.mark_pushed(
        db,
        ev,
        provider=mapping.PROVIDER,
        calendar_id=cal_id,
        external_id=item["id"],
        etag=item.get("etag"),
        updated=mapping.updated_of(item),
    )
    stats.pushed += 1


async def pull_calendar(
    db: AsyncSession, user: users.User, link: CalendarLink, api: CalendarApi, stats: Stats
) -> None:
    token = link.sync_token
    full = token is None
    items: list[dict[str, Any]] = []
    page: str | None = None
    while True:
        try:
            res = await api.list_events(
                link.calendar_id,
                sync_token=token,
                time_min=None if token else (utcnow() - INITIAL_WINDOW).isoformat(),
                page_token=page,
            )
        except SyncTokenExpired:
            token, full, items, page = None, True, [], None
            continue
        items.extend(res.get("items", []))
        page = res.get("nextPageToken")
        if not page:
            link.sync_token = res.get("nextSyncToken")
            break

    # Series and single events before occurrences, which need their series.
    items.sort(key=lambda i: bool(i.get("recurringEventId")))
    seen: set[str] = set()
    for item in items:
        ext = mapping.to_external(item, link.calendar_id, user.timezone)
        seen.add(ext.external_id)
        outcome = await calendar.apply_external(db, user.id, user.timezone, ext)
        if outcome in ("created", "updated", "conflict_remote"):
            stats.pulled += 1
        if outcome == "deleted":
            stats.deleted += 1
        if outcome.startswith("conflict"):
            stats.conflicts += 1
        if outcome == "skipped":
            stats.skipped += 1

    if full:
        # After a full read, a local copy Google no longer has was deleted there.
        for row in await calendar.calendar_rows(db, user.id, mapping.PROVIDER, link.calendar_id):
            if (
                row.recurrence_parent_id is None
                and row.external_id not in seen
                and row.sync_state != "pending"
            ):
                await calendar.apply_external(
                    db,
                    user.id,
                    user.timezone,
                    calendar.ExternalEvent(
                        provider=mapping.PROVIDER,
                        calendar_id=link.calendar_id,
                        external_id=row.external_id or "",
                        etag=None,
                        updated=None,
                        cancelled=True,
                    ),
                )
                stats.deleted += 1
    link.last_synced_at = utcnow()


async def sync(
    db: AsyncSession,
    user: users.User,
    integ: Integration,
    links: list[CalendarLink],
    api: CalendarApi,
) -> Stats:
    stats = Stats()
    await push(db, user, integ, api, stats)
    for link in links:
        try:
            await pull_calendar(db, user, link, api, stats)
        except Revoked:
            raise
        except GoogleError as exc:
            stats.errors.append(f"pull {link.summary}: {exc}")
    return stats
