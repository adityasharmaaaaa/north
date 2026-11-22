import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import Energy, Priority, Source, TaskKind, TaskStatus
from app.shared.models import (
    IdMixin,
    SoftDeleteMixin,
    TimestampMixin,
    UserOwnedMixin,
    pg_enum,
    str_enum,
)


class Task(IdMixin, UserOwnedMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "tasks"
    __table_args__ = (
        # Invariant 4: a task's milestone must belong to the task's goal. MATCH SIMPLE skips
        # the FK when goal_id is NULL, so the check below closes that gap.
        sa.ForeignKeyConstraint(
            ["milestone_id", "goal_id"],
            ["milestones.id", "milestones.goal_id"],
            name="fk_tasks_milestone_goal",
        ),
        sa.CheckConstraint(
            "milestone_id IS NULL OR goal_id IS NOT NULL", name="milestone_needs_goal"
        ),
        sa.CheckConstraint(
            "(status = 'completed') = (completed_at IS NOT NULL)", name="completed_at_matches"
        ),
        sa.CheckConstraint("parent_task_id <> id", name="not_own_parent"),
        sa.CheckConstraint(
            "difficulty IS NULL OR difficulty BETWEEN 1 AND 5", name="difficulty_range"
        ),
        sa.CheckConstraint(
            "estimated_minutes IS NULL OR estimated_minutes > 0", name="estimate_positive"
        ),
        sa.Index("ix_tasks_user_status_sort", "user_id", "status", "sort_key"),
        sa.Index("ix_tasks_user_due", "user_id", "due_at"),
    )

    goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("goals.id", ondelete="SET NULL"), index=True
    )
    milestone_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    parent_task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="CASCADE"), index=True
    )
    area_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("areas.id", ondelete="SET NULL")
    )
    # Study work: the Learning OS topic this task is for (Phase 3).
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("topics.id", ondelete="SET NULL"), index=True
    )
    # The project this task (or bug) belongs to (Phase 4).
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="SET NULL"), index=True
    )
    kind: Mapped[TaskKind] = mapped_column(
        str_enum(TaskKind, "task_kind"), nullable=False, server_default=TaskKind.task.value
    )
    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    description: Mapped[str | None] = mapped_column(sa.Text)
    status: Mapped[TaskStatus] = mapped_column(
        pg_enum(TaskStatus, "task_status"), nullable=False, server_default=TaskStatus.todo.value
    )
    priority: Mapped[Priority] = mapped_column(
        pg_enum(Priority, "priority"), nullable=False, server_default=Priority.medium.value
    )
    blocked_reason: Mapped[str | None] = mapped_column(sa.Text)
    due_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    due_all_day: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default="false")
    estimated_minutes: Mapped[int | None] = mapped_column(sa.Integer)
    difficulty: Mapped[int | None] = mapped_column(sa.SmallInteger)
    energy: Mapped[Energy | None] = mapped_column(pg_enum(Energy, "energy"))
    sort_key: Mapped[str] = mapped_column(sa.Text(collation="C"), nullable=False)
    recurrence_rule: Mapped[str | None] = mapped_column(sa.Text)
    recurrence_parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="SET NULL"), index=True
    )
    source: Mapped[Source] = mapped_column(
        pg_enum(Source, "source"), nullable=False, server_default=Source.user.value
    )
    completed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class TaskDependency(Base):
    __tablename__ = "task_dependencies"
    __table_args__ = (sa.CheckConstraint("task_id <> depends_on_task_id", name="not_self"),)

    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True
    )
    depends_on_task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("tasks.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


class TaskTag(Base):
    __tablename__ = "task_tags"

    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("tags.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
