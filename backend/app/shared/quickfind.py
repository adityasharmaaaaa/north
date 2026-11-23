"""Title search for the command palette (P6.4), shared by the modules that answer it.

Each module ranks its own titles with `score`: an exact match beats a prefix, a prefix beats
a word that starts with the text, which beats the text anywhere. Case-insensitive."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import sqlalchemy as sa


@dataclass(frozen=True)
class Found:
    kind: str
    id: uuid.UUID
    title: str
    subtitle: str | None
    href: str
    score: int
    updated_at: datetime


def escape(q: str) -> str:
    return q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def matches(column: Any, q: str) -> sa.ColumnElement[bool]:
    return column.ilike(f"%{escape(q)}%")  # type: ignore[no-any-return]


def score(column: Any, q: str) -> sa.ColumnElement[int]:
    low, text = sa.func.lower(column), q.lower()
    pattern = escape(text)
    return sa.case(
        (low == text, 4),
        (low.like(f"{pattern}%"), 3),
        (low.like(f"% {pattern}%"), 2),
        else_=1,
    )
