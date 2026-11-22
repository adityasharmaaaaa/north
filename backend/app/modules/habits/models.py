import uuid
from datetime import date, datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin


class HabitSchedule(StrEnum):
    daily = "daily"  # every day
    weekly = "weekly"  # any `times_per_week` days of each Mon-Sun week
    weekdays = "weekdays"  # on the listed weekdays only


class Habit(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """A tick-box routine (decision 3: never a calendar block). Streaks and adherence are
    computed from `habit_logs`, never stored."""

    __tablename__ = "habits"
    __table_args__ = (
        sa.Index("uq_habits_user_lower_name", "user_id", sa.text("lower(name)"), unique=True),
        sa.CheckConstraint("target_count BETWEEN 1 AND 100", name="target_count_range"),
        sa.CheckConstraint(
            "(schedule = 'weekly') = (times_per_week IS NOT NULL)", name="times_per_week_iff_weekly"
        ),
        sa.CheckConstraint(
            "times_per_week IS NULL OR times_per_week BETWEEN 1 AND 7", name="times_per_week_range"
        ),
        sa.CheckConstraint(
            "(schedule = 'weekdays') = (weekdays IS NOT NULL)", name="weekdays_iff_weekdays"
        ),
        sa.CheckConstraint(
            "weekdays IS NULL OR (cardinality(weekdays) > 0 "
            "AND weekdays <@ ARRAY[0,1,2,3,4,5,6]::smallint[])",
            name="weekdays_valid",
        ),
    )

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    description: Mapped[str | None] = mapped_column(sa.Text)
    area_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("areas.id", ondelete="SET NULL")
    )
    # Adherence of this habit counts toward the goal's health.
    goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("goals.id", ondelete="SET NULL"), index=True
    )
    schedule: Mapped[HabitSchedule] = mapped_column(
        sa.Enum(
            HabitSchedule,
            name="habit_schedule",
            native_enum=False,
            create_constraint=True,
            length=20,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        server_default=HabitSchedule.daily.value,
    )
    times_per_week: Mapped[int | None] = mapped_column(sa.SmallInteger)
    # Python weekday numbers: 0 = Monday ... 6 = Sunday.
    weekdays: Mapped[list[int] | None] = mapped_column(ARRAY(sa.SmallInteger))
    target_count: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False, server_default="1")
    position: Mapped[str] = mapped_column(sa.Text(collation="C"), nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class HabitLog(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """How many times a habit was done on a local day. A count of 0 is no row."""

    __tablename__ = "habit_logs"
    __table_args__ = (
        sa.UniqueConstraint("habit_id", "day", name="uq_habit_logs_habit_day"),
        sa.CheckConstraint("count BETWEEN 1 AND 1000", name="count_range"),
    )

    habit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("habits.id", ondelete="CASCADE"), nullable=False
    )
    day: Mapped[date] = mapped_column(sa.Date, nullable=False)
    count: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False)
