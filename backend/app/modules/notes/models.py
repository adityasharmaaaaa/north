import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import NoteKind
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin, str_enum

# Title weighs more than the body in search ranking. Both calls name the config, so the
# expression is immutable and can back a stored generated column.
SEARCH_EXPR = (
    "setweight(to_tsvector('english', coalesce(title, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(body, '')), 'B')"
)


class NoteFolder(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """A folder tree via `parent_id`. Deleting a folder moves its notes and subfolders up
    to its parent (service), so nothing is lost."""

    __tablename__ = "note_folders"

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("note_folders.id", ondelete="CASCADE"), index=True
    )


class Note(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """A markdown note. Titles are unique per user (case-insensitive) because `[[Title]]`
    links resolve by title."""

    __tablename__ = "notes"
    __table_args__ = (
        sa.Index("uq_notes_user_lower_title", "user_id", sa.text("lower(title)"), unique=True),
        sa.Index("ix_notes_search", "search", postgresql_using="gin"),
    )

    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    body: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="")
    kind: Mapped[NoteKind] = mapped_column(
        str_enum(NoteKind, "note_kind"), nullable=False, server_default=NoteKind.quick.value
    )
    url: Mapped[str | None] = mapped_column(sa.Text)
    folder_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("note_folders.id", ondelete="SET NULL"), index=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="SET NULL"), index=True
    )
    pinned: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.false())
    archived_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    search: Mapped[str] = mapped_column(
        TSVECTOR, sa.Computed(SEARCH_EXPR, persisted=True), nullable=False, deferred=True
    )


class NoteTag(Base):
    __tablename__ = "note_tags"

    note_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("tags.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )


class NoteLink(Base):
    """A `[[Title]]` in a note's body, parsed on save. The target is resolved by title on
    read, so a link to a note that doesn't exist yet starts working once it is created,
    and backlinks of a note are the links whose title matches it."""

    __tablename__ = "note_links"
    __table_args__ = (sa.Index("ix_note_links_target", sa.text("lower(target_title)")),)

    from_note_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True
    )
    target_title: Mapped[str] = mapped_column(sa.Text, primary_key=True)
