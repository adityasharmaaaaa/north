import uuid
from datetime import date

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin


class JournalEntry(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """One reflection per local day (SPEC §16). The journal owns mood and energy (Phase 4
    decision 4); the day's tasks, focus and habits are read from their own tables."""

    __tablename__ = "journal_entries"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "day", name="uq_journal_entries_user_day"),
        sa.CheckConstraint("mood IS NULL OR mood BETWEEN 1 AND 5", name="mood_range"),
        sa.CheckConstraint("energy IS NULL OR energy BETWEEN 1 AND 5", name="energy_range"),
    )

    day: Mapped[date] = mapped_column(sa.Date, nullable=False)
    accomplished: Mapped[str | None] = mapped_column(sa.Text)
    learned: Mapped[str | None] = mapped_column(sa.Text)
    challenges: Mapped[str | None] = mapped_column(sa.Text)
    grateful: Mapped[str | None] = mapped_column(sa.Text)
    thoughts: Mapped[str | None] = mapped_column(sa.Text)
    mood: Mapped[int | None] = mapped_column(sa.SmallInteger)
    energy: Mapped[int | None] = mapped_column(sa.SmallInteger)


class JournalPriority(Base):
    """One of up to three tasks picked as the next day's priorities. They are real tasks
    (Phase 4 decision 4), so finishing one shows everywhere."""

    __tablename__ = "journal_priorities"
    __table_args__ = (sa.CheckConstraint("position BETWEEN 0 AND 2", name="position_range"),)

    entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("journal_entries.id", ondelete="CASCADE"),
        primary_key=True,
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("tasks.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    position: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False)
