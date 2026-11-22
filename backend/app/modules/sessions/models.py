import uuid
from datetime import datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import SessionStatus, Source
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin, pg_enum


class FocusMode(StrEnum):
    pomodoro = "pomodoro"
    countdown = "countdown"
    stopwatch = "stopwatch"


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
        # One running timer per user.
        sa.Index(
            "uq_work_sessions_one_active",
            "user_id",
            unique=True,
            postgresql_where=sa.text("status = 'in_progress'"),
        ),
        sa.CheckConstraint("focus_rating BETWEEN 1 AND 10", name="focus_rating_range"),
        sa.CheckConstraint("difficulty BETWEEN 1 AND 5", name="difficulty_range"),
        sa.CheckConstraint("productivity BETWEEN 1 AND 5", name="productivity_range"),
        sa.CheckConstraint("distractions >= 0", name="distractions_non_negative"),
        sa.CheckConstraint("paused_seconds >= 0", name="paused_non_negative"),
        sa.CheckConstraint(
            "target_minutes IS NULL OR target_minutes > 0", name="target_minutes_positive"
        ),
        # With a task, the topic comes from the task; it is never stored twice.
        sa.CheckConstraint("task_id IS NULL OR topic_id IS NULL", name="topic_or_task"),
    )

    task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="CASCADE"), index=True
    )
    # Ad-hoc study without a task (Phase 3).
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("topics.id", ondelete="SET NULL"), index=True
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

    # --- focus timer (Phase 3). The clock is derived from these, so it survives reloads:
    # focused = (end or now) - actual_start_at - paused_seconds - (now - paused_at if paused)
    mode: Mapped[FocusMode | None] = mapped_column(
        sa.Enum(
            FocusMode,
            name="focus_mode",
            native_enum=False,
            create_constraint=True,
            length=20,
            values_callable=lambda e: [m.value for m in e],
        )
    )
    target_minutes: Mapped[int | None] = mapped_column(sa.Integer)
    paused_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    paused_seconds: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    # Pomodoro: when the current work round started, and how many rounds are done (a pause
    # in pomodoro mode is the break between rounds).
    interval_started_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    cycles: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False, server_default="0")
    # --- reflection, recorded when a session is stopped
    focus_rating: Mapped[int | None] = mapped_column(sa.SmallInteger)
    distractions: Mapped[int | None] = mapped_column(sa.SmallInteger)
    distraction_notes: Mapped[str | None] = mapped_column(sa.Text)
    difficulty: Mapped[int | None] = mapped_column(sa.SmallInteger)
    productivity: Mapped[int | None] = mapped_column(sa.SmallInteger)
    work_done: Mapped[str | None] = mapped_column(sa.Text)
