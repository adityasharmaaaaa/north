import uuid
from datetime import datetime, time
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import AvailabilityPurpose, Theme
from app.shared.models import CIText, IdMixin, TimestampMixin, UserOwnedMixin, pg_enum


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(CIText(), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(sa.Text, nullable=False)
    display_name: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="")
    timezone: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="Asia/Kolkata")
    last_login_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class UserSettings(TimestampMixin, Base):
    __tablename__ = "user_settings"
    __table_args__ = (
        sa.CheckConstraint("week_starts_on BETWEEN 0 AND 6", name="week_starts_on_range"),
        sa.CheckConstraint("default_task_minutes > 0", name="default_task_minutes_positive"),
        sa.CheckConstraint(
            "desired_retention BETWEEN 0.7 AND 0.97", name="desired_retention_range"
        ),
        sa.CheckConstraint(
            "cardinality(revision_intervals) BETWEEN 1 AND 12", name="revision_intervals_size"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    theme: Mapped[Theme] = mapped_column(
        pg_enum(Theme, "theme"), nullable=False, server_default=Theme.system.value
    )
    # 0 = Monday … 6 = Sunday (ISO weekday - 1), the same convention as availability_windows.
    week_starts_on: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False, server_default="0")
    default_task_minutes: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, server_default="30"
    )
    # Scheduler preferences: stored in Phase 1, used by the Phase 2 scheduler.
    daily_work_limit_minutes: Mapped[int | None] = mapped_column(sa.Integer)
    weekly_work_limit_minutes: Mapped[int | None] = mapped_column(sa.Integer)
    min_break_minutes: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="10")
    buffer_minutes: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="5")
    dashboard_layout: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Deep work (Phase 3)
    daily_focus_target_minutes: Mapped[int | None] = mapped_column(sa.Integer)
    weekly_focus_target_minutes: Mapped[int | None] = mapped_column(sa.Integer)
    pomodoro_work_minutes: Mapped[int] = mapped_column(
        sa.SmallInteger, nullable=False, server_default="25"
    )
    pomodoro_short_break_minutes: Mapped[int] = mapped_column(
        sa.SmallInteger, nullable=False, server_default="5"
    )
    pomodoro_long_break_minutes: Mapped[int] = mapped_column(
        sa.SmallInteger, nullable=False, server_default="15"
    )
    pomodoro_long_break_every: Mapped[int] = mapped_column(
        sa.SmallInteger, nullable=False, server_default="4"
    )
    # Spaced repetition (Phase 3): topic revision ladder in days, and FSRS target recall.
    revision_intervals: Mapped[list[int]] = mapped_column(
        ARRAY(sa.SmallInteger), nullable=False, server_default="{1,3,7,14,30,60}"
    )
    desired_retention: Mapped[float] = mapped_column(sa.Float, nullable=False, server_default="0.9")
    # Fitness targets (P4.3), edited through /fitness/targets. None means no target.
    weekly_workout_target: Mapped[int | None] = mapped_column(sa.SmallInteger)
    weekly_run_km_target: Mapped[float | None] = mapped_column(sa.Numeric(5, 1, asdecimal=False))
    daily_kcal_target: Mapped[int | None] = mapped_column(sa.Integer)
    daily_protein_g_target: Mapped[int | None] = mapped_column(sa.SmallInteger)
    daily_water_ml_target: Mapped[int | None] = mapped_column(sa.Integer)
    # Workouts per week (against weekly_workout_target) count toward this goal's health.
    workout_goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("goals.id", ondelete="SET NULL")
    )


class AvailabilityWindow(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    __tablename__ = "availability_windows"
    __table_args__ = (
        sa.CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_range"),
        sa.CheckConstraint("end_time > start_time", name="end_after_start"),
    )

    weekday: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False)
    start_time: Mapped[time] = mapped_column(sa.Time, nullable=False)
    end_time: Mapped[time] = mapped_column(sa.Time, nullable=False)
    purpose: Mapped[AvailabilityPurpose] = mapped_column(
        pg_enum(AvailabilityPurpose, "availability_purpose"),
        nullable=False,
        server_default=AvailabilityPurpose.general.value,
    )


class Area(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    __tablename__ = "areas"
    __table_args__ = (
        sa.Index("uq_areas_user_lower_name", "user_id", sa.text("lower(name)"), unique=True),
    )

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    color: Mapped[str | None] = mapped_column(sa.Text)
    icon: Mapped[str | None] = mapped_column(sa.Text)
    sort_order: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    archived_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class Tag(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    __tablename__ = "tags"
    __table_args__ = (
        sa.Index("uq_tags_user_lower_name", "user_id", sa.text("lower(name)"), unique=True),
    )

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    color: Mapped[str | None] = mapped_column(sa.Text)
