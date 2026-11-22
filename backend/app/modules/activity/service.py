"""Audit log. Every create/update/delete on goals, milestones, tasks, events and sessions
records a row here, tagged with its actor."""

import enum
import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.activity.models import ActivityLog
from app.shared.enums import ActivityAction, Actor
from app.shared.schemas import decode_cursor, encode_cursor


def jsonable(value: Any) -> Any:
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, (uuid.UUID, Decimal)):
        return str(value)
    if isinstance(value, (list, tuple, set)):
        return [jsonable(v) for v in value]
    return value


def diff(obj: Any, patch: dict[str, Any]) -> dict[str, list[Any]]:
    """field -> [old, new] for every field in `patch` whose value differs from `obj`."""
    changes: dict[str, list[Any]] = {}
    for field, new in patch.items():
        old = getattr(obj, field, None)
        if old != new:
            changes[field] = [jsonable(old), jsonable(new)]
    return changes


def snapshot(obj: Any, fields: list[str]) -> dict[str, list[Any]]:
    return {f: [None, jsonable(getattr(obj, f, None))] for f in fields}


async def record(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    action: ActivityAction,
    actor: Actor = Actor.user,
    changes: dict[str, Any] | None = None,
) -> None:
    db.add(
        ActivityLog(
            user_id=user_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            actor=actor,
            changes=changes or None,
        )
    )


async def list_activity(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    entity_type: str | None,
    entity_id: uuid.UUID | None,
    cursor: str | None,
    limit: int,
) -> tuple[list[ActivityLog], str | None]:
    stmt = sa.select(ActivityLog).where(ActivityLog.user_id == user_id)
    if entity_type:
        stmt = stmt.where(ActivityLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(ActivityLog.entity_id == entity_id)
    before = decode_cursor(cursor).get("before")
    if before is not None:
        stmt = stmt.where(ActivityLog.id < int(before))
    rows = list((await db.scalars(stmt.order_by(ActivityLog.id.desc()).limit(limit + 1))).all())
    if len(rows) > limit:
        rows = rows[:limit]
        return rows, encode_cursor({"before": rows[-1].id})
    return rows, None
