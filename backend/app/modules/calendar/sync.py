"""Marking local changes for calendar integrations (P6.2, ADR 0025).

Any insert or update of a calendar row through the ORM marks it `sync_state = 'pending'`,
whatever code path made the change (event edits, drag and drop, the planner's work blocks).
An integration pushes pending rows and marks them synced. While an integration itself
writes (pulling changes in, recording a push), it wraps the work in `sync_writes(db)` so
its own writes aren't marked as new local changes, which would echo them back forever.

The calendar module knows nothing about any provider: "pending" only means "changed here".
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import object_session

from app.modules.calendar.models import CalendarEvent

_KEY = "calendar_sync_writes"


@contextmanager
def sync_writes(db: AsyncSession) -> Iterator[None]:
    info = db.sync_session.info
    depth = info.get(_KEY, 0)
    info[_KEY] = depth + 1
    try:
        yield
    finally:
        info[_KEY] = depth


def _mark(_mapper: Any, _connection: Any, target: CalendarEvent) -> None:
    session = object_session(target)
    if session is not None and session.info.get(_KEY):
        return
    target.sync_state = "pending"


event.listen(CalendarEvent, "before_insert", _mark)
event.listen(CalendarEvent, "before_update", _mark)
