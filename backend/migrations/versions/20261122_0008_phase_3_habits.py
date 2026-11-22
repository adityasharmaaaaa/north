"""phase 3: habits and per-day habit logs

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "habits",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("area_id", sa.UUID(), nullable=True),
        sa.Column("goal_id", sa.UUID(), nullable=True),
        sa.Column(
            "schedule",
            sa.Enum(
                "daily",
                "weekly",
                "weekdays",
                name="habit_schedule",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="daily",
            nullable=False,
        ),
        sa.Column("times_per_week", sa.SmallInteger(), nullable=True),
        sa.Column("weekdays", postgresql.ARRAY(sa.SmallInteger()), nullable=True),
        sa.Column("target_count", sa.SmallInteger(), server_default="1", nullable=False),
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
        sa.CheckConstraint(
            "(schedule = 'weekdays') = (weekdays IS NOT NULL)",
            name=op.f("ck_habits_weekdays_iff_weekdays"),
        ),
        sa.CheckConstraint(
            "(schedule = 'weekly') = (times_per_week IS NOT NULL)",
            name=op.f("ck_habits_times_per_week_iff_weekly"),
        ),
        sa.CheckConstraint(
            "target_count BETWEEN 1 AND 100", name=op.f("ck_habits_target_count_range")
        ),
        sa.CheckConstraint(
            "times_per_week IS NULL OR times_per_week BETWEEN 1 AND 7",
            name=op.f("ck_habits_times_per_week_range"),
        ),
        sa.CheckConstraint(
            "weekdays IS NULL OR (cardinality(weekdays) > 0 "
            "AND weekdays <@ ARRAY[0,1,2,3,4,5,6]::smallint[])",
            name=op.f("ck_habits_weekdays_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["area_id"], ["areas.id"], name=op.f("fk_habits_area_id_areas"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["goal_id"], ["goals.id"], name=op.f("fk_habits_goal_id_goals"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_habits_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_habits")),
    )
    op.create_index(op.f("ix_habits_goal_id"), "habits", ["goal_id"], unique=False)
    op.create_index(op.f("ix_habits_user_id"), "habits", ["user_id"], unique=False)
    op.create_index(
        "uq_habits_user_lower_name",
        "habits",
        ["user_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_table(
        "habit_logs",
        sa.Column("habit_id", sa.UUID(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("count", sa.SmallInteger(), nullable=False),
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
        sa.CheckConstraint("count BETWEEN 1 AND 1000", name=op.f("ck_habit_logs_count_range")),
        sa.ForeignKeyConstraint(
            ["habit_id"],
            ["habits.id"],
            name=op.f("fk_habit_logs_habit_id_habits"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_habit_logs_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_habit_logs")),
        sa.UniqueConstraint("habit_id", "day", name="uq_habit_logs_habit_day"),
    )
    op.create_index(op.f("ix_habit_logs_user_id"), "habit_logs", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_habit_logs_user_id"), table_name="habit_logs")
    op.drop_table("habit_logs")
    op.drop_index("uq_habits_user_lower_name", table_name="habits")
    op.drop_index(op.f("ix_habits_user_id"), table_name="habits")
    op.drop_index(op.f("ix_habits_goal_id"), table_name="habits")
    op.drop_table("habits")
