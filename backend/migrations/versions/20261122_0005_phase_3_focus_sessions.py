"""phase 3: focus timer and reflection on work sessions; focus settings

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SESSIONS = "work_sessions"
SETTINGS = "user_settings"
CHECKS = {
    "focus_rating_range": "focus_rating BETWEEN 1 AND 10",
    "difficulty_range": "difficulty BETWEEN 1 AND 5",
    "productivity_range": "productivity BETWEEN 1 AND 5",
    "distractions_non_negative": "distractions >= 0",
    "paused_non_negative": "paused_seconds >= 0",
    "target_minutes_positive": "target_minutes IS NULL OR target_minutes > 0",
}
SESSION_COLUMNS = [
    "mode",
    "target_minutes",
    "paused_at",
    "paused_seconds",
    "interval_started_at",
    "cycles",
    "focus_rating",
    "distractions",
    "distraction_notes",
    "difficulty",
    "productivity",
    "work_done",
]
SETTINGS_COLUMNS = [
    "daily_focus_target_minutes",
    "weekly_focus_target_minutes",
    "pomodoro_work_minutes",
    "pomodoro_short_break_minutes",
    "pomodoro_long_break_minutes",
    "pomodoro_long_break_every",
]


def upgrade() -> None:
    small = sa.SmallInteger()
    op.add_column(SETTINGS, sa.Column("daily_focus_target_minutes", sa.Integer()))
    op.add_column(SETTINGS, sa.Column("weekly_focus_target_minutes", sa.Integer()))
    for name, default in (
        ("pomodoro_work_minutes", "25"),
        ("pomodoro_short_break_minutes", "5"),
        ("pomodoro_long_break_minutes", "15"),
        ("pomodoro_long_break_every", "4"),
    ):
        op.add_column(SETTINGS, sa.Column(name, small, server_default=default, nullable=False))

    op.add_column(SESSIONS, sa.Column("mode", sa.String(20)))
    op.create_check_constraint(
        op.f("ck_work_sessions_focus_mode"),
        SESSIONS,
        "mode IN ('pomodoro', 'countdown', 'stopwatch')",
    )
    op.add_column(SESSIONS, sa.Column("target_minutes", sa.Integer()))
    op.add_column(SESSIONS, sa.Column("paused_at", sa.DateTime(timezone=True)))
    op.add_column(
        SESSIONS, sa.Column("paused_seconds", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(SESSIONS, sa.Column("interval_started_at", sa.DateTime(timezone=True)))
    op.add_column(SESSIONS, sa.Column("cycles", small, server_default="0", nullable=False))
    op.add_column(SESSIONS, sa.Column("focus_rating", small))
    op.add_column(SESSIONS, sa.Column("distractions", small))
    op.add_column(SESSIONS, sa.Column("distraction_notes", sa.Text()))
    op.add_column(SESSIONS, sa.Column("difficulty", small))
    op.add_column(SESSIONS, sa.Column("productivity", small))
    op.add_column(SESSIONS, sa.Column("work_done", sa.Text()))
    for name, condition in CHECKS.items():
        op.create_check_constraint(op.f(f"ck_work_sessions_{name}"), SESSIONS, condition)
    op.create_index(
        "uq_work_sessions_one_active",
        SESSIONS,
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'in_progress'"),
    )


def downgrade() -> None:
    op.drop_index("uq_work_sessions_one_active", table_name=SESSIONS)
    # Dropping a column drops the CHECK constraints that use it.
    for name in reversed(SESSION_COLUMNS):
        op.drop_column(SESSIONS, name)
    for name in reversed(SETTINGS_COLUMNS):
        op.drop_column(SETTINGS, name)
