"""Fitness and health (P4.3). Everything is typed in by hand. Personal records, pace,
volume and weekly mileage are computed from these rows and never stored."""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin, str_enum


class ExerciseKind(StrEnum):
    strength = "strength"  # reps x weight
    bodyweight = "bodyweight"  # reps, optional added weight
    cardio = "cardio"  # time (and distance) inside a workout, e.g. rowing


class MuscleGroup(StrEnum):
    chest = "chest"
    back = "back"
    shoulders = "shoulders"
    arms = "arms"
    legs = "legs"
    core = "core"
    full_body = "full_body"
    cardio = "cardio"


class Exercise(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """The user's exercise library. A starter library is added the first time it is read."""

    __tablename__ = "exercises"
    __table_args__ = (
        sa.Index("uq_exercises_user_lower_name", "user_id", sa.text("lower(name)"), unique=True),
    )

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    muscle_group: Mapped[MuscleGroup] = mapped_column(
        str_enum(MuscleGroup, "muscle_group"), nullable=False
    )
    kind: Mapped[ExerciseKind] = mapped_column(
        str_enum(ExerciseKind, "exercise_kind"), nullable=False
    )
    archived_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class WorkoutRoutine(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    __tablename__ = "workout_routines"
    __table_args__ = (
        sa.Index(
            "uq_workout_routines_user_lower_name", "user_id", sa.text("lower(name)"), unique=True
        ),
    )

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    notes: Mapped[str | None] = mapped_column(sa.Text)
    archived_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class RoutineExercise(IdMixin, Base):
    """One exercise of a routine with its targets. Replaced as a whole list on save."""

    __tablename__ = "routine_exercises"
    __table_args__ = (
        sa.CheckConstraint("target_sets BETWEEN 1 AND 20", name="target_sets_range"),
        sa.CheckConstraint(
            "target_reps IS NULL OR target_reps BETWEEN 1 AND 1000", name="target_reps_range"
        ),
        sa.CheckConstraint(
            "target_weight_kg IS NULL OR target_weight_kg >= 0", name="target_weight_nonneg"
        ),
    )

    routine_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("workout_routines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    exercise_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("exercises.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False)
    target_sets: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False, server_default="3")
    target_reps: Mapped[int | None] = mapped_column(sa.SmallInteger)
    target_weight_kg: Mapped[float | None] = mapped_column(sa.Numeric(6, 2, asdecimal=False))


class Workout(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """A training session. Its local day is the day it started in the user's timezone."""

    __tablename__ = "workouts"
    __table_args__ = (
        sa.CheckConstraint("ended_at IS NULL OR ended_at >= started_at", name="ends_after_start"),
        sa.Index("ix_workouts_user_started", "user_id", "started_at"),
    )

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    routine_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("workout_routines.id", ondelete="SET NULL")
    )
    started_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(sa.Text)


class WorkoutSet(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    __tablename__ = "workout_sets"
    __table_args__ = (
        sa.CheckConstraint("reps IS NULL OR reps BETWEEN 0 AND 1000", name="reps_range"),
        sa.CheckConstraint("weight_kg IS NULL OR weight_kg >= 0", name="weight_nonneg"),
        sa.CheckConstraint("rpe IS NULL OR rpe BETWEEN 1 AND 10", name="rpe_range"),
        sa.CheckConstraint("duration_s IS NULL OR duration_s > 0", name="duration_positive"),
        sa.CheckConstraint("reps IS NOT NULL OR duration_s IS NOT NULL", name="reps_or_duration"),
        sa.Index("ix_workout_sets_user_exercise", "user_id", "exercise_id"),
    )

    workout_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("workouts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # RESTRICT: an exercise with history is archived, never deleted.
    exercise_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("exercises.id", ondelete="RESTRICT"), nullable=False
    )
    position: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    reps: Mapped[int | None] = mapped_column(sa.SmallInteger)
    weight_kg: Mapped[float | None] = mapped_column(sa.Numeric(6, 2, asdecimal=False))
    rpe: Mapped[float | None] = mapped_column(sa.Numeric(3, 1, asdecimal=False))
    duration_s: Mapped[int | None] = mapped_column(sa.Integer)


class Run(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    __tablename__ = "runs"
    __table_args__ = (
        sa.CheckConstraint("distance_m > 0", name="distance_positive"),
        sa.CheckConstraint("duration_s > 0", name="duration_positive"),
        sa.Index("ix_runs_user_day", "user_id", "day"),
    )

    day: Mapped[date] = mapped_column(sa.Date, nullable=False)
    distance_m: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    duration_s: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    notes: Mapped[str | None] = mapped_column(sa.Text)


class _Macros:
    kcal: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    protein_g: Mapped[float] = mapped_column(
        sa.Numeric(6, 1, asdecimal=False), nullable=False, server_default="0"
    )
    carbs_g: Mapped[float] = mapped_column(
        sa.Numeric(6, 1, asdecimal=False), nullable=False, server_default="0"
    )
    fat_g: Mapped[float] = mapped_column(
        sa.Numeric(6, 1, asdecimal=False), nullable=False, server_default="0"
    )


def _macro_check() -> sa.CheckConstraint:
    return sa.CheckConstraint(
        "kcal >= 0 AND protein_g >= 0 AND carbs_g >= 0 AND fat_g >= 0", name="macros_nonneg"
    )


class Meal(_Macros, IdMixin, UserOwnedMixin, TimestampMixin, Base):
    __tablename__ = "meals"
    __table_args__ = (
        _macro_check(),
        sa.Index("ix_meals_user_eaten", "user_id", "eaten_at"),
    )

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    eaten_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)


class SavedMeal(_Macros, IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """A meal to log again with one tap."""

    __tablename__ = "saved_meals"
    __table_args__ = (
        _macro_check(),
        sa.Index("uq_saved_meals_user_lower_name", "user_id", sa.text("lower(name)"), unique=True),
    )

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)


class WaterLog(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """Water drunk on a local day. Set absolutely (like habit logs); 0 is no row."""

    __tablename__ = "water_logs"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "day", name="uq_water_logs_user_day"),
        sa.CheckConstraint("ml BETWEEN 1 AND 20000", name="ml_range"),
    )

    day: Mapped[date] = mapped_column(sa.Date, nullable=False)
    ml: Mapped[int] = mapped_column(sa.Integer, nullable=False)


class BodyMetric(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """The daily body log: weight, sleep, measurements (cm by name) and recovery notes.
    Mood and energy belong to the journal (Phase 4 decision 4)."""

    __tablename__ = "body_metrics"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "day", name="uq_body_metrics_user_day"),
        sa.CheckConstraint(
            "weight_kg IS NULL OR weight_kg BETWEEN 20 AND 400", name="weight_range"
        ),
        sa.CheckConstraint(
            "sleep_minutes IS NULL OR sleep_minutes BETWEEN 0 AND 1440", name="sleep_range"
        ),
    )

    day: Mapped[date] = mapped_column(sa.Date, nullable=False)
    weight_kg: Mapped[float | None] = mapped_column(sa.Numeric(5, 2, asdecimal=False))
    sleep_minutes: Mapped[int | None] = mapped_column(sa.SmallInteger)
    measurements: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    recovery_notes: Mapped[str | None] = mapped_column(sa.Text)
