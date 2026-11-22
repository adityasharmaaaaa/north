import uuid
from datetime import date, datetime
from enum import StrEnum

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.indexing import SourceKind
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin, str_enum

# Both embedders produce vectors of this size (bge-small-en-v1.5 is 384-dimensional).
DIMENSIONS = 384


class DocumentKind(StrEnum):
    pdf = "pdf"
    text = "text"
    markdown = "markdown"


class DocumentStatus(StrEnum):
    pending = "pending"
    indexed = "indexed"
    failed = "failed"


class Document(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """An uploaded PDF or text file. The bytes live on disk under DATA_DIR (Phase 5
    decision 2); the row keeps the extracted text so the index can be rebuilt without
    re-reading the file. A document may hang off a note, a topic or a project."""

    __tablename__ = "documents"
    __table_args__ = (sa.UniqueConstraint("user_id", "sha256", name="uq_documents_user_sha256"),)

    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    filename: Mapped[str] = mapped_column(sa.Text, nullable=False)
    kind: Mapped[DocumentKind] = mapped_column(str_enum(DocumentKind, "document_kind"))
    mime_type: Mapped[str] = mapped_column(sa.String(100), nullable=False)
    byte_size: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    storage_path: Mapped[str] = mapped_column(sa.Text, nullable=False)
    # Pages joined by form feeds (\f), so page numbers survive in the stored text.
    text: Mapped[str | None] = mapped_column(sa.Text, deferred=True)
    page_count: Mapped[int | None] = mapped_column(sa.Integer)
    status: Mapped[DocumentStatus] = mapped_column(
        str_enum(DocumentStatus, "document_status"),
        nullable=False,
        server_default=DocumentStatus.pending.value,
    )
    error: Mapped[str | None] = mapped_column(sa.Text)
    note_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("notes.id", ondelete="SET NULL"), index=True
    )
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("topics.id", ondelete="SET NULL"), index=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="SET NULL"), index=True
    )


CHUNK_SEARCH_EXPR = (
    "setweight(to_tsvector('english', coalesce(title, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(heading, '')), 'B') || "
    "setweight(to_tsvector('english', content), 'C')"
)


class Embedding(IdMixin, UserOwnedMixin, Base):
    """One chunk of a note, document or journal entry with its vector and a full-text
    vector. Derived data: every row is rebuilt from its source, so nothing here exists only
    here (the title and day are copies for display). `source_id` points into the source's
    own table, so there is no foreign key; removal goes through the index hooks."""

    __tablename__ = "embeddings"
    __table_args__ = (
        sa.UniqueConstraint(
            "user_id", "source_kind", "source_id", "chunk_index", name="uq_embeddings_chunk"
        ),
        sa.Index("ix_embeddings_source", "source_kind", "source_id"),
        sa.Index("ix_embeddings_search", "search", postgresql_using="gin"),
        sa.Index(
            "ix_embeddings_vector",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    source_kind: Mapped[SourceKind] = mapped_column(str_enum(SourceKind, "source_kind"))
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    chunk_index: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    heading: Mapped[str | None] = mapped_column(sa.Text)
    page: Mapped[int | None] = mapped_column(sa.Integer)
    day: Mapped[date | None] = mapped_column(sa.Date)
    content: Mapped[str] = mapped_column(sa.Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(DIMENSIONS), nullable=False)
    model: Mapped[str] = mapped_column(sa.String(80), nullable=False)
    search: Mapped[str] = mapped_column(
        TSVECTOR, sa.Computed(CHUNK_SEARCH_EXPR, persisted=True), nullable=False, deferred=True
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
