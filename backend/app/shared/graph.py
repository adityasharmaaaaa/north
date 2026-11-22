"""Cycle detection with a recursive CTE, for parent chains and dependency edges."""

import uuid

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession


async def reaches(
    db: AsyncSession,
    *,
    table: str,
    from_col: str,
    to_col: str,
    start: uuid.UUID,
    target: uuid.UUID,
) -> bool:
    """True when `target` is reachable from `start` by following from_col -> to_col edges.

    Identifiers come from code, never from user input.
    """
    query = sa.text(
        f"""
        WITH RECURSIVE reach(id) AS (
            SELECT CAST(:start AS uuid)
            UNION
            SELECT e.{to_col} FROM {table} e JOIN reach r ON e.{from_col} = r.id
            WHERE e.{to_col} IS NOT NULL
        )
        SELECT EXISTS (SELECT 1 FROM reach WHERE id = CAST(:target AS uuid))
        """
    )
    return bool(await db.scalar(query, {"start": start, "target": target}))
