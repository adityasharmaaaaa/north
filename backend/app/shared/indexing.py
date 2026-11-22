"""The knowledge index hook (P5.2, the ADR 0001 pattern).

Notes and the journal sit below `knowledge` and beside each other, so they can't import it
(or each other). They describe what they saved as an `IndexSource` and call `changed` or
`removed`; the knowledge module registers the listeners at startup. With nothing registered
(scripts, some tests) the calls do nothing."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession


class SourceKind(StrEnum):
    note = "note"
    document = "document"
    journal = "journal"


@dataclass(frozen=True)
class IndexSource:
    kind: SourceKind
    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    # Markdown, or (page number, text) pairs for a PDF.
    text: str = ""
    pages: list[tuple[int, str]] = field(default_factory=list)
    day: date | None = None
    # An archived note leaves the index until it is restored.
    active: bool = True


Changed = Callable[[AsyncSession, IndexSource], Awaitable[None]]
Removed = Callable[[AsyncSession, uuid.UUID, SourceKind, uuid.UUID], Awaitable[None]]


@dataclass
class IndexHooks:
    changed: Changed | None = None
    removed: Removed | None = None


hooks = IndexHooks()


async def changed(db: AsyncSession, source: IndexSource) -> None:
    if hooks.changed is not None:
        await hooks.changed(db, source)


async def removed(
    db: AsyncSession, user_id: uuid.UUID, kind: SourceKind, source_id: uuid.UUID
) -> None:
    if hooks.removed is not None:
        await hooks.removed(db, user_id, kind, source_id)
