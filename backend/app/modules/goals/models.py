import uuid
from datetime import date, datetime
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import (
    GoalHorizon,
    GoalStatus,
    MilestoneStatus,
    Priority,
    ProgressMode,
    Source,
)
from app.shared.models import (
    IdMixin,
    SoftDeleteMixin,
    TimestampMixin,
    UserOwnedMixin,
    pg_enum,
)


class Goal(IdMixin, UserOwnedMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "goals"
    __table_args__ = (
        sa.CheckConstraint("parent_goal_id <> id", name="not_own_parent"),
        sa.CheckConstraint(
            "progress_mode <> 'metric' OR (metric_start IS NOT NULL AND metric_target IS NOT NULL"
            " AND metric_target <> metric_start)",
            name="metric_fields_required",
        ),
        sa.CheckConstraint(
            "manual_progress IS NULL OR (manual_progress >= 0 AND manual_progress <= 1)",
            name="manual_progress_range",
        ),
        sa.CheckConstraint(
            "target_date IS NULL OR target_date >= start_date", name="target_after_start"
        ),
        sa.Index("ix_goals_user_status", "user_id", "status"),
    )

    parent_goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("goals.id", ondelete="SET NULL"), index=True
    )
    area_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("areas.id", ondelete="SET NULL")
    )
    # The project this goal belongs to (Phase 4); its milestones are the project's.
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    description: Mapped[str | None] = mapped_column(sa.Text)
    completion_criteria: Mapped[str | None] = mapped_column(sa.Text)
    horizon: Mapped[GoalHorizon] = mapped_column(
        pg_enum(GoalHorizon, "goal_horizon"), nullable=False
    )
    status: Mapped[GoalStatus] = mapped_column(
        pg_enum(GoalStatus, "goal_status"), nullable=False, server_default=GoalStatus.active.value
    )
    priority: Mapped[Priority] = mapped_column(
        pg_enum(Priority, "priority"), nullable=False, server_default=Priority.medium.value
    )
    start_date: Mapped[date] = mapped_column(sa.Date, nullable=False)
    target_date: Mapped[date | None] = mapped_column(sa.Date)
    progress_mode: Mapped[ProgressMode] = mapped_column(
        pg_enum(ProgressMode, "progress_mode"),
        nullable=False,
        server_default=ProgressMode.tasks.value,
    )
    manual_progress: Mapped[Decimal | None] = mapped_column(sa.Numeric(5, 4))
    metric_unit: Mapped[str | None] = mapped_column(sa.Text)
    metric_start: Mapped[Decimal | None] = mapped_column(sa.Numeric)
    metric_target: Mapped[Decimal | None] = mapped_column(sa.Numeric)
    metric_current: Mapped[Decimal | None] = mapped_column(sa.Numeric)
    source: Mapped[Source] = mapped_column(
        pg_enum(Source, "source"), nullable=False, server_default=Source.user.value
    )
    completed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class GoalDependency(Base):
    __tablename__ = "goal_dependencies"
    __table_args__ = (sa.CheckConstraint("goal_id <> depends_on_goal_id", name="not_self"),)

    goal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("goals.id", ondelete="CASCADE"), primary_key=True
    )
    depends_on_goal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("goals.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


class Milestone(IdMixin, UserOwnedMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "milestones"
    __table_args__ = (sa.UniqueConstraint("id", "goal_id", name="uq_milestones_id_goal_id"),)

    goal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("goals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    description: Mapped[str | None] = mapped_column(sa.Text)
    completion_criteria: Mapped[str | None] = mapped_column(sa.Text)
    sort_order: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    target_date: Mapped[date | None] = mapped_column(sa.Date)
    status: Mapped[MilestoneStatus] = mapped_column(
        pg_enum(MilestoneStatus, "milestone_status"),
        nullable=False,
        server_default=MilestoneStatus.pending.value,
    )
    source: Mapped[Source] = mapped_column(
        pg_enum(Source, "source"), nullable=False, server_default=Source.user.value
    )
    completed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
