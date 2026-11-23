import uuid
from typing import Literal

from pydantic import BaseModel


class SearchItem(BaseModel):
    kind: Literal["task", "goal", "project", "note", "topic", "habit"]
    id: uuid.UUID
    title: str
    subtitle: str | None
    href: str


class SearchOut(BaseModel):
    query: str
    items: list[SearchItem]
