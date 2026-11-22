"""phase 3: learning OS core (subjects, topics, prerequisites, resources; topic on tasks
and ad-hoc sessions)

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "subjects",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "color",
            sa.Enum(
                "amber",
                "sage",
                "clay",
                "slate",
                "plum",
                "teal",
                name="subject_color",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="amber",
            nullable=False,
        ),
        sa.Column("area_id", sa.UUID(), nullable=True),
        sa.Column("goal_id", sa.UUID(), nullable=True),
        sa.Column("position", sa.Text(collation="C"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["area_id"], ["areas.id"], name=op.f("fk_subjects_area_id_areas"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["goal_id"], ["goals.id"], name=op.f("fk_subjects_goal_id_goals"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_subjects_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subjects")),
    )
    op.create_index(op.f("ix_subjects_goal_id"), "subjects", ["goal_id"], unique=False)
    op.create_index(op.f("ix_subjects_user_id"), "subjects", ["user_id"], unique=False)
    op.create_index(
        "uq_subjects_user_lower_name",
        "subjects",
        ["user_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_table(
        "topics",
        sa.Column("subject_id", sa.UUID(), nullable=False),
        sa.Column("parent_topic_id", sa.UUID(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "not_started",
                "learning",
                "completed",
                name="topic_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="not_started",
            nullable=False,
        ),
        sa.Column("confidence", sa.SmallInteger(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("position", sa.Text(collation="C"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
            "(status = 'completed') = (completed_at IS NOT NULL)",
            name=op.f("ck_topics_completed_at_matches"),
        ),
        sa.CheckConstraint(
            "confidence IS NULL OR confidence BETWEEN 1 AND 5",
            name=op.f("ck_topics_confidence_range"),
        ),
        sa.CheckConstraint("parent_topic_id <> id", name=op.f("ck_topics_not_own_parent")),
        sa.ForeignKeyConstraint(
            ["parent_topic_id", "subject_id"],
            ["topics.id", "topics.subject_id"],
            name="fk_topics_parent_same_subject",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["subject_id"],
            ["subjects.id"],
            name=op.f("fk_topics_subject_id_subjects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_topics_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_topics")),
        sa.UniqueConstraint("id", "subject_id", name="uq_topics_id_subject_id"),
    )
    op.create_index(op.f("ix_topics_parent_topic_id"), "topics", ["parent_topic_id"], unique=False)
    op.create_index(
        "ix_topics_subject_parent_position",
        "topics",
        ["subject_id", "parent_topic_id", "position"],
        unique=False,
    )
    op.create_index(op.f("ix_topics_user_id"), "topics", ["user_id"], unique=False)
    op.create_table(
        "learning_resources",
        sa.Column("subject_id", sa.UUID(), nullable=False),
        sa.Column("topic_id", sa.UUID(), nullable=True),
        sa.Column(
            "kind",
            sa.Enum(
                "book",
                "course",
                "video",
                "article",
                "problem_set",
                "other",
                name="resource_kind",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "not_started",
                "in_progress",
                "completed",
                name="resource_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="not_started",
            nullable=False,
        ),
        sa.Column("progress", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("problems_solved", sa.Integer(), server_default="0", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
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
            "problems_solved >= 0", name=op.f("ck_learning_resources_problems_non_negative")
        ),
        sa.CheckConstraint(
            "progress BETWEEN 0 AND 100", name=op.f("ck_learning_resources_progress_range")
        ),
        sa.ForeignKeyConstraint(
            ["subject_id"],
            ["subjects.id"],
            name=op.f("fk_learning_resources_subject_id_subjects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["topic_id", "subject_id"],
            ["topics.id", "topics.subject_id"],
            name="fk_learning_resources_topic_same_subject",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_learning_resources_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_learning_resources")),
    )
    op.create_index(
        op.f("ix_learning_resources_subject_id"), "learning_resources", ["subject_id"], unique=False
    )
    op.create_index(
        op.f("ix_learning_resources_topic_id"), "learning_resources", ["topic_id"], unique=False
    )
    op.create_index(
        op.f("ix_learning_resources_user_id"), "learning_resources", ["user_id"], unique=False
    )
    op.create_table(
        "topic_prerequisites",
        sa.Column("topic_id", sa.UUID(), nullable=False),
        sa.Column("prerequisite_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "topic_id <> prerequisite_id", name=op.f("ck_topic_prerequisites_not_self")
        ),
        sa.ForeignKeyConstraint(
            ["prerequisite_id"],
            ["topics.id"],
            name=op.f("fk_topic_prerequisites_prerequisite_id_topics"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["topic_id"],
            ["topics.id"],
            name=op.f("fk_topic_prerequisites_topic_id_topics"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("topic_id", "prerequisite_id", name=op.f("pk_topic_prerequisites")),
    )
    op.create_index(
        op.f("ix_topic_prerequisites_prerequisite_id"),
        "topic_prerequisites",
        ["prerequisite_id"],
        unique=False,
    )
    op.add_column("tasks", sa.Column("topic_id", sa.UUID(), nullable=True))
    op.create_index(op.f("ix_tasks_topic_id"), "tasks", ["topic_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_tasks_topic_id_topics"),
        "tasks",
        "topics",
        ["topic_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column("work_sessions", sa.Column("topic_id", sa.UUID(), nullable=True))
    op.create_index(op.f("ix_work_sessions_topic_id"), "work_sessions", ["topic_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_work_sessions_topic_id_topics"),
        "work_sessions",
        "topics",
        ["topic_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        op.f("ck_work_sessions_topic_or_task"),
        "work_sessions",
        "task_id IS NULL OR topic_id IS NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_work_sessions_topic_id_topics"), "work_sessions", type_="foreignkey"
    )
    op.drop_index(op.f("ix_work_sessions_topic_id"), table_name="work_sessions")
    op.drop_column("work_sessions", "topic_id")
    op.drop_constraint(op.f("fk_tasks_topic_id_topics"), "tasks", type_="foreignkey")
    op.drop_index(op.f("ix_tasks_topic_id"), table_name="tasks")
    op.drop_column("tasks", "topic_id")
    op.drop_index(op.f("ix_topic_prerequisites_prerequisite_id"), table_name="topic_prerequisites")
    op.drop_table("topic_prerequisites")
    op.drop_index(op.f("ix_learning_resources_user_id"), table_name="learning_resources")
    op.drop_index(op.f("ix_learning_resources_topic_id"), table_name="learning_resources")
    op.drop_index(op.f("ix_learning_resources_subject_id"), table_name="learning_resources")
    op.drop_table("learning_resources")
    op.drop_index(op.f("ix_topics_user_id"), table_name="topics")
    op.drop_index("ix_topics_subject_parent_position", table_name="topics")
    op.drop_index(op.f("ix_topics_parent_topic_id"), table_name="topics")
    op.drop_table("topics")
    op.drop_index("uq_subjects_user_lower_name", table_name="subjects")
    op.drop_index(op.f("ix_subjects_user_id"), table_name="subjects")
    op.drop_index(op.f("ix_subjects_goal_id"), table_name="subjects")
    op.drop_table("subjects")
