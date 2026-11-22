import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.modules.knowledge.models import DocumentKind, DocumentStatus
from app.shared.indexing import SourceKind

# Highlight markers in snippets, the same as the notes search uses.
MARK_START = "⟪"
MARK_STOP = "⟫"

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    filename: str
    kind: DocumentKind
    mime_type: str
    byte_size: int
    page_count: int | None
    status: DocumentStatus
    error: str | None
    note_id: uuid.UUID | None
    topic_id: uuid.UUID | None
    project_id: uuid.UUID | None
    chunk_count: int = 0
    created_at: datetime
    updated_at: datetime


class DocumentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title | None = None
    note_id: uuid.UUID | None = None
    topic_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None


class SearchMode(StrEnum):
    hybrid = "hybrid"
    semantic = "semantic"
    keyword = "keyword"


class SearchHit(BaseModel):
    """The best-matching chunk of one source."""

    source_kind: SourceKind
    source_id: uuid.UUID
    title: str
    heading: str | None
    snippet: str
    page: int | None
    day: date | None
    score: float
    # Present when the source matched by meaning (vector similarity, 0..1).
    similarity: float | None


class SearchResults(BaseModel):
    query: str
    mode: SearchMode
    hits: list[SearchHit]


class IndexStats(BaseModel):
    sources: int
    chunks: int
    embedded: int
    skipped: int
    removed: int
