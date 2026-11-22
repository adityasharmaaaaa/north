import uuid
from datetime import datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin


class TopicStatus(StrEnum):
    not_started = "not_started"
    learning = "learning"
    completed = "completed"


class ResourceKind(StrEnum):
    book = "book"
    course = "course"
    video = "video"
    article = "article"
    problem_set = "problem_set"
    other = "other"


class ResourceStatus(StrEnum):
    not_started = "not_started"
    in_progress = "in_progress"
    completed = "completed"


class SubjectColor(StrEnum):
    """Palette keys; the frontend maps each to a theme token."""

    amber = "amber"
    sage = "sage"
    clay = "clay"
    slate = "slate"
    plum = "plum"
    teal = "teal"


def _str_enum(enum_cls: type[StrEnum], name: str) -> sa.Enum:
    # VARCHAR + CHECK rather than a native enum, so adding a value needs no type migration.
    return sa.Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda e: [m.value for m in e],
    )


class Subject(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    __tablename__ = "subjects"
    __table_args__ = (
        sa.Index("uq_subjects_user_lower_name", "user_id", sa.text("lower(name)"), unique=True),
    )

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    description: Mapped[str | None] = mapped_column(sa.Text)
    color: Mapped[SubjectColor] = mapped_column(
        _str_enum(SubjectColor, "subject_color"),
        nullable=False,
        server_default=SubjectColor.amber.value,
    )
    area_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("areas.id", ondelete="SET NULL")
    )
    # The goal this subject serves; GoalPilot drafts for it can create topic-linked tasks.
    goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("goals.id", ondelete="SET NULL"), index=True
    )
    position: Mapped[str] = mapped_column(sa.Text(collation="C"), nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class Topic(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    __tablename__ = "topics"
    __table_args__ = (
        sa.UniqueConstraint("id", "subject_id", name="uq_topics_id_subject_id"),
        # A subtopic lives in its parent's subject.
        sa.ForeignKeyConstraint(
            ["parent_topic_id", "subject_id"],
            ["topics.id", "topics.subject_id"],
            name="fk_topics_parent_same_subject",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("parent_topic_id <> id", name="not_own_parent"),
        sa.CheckConstraint(
            "confidence IS NULL OR confidence BETWEEN 1 AND 5", name="confidence_range"
        ),
        sa.CheckConstraint(
            "(status = 'completed') = (completed_at IS NOT NULL)", name="completed_at_matches"
        ),
        sa.Index("ix_topics_subject_parent_position", "subject_id", "parent_topic_id", "position"),
    )

    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False
    )
    parent_topic_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    status: Mapped[TopicStatus] = mapped_column(
        _str_enum(TopicStatus, "topic_status"),
        nullable=False,
        server_default=TopicStatus.not_started.value,
    )
    confidence: Mapped[int | None] = mapped_column(sa.SmallInteger)
    notes: Mapped[str | None] = mapped_column(sa.Text)
    position: Mapped[str] = mapped_column(sa.Text(collation="C"), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class TopicPrerequisite(Base):
    """`topic_id` needs `prerequisite_id` first. A DAG (cycles are rejected); edges may
    cross subjects."""

    __tablename__ = "topic_prerequisites"
    __table_args__ = (sa.CheckConstraint("topic_id <> prerequisite_id", name="not_self"),)

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("topics.id", ondelete="CASCADE"), primary_key=True
    )
    prerequisite_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("topics.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


class LearningResource(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """A book, course, video … for a subject, optionally for one of its topics."""

    __tablename__ = "learning_resources"
    __table_args__ = (
        sa.ForeignKeyConstraint(
            ["topic_id", "subject_id"],
            ["topics.id", "topics.subject_id"],
            name="fk_learning_resources_topic_same_subject",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("progress BETWEEN 0 AND 100", name="progress_range"),
        sa.CheckConstraint("problems_solved >= 0", name="problems_non_negative"),
    )

    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    topic_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    kind: Mapped[ResourceKind] = mapped_column(
        _str_enum(ResourceKind, "resource_kind"), nullable=False
    )
    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    url: Mapped[str | None] = mapped_column(sa.Text)
    status: Mapped[ResourceStatus] = mapped_column(
        _str_enum(ResourceStatus, "resource_status"),
        nullable=False,
        server_default=ResourceStatus.not_started.value,
    )
    progress: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False, server_default="0")
    problems_solved: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    notes: Mapped[str | None] = mapped_column(sa.Text)
