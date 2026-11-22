import uuid
from datetime import date, datetime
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


# --- spaced repetition (P3.3) ----------------------------------------------------------


class CardSource(StrEnum):
    user = "user"
    ai = "ai"


class CardState(StrEnum):
    """FSRS card states (the `fsrs` package's `State`, by name)."""

    learning = "learning"
    review = "review"
    relearning = "relearning"


class ReviewCard(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """A prompt/answer card on a topic, scheduled by FSRS (see `learning.srs`)."""

    __tablename__ = "review_cards"
    __table_args__ = (
        sa.CheckConstraint("reps >= 0 AND lapses >= 0", name="counts_non_negative"),
        sa.Index("ix_review_cards_user_due", "user_id", "due"),
    )

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("topics.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    prompt: Mapped[str] = mapped_column(sa.Text, nullable=False)
    answer: Mapped[str] = mapped_column(sa.Text, nullable=False)
    source: Mapped[CardSource] = mapped_column(
        _str_enum(CardSource, "card_source"), nullable=False, server_default=CardSource.user.value
    )
    # FSRS state
    state: Mapped[CardState] = mapped_column(
        _str_enum(CardState, "card_state"), nullable=False, server_default=CardState.learning.value
    )
    step: Mapped[int | None] = mapped_column(sa.SmallInteger, server_default="0")
    stability: Mapped[float | None] = mapped_column(sa.Float)
    difficulty: Mapped[float | None] = mapped_column(sa.Float)
    due: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    last_review_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    # Counted here because FSRS does not track them; "weak concepts" use the lapse rate.
    reps: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    lapses: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")


class CardReview(IdMixin, UserOwnedMixin, Base):
    """One rating of a card: the review log (retention analytics in P3.5)."""

    __tablename__ = "card_reviews"
    __table_args__ = (sa.CheckConstraint("rating BETWEEN 1 AND 4", name="rating_range"),)

    card_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("review_cards.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    rating: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False)
    reviewed_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    # Days since the previous review (NULL for the first one).
    elapsed_days: Mapped[float | None] = mapped_column(sa.Float)
    state_before: Mapped[CardState] = mapped_column(
        _str_enum(CardState, "card_state"), nullable=False
    )
    next_due: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)


class TopicRevision(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """One rung of a completed topic's revision ladder (`user_settings.revision_intervals`).
    At most one open revision per topic; when it falls due it becomes a "Revise" task."""

    __tablename__ = "topic_revisions"
    __table_args__ = (
        sa.CheckConstraint("recall IS NULL OR recall BETWEEN 1 AND 5", name="recall_range"),
        sa.CheckConstraint("(done_at IS NULL) = (recall IS NULL)", name="done_has_recall"),
        sa.CheckConstraint("step >= 0 AND interval_days > 0", name="step_interval_valid"),
        sa.Index(
            "uq_topic_revisions_open_per_topic",
            "topic_id",
            unique=True,
            postgresql_where=sa.text("done_at IS NULL"),
        ),
        sa.Index("ix_topic_revisions_user_due", "user_id", "due_on"),
    )

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("topics.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    step: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False)
    interval_days: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    due_on: Mapped[date] = mapped_column(sa.Date, nullable=False)
    done_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    recall: Mapped[int | None] = mapped_column(sa.SmallInteger)
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="SET NULL"), index=True
    )
