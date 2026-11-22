import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import SessionStatus, Source
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin, pg_enum


class WorkSession(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """One attempt to work on a task. Planned time lives on the linked calendar event
    (1:1, `calendar_event_id` UNIQUE); actual time lives here (invariant 2)."""

    __tablename__ = "work_sessions"
    __table_args__ = (
        sa.CheckConstraint(
            "status NOT IN ('completed', 'partial') OR actual_minutes IS NOT NULL",
            name="done_has_minutes",
        ),
        sa.CheckConstraint(
            "status <> 'planned' OR (actual_start_at IS NULL AND actual_end_at IS NULL"
            " AND actual_minutes IS NULL)",
            name="planned_has_no_actuals",
        ),
        sa.CheckConstraint(
            "actual_minutes IS NULL OR actual_minutes >= 0", name="minutes_non_negative"
        ),
        sa.CheckConstraint(
            "actual_start_at IS NULL OR actual_end_at IS NULL OR actual_end_at >= actual_start_at",
            name="actual_end_after_start",
        ),
        sa.Index("ix_work_sessions_user_actual_start", "user_id", "actual_start_at"),
    )

    task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="CASCADE"), index=True
    )
    calendar_event_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("calendar_events.id", ondelete="SET NULL"),
        unique=True,
    )
    status: Mapped[SessionStatus] = mapped_column(
        pg_enum(SessionStatus, "session_status"),
        nullable=False,
        server_default=SessionStatus.planned.value,
    )
    actual_start_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    actual_end_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    actual_minutes: Mapped[int | None] = mapped_column(sa.Integer)
    notes: Mapped[str | None] = mapped_column(sa.Text)
    source: Mapped[Source] = mapped_column(
        pg_enum(Source, "source"), nullable=False, server_default=Source.user.value
    )
