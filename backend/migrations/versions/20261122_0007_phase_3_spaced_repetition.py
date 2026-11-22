"""phase 3: spaced repetition (review cards + FSRS log, topic revision ladder, revision
settings)

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "review_cards",
        sa.Column("topic_id", sa.UUID(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column(
            "source",
            sa.Enum(
                "user",
                "ai",
                name="card_source",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="user",
            nullable=False,
        ),
        sa.Column(
            "state",
            sa.Enum(
                "learning",
                "review",
                "relearning",
                name="card_state",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="learning",
            nullable=False,
        ),
        sa.Column("step", sa.SmallInteger(), server_default="0", nullable=True),
        sa.Column("stability", sa.Float(), nullable=True),
        sa.Column("difficulty", sa.Float(), nullable=True),
        sa.Column("due", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_review_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reps", sa.Integer(), server_default="0", nullable=False),
        sa.Column("lapses", sa.Integer(), server_default="0", nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "reps >= 0 AND lapses >= 0", name=op.f("ck_review_cards_counts_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["topic_id"],
            ["topics.id"],
            name=op.f("fk_review_cards_topic_id_topics"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_review_cards_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_cards")),
    )
    op.create_index(op.f("ix_review_cards_topic_id"), "review_cards", ["topic_id"], unique=False)
    op.create_index("ix_review_cards_user_due", "review_cards", ["user_id", "due"], unique=False)
    op.create_index(op.f("ix_review_cards_user_id"), "review_cards", ["user_id"], unique=False)
    op.create_table(
        "card_reviews",
        sa.Column("card_id", sa.UUID(), nullable=False),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("elapsed_days", sa.Float(), nullable=True),
        sa.Column(
            "state_before",
            sa.Enum(
                "learning",
                "review",
                "relearning",
                name="card_state",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("next_due", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.CheckConstraint("rating BETWEEN 1 AND 4", name=op.f("ck_card_reviews_rating_range")),
        sa.ForeignKeyConstraint(
            ["card_id"],
            ["review_cards.id"],
            name=op.f("fk_card_reviews_card_id_review_cards"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_card_reviews_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_card_reviews")),
    )
    op.create_index(op.f("ix_card_reviews_card_id"), "card_reviews", ["card_id"], unique=False)
    op.create_index(op.f("ix_card_reviews_user_id"), "card_reviews", ["user_id"], unique=False)
    op.create_table(
        "topic_revisions",
        sa.Column("topic_id", sa.UUID(), nullable=False),
        sa.Column("step", sa.SmallInteger(), nullable=False),
        sa.Column("interval_days", sa.Integer(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recall", sa.SmallInteger(), nullable=True),
        sa.Column("task_id", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(done_at IS NULL) = (recall IS NULL)", name=op.f("ck_topic_revisions_done_has_recall")
        ),
        sa.CheckConstraint(
            "recall IS NULL OR recall BETWEEN 1 AND 5", name=op.f("ck_topic_revisions_recall_range")
        ),
        sa.CheckConstraint(
            "step >= 0 AND interval_days > 0", name=op.f("ck_topic_revisions_step_interval_valid")
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.id"],
            name=op.f("fk_topic_revisions_task_id_tasks"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["topic_id"],
            ["topics.id"],
            name=op.f("fk_topic_revisions_topic_id_topics"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_topic_revisions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_topic_revisions")),
    )
    op.create_index(
        op.f("ix_topic_revisions_task_id"), "topic_revisions", ["task_id"], unique=False
    )
    op.create_index(
        op.f("ix_topic_revisions_topic_id"), "topic_revisions", ["topic_id"], unique=False
    )
    op.create_index(
        "ix_topic_revisions_user_due", "topic_revisions", ["user_id", "due_on"], unique=False
    )
    op.create_index(
        op.f("ix_topic_revisions_user_id"), "topic_revisions", ["user_id"], unique=False
    )
    op.create_index(
        "uq_topic_revisions_open_per_topic",
        "topic_revisions",
        ["topic_id"],
        unique=True,
        postgresql_where=sa.text("done_at IS NULL"),
    )
    op.add_column(
        "user_settings",
        sa.Column(
            "revision_intervals",
            postgresql.ARRAY(sa.SmallInteger()),
            server_default="{1,3,7,14,30,60}",
            nullable=False,
        ),
    )
    op.add_column(
        "user_settings",
        sa.Column("desired_retention", sa.Float(), server_default="0.9", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_user_settings_desired_retention_range"),
        "user_settings",
        "desired_retention BETWEEN 0.7 AND 0.97",
    )
    op.create_check_constraint(
        op.f("ck_user_settings_revision_intervals_size"),
        "user_settings",
        "cardinality(revision_intervals) BETWEEN 1 AND 12",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_user_settings_revision_intervals_size"), "user_settings", type_="check"
    )
    op.drop_constraint(
        op.f("ck_user_settings_desired_retention_range"), "user_settings", type_="check"
    )
    op.drop_column("user_settings", "desired_retention")
    op.drop_column("user_settings", "revision_intervals")
    op.drop_index(
        "uq_topic_revisions_open_per_topic",
        table_name="topic_revisions",
        postgresql_where=sa.text("done_at IS NULL"),
    )
    op.drop_index(op.f("ix_topic_revisions_user_id"), table_name="topic_revisions")
    op.drop_index("ix_topic_revisions_user_due", table_name="topic_revisions")
    op.drop_index(op.f("ix_topic_revisions_topic_id"), table_name="topic_revisions")
    op.drop_index(op.f("ix_topic_revisions_task_id"), table_name="topic_revisions")
    op.drop_table("topic_revisions")
    op.drop_index(op.f("ix_card_reviews_user_id"), table_name="card_reviews")
    op.drop_index(op.f("ix_card_reviews_card_id"), table_name="card_reviews")
    op.drop_table("card_reviews")
    op.drop_index(op.f("ix_review_cards_user_id"), table_name="review_cards")
    op.drop_index("ix_review_cards_user_due", table_name="review_cards")
    op.drop_index(op.f("ix_review_cards_topic_id"), table_name="review_cards")
    op.drop_table("review_cards")
