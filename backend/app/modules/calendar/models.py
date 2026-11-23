import uuid
from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import EventKind, EventSource, Flexibility
from app.shared.models import IdMixin, SoftDeleteMixin, TimestampMixin, UserOwnedMixin, pg_enum


class CalendarEvent(IdMixin, UserOwnedMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A block of time. `work_block` rows belong to exactly one work session and carry no
    title of their own (invariant 1); `event` rows are everything else.

    A recurring series is one row with `recurrence_rule`. An exception (a moved, edited or
    cancelled occurrence) is a row with `recurrence_parent_id` + `original_start_at`.
    All-day events use the date columns with an exclusive `end_date`."""

    __tablename__ = "calendar_events"
    __table_args__ = (
        sa.CheckConstraint(
            "(all_day AND start_date IS NOT NULL AND end_date IS NOT NULL"
            " AND start_at IS NULL AND end_at IS NULL)"
            " OR (NOT all_day AND start_at IS NOT NULL AND end_at IS NOT NULL"
            " AND start_date IS NULL AND end_date IS NULL)",
            name="one_time_representation",
        ),
        sa.CheckConstraint(
            "(all_day AND end_date > start_date) OR (NOT all_day AND end_at > start_at)",
            name="end_after_start",
        ),
        sa.CheckConstraint(
            "kind <> 'work_block' OR (title IS NULL AND recurrence_rule IS NULL"
            " AND recurrence_parent_id IS NULL AND NOT all_day)",
            name="work_block_shape",
        ),
        sa.CheckConstraint("kind <> 'event' OR title IS NOT NULL", name="event_has_title"),
        sa.CheckConstraint(
            "(recurrence_parent_id IS NULL) = (original_start_at IS NULL)",
            name="exception_keys",
        ),
        sa.CheckConstraint(
            "recurrence_parent_id IS NULL OR recurrence_rule IS NULL",
            name="exception_not_series",
        ),
        sa.UniqueConstraint(
            "recurrence_parent_id",
            "original_start_at",
            name="uq_calendar_events_exception",
        ),
        sa.Index("ix_calendar_events_user_start", "user_id", "start_at"),
        sa.Index(
            "ix_calendar_events_user_recurring",
            "user_id",
            sa.text("(recurrence_rule IS NOT NULL)"),
        ),
        # One local row per live external event (integrations, P6.2).
        sa.Index(
            "uq_calendar_events_external",
            "user_id",
            "external_provider",
            "external_calendar_id",
            "external_id",
            unique=True,
            postgresql_where=sa.text("external_id IS NOT NULL AND deleted_at IS NULL"),
        ),
        sa.Index(
            "ix_calendar_events_sync_pending",
            "user_id",
            postgresql_where=sa.text("sync_state = 'pending'"),
        ),
    )

    kind: Mapped[EventKind] = mapped_column(
        pg_enum(EventKind, "event_kind"), nullable=False, server_default=EventKind.event.value
    )
    title: Mapped[str | None] = mapped_column(sa.Text)
    description: Mapped[str | None] = mapped_column(sa.Text)
    location: Mapped[str | None] = mapped_column(sa.Text)
    area_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("areas.id", ondelete="SET NULL")
    )
    color: Mapped[str | None] = mapped_column(sa.Text)
    flexibility: Mapped[Flexibility] = mapped_column(
        pg_enum(Flexibility, "flexibility"),
        nullable=False,
        server_default=Flexibility.fixed.value,
    )
    busy: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default="true")
    all_day: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default="false")
    start_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    end_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    start_date: Mapped[date | None] = mapped_column(sa.Date)
    end_date: Mapped[date | None] = mapped_column(sa.Date)
    timezone: Mapped[str] = mapped_column(sa.Text, nullable=False)
    recurrence_rule: Mapped[str | None] = mapped_column(sa.Text)
    # End of the series' last occurrence (NULL = unbounded). Denormalized for range queries.
    recurrence_until: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    recurrence_parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("calendar_events.id", ondelete="CASCADE"), index=True
    )
    original_start_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    is_cancelled: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default="false")
    source: Mapped[EventSource] = mapped_column(
        pg_enum(EventSource, "event_source"),
        nullable=False,
        server_default=EventSource.user.value,
    )
    # A synced copy elsewhere (P6.2). The local row stays the source of truth for the app;
    # the integration keeps both sides in step (calendar/sync.py, ADR 0025).
    external_provider: Mapped[str | None] = mapped_column(sa.String(20))
    external_calendar_id: Mapped[str | None] = mapped_column(sa.Text)
    external_id: Mapped[str | None] = mapped_column(sa.Text)
    external_etag: Mapped[str | None] = mapped_column(sa.Text)
    external_updated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    # pending: changed here since the last push; synced; NULL: never relevant.
    sync_state: Mapped[str | None] = mapped_column(sa.String(12))
