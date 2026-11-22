"""phase 1 baseline

Revision ID: 0001
Revises:
Create Date: 2026-11-20 07:43:40.066553
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENUMS: dict[str, tuple[str, ...]] = {
    "activity_action": (
        "created",
        "updated",
        "status_changed",
        "deleted",
        "restored",
    ),
    "actor": (
        "user",
        "ai",
        "system",
    ),
    "availability_purpose": (
        "deep_work",
        "study",
        "general",
    ),
    "theme": (
        "system",
        "light",
        "dark",
    ),
    "event_kind": (
        "event",
        "work_block",
    ),
    "flexibility": (
        "fixed",
        "flexible",
    ),
    "event_source": (
        "user",
        "goalpilot",
        "import",
    ),
    "goal_horizon": (
        "life",
        "annual",
        "quarterly",
        "monthly",
        "weekly",
        "daily",
    ),
    "goal_status": (
        "draft",
        "active",
        "paused",
        "completed",
        "abandoned",
    ),
    "priority": (
        "critical",
        "high",
        "medium",
        "low",
    ),
    "progress_mode": (
        "tasks",
        "manual",
        "metric",
    ),
    "source": (
        "user",
        "ai",
        "import",
    ),
    "milestone_status": (
        "pending",
        "in_progress",
        "completed",
        "skipped",
    ),
    "task_status": (
        "backlog",
        "todo",
        "in_progress",
        "blocked",
        "completed",
        "archived",
    ),
    "energy": (
        "low",
        "medium",
        "high",
    ),
    "session_status": (
        "planned",
        "in_progress",
        "completed",
        "partial",
        "missed",
        "skipped",
    ),
}


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    for name, values in ENUMS.items():
        postgresql.ENUM(*values, name=name).create(op.get_bind(), checkfirst=True)
    op.create_table(
        "users",
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), server_default="", nullable=False),
        sa.Column("timezone", sa.Text(), server_default="Asia/Kolkata", nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_table(
        "activity_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("entity_type", sa.Text(), nullable=False),
        sa.Column("entity_id", sa.UUID(), nullable=False),
        sa.Column(
            "action", postgresql.ENUM(name="activity_action", create_type=False), nullable=False
        ),
        sa.Column("actor", postgresql.ENUM(name="actor", create_type=False), nullable=False),
        sa.Column("changes", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_activity_log_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_activity_log")),
    )
    op.create_index(
        "ix_activity_log_user_entity",
        "activity_log",
        ["user_id", "entity_type", "entity_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_table(
        "areas",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("color", sa.Text(), nullable=True),
        sa.Column("icon", sa.Text(), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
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
            ["user_id"], ["users.id"], name=op.f("fk_areas_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_areas")),
    )
    op.create_index(op.f("ix_areas_user_id"), "areas", ["user_id"], unique=False)
    op.create_index(
        "uq_areas_user_lower_name",
        "areas",
        ["user_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_table(
        "auth_sessions",
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("ip", postgresql.INET(), nullable=True),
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
            ["user_id"],
            ["users.id"],
            name=op.f("fk_auth_sessions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_auth_sessions_token_hash")),
    )
    op.create_index(op.f("ix_auth_sessions_user_id"), "auth_sessions", ["user_id"], unique=False)
    op.create_table(
        "availability_windows",
        sa.Column("weekday", sa.SmallInteger(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column(
            "purpose",
            postgresql.ENUM(name="availability_purpose", create_type=False),
            server_default="general",
            nullable=False,
        ),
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
            "end_time > start_time", name=op.f("ck_availability_windows_end_after_start")
        ),
        sa.CheckConstraint(
            "weekday BETWEEN 0 AND 6", name=op.f("ck_availability_windows_weekday_range")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_availability_windows_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_availability_windows")),
    )
    op.create_index(
        op.f("ix_availability_windows_user_id"), "availability_windows", ["user_id"], unique=False
    )
    op.create_table(
        "tags",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("color", sa.Text(), nullable=True),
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
            ["user_id"], ["users.id"], name=op.f("fk_tags_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tags")),
    )
    op.create_index(op.f("ix_tags_user_id"), "tags", ["user_id"], unique=False)
    op.create_index(
        "uq_tags_user_lower_name",
        "tags",
        ["user_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_table(
        "user_settings",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "theme",
            postgresql.ENUM(name="theme", create_type=False),
            server_default="system",
            nullable=False,
        ),
        sa.Column("week_starts_on", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("default_task_minutes", sa.Integer(), server_default="30", nullable=False),
        sa.Column("daily_work_limit_minutes", sa.Integer(), nullable=True),
        sa.Column("weekly_work_limit_minutes", sa.Integer(), nullable=True),
        sa.Column("min_break_minutes", sa.Integer(), server_default="10", nullable=False),
        sa.Column("buffer_minutes", sa.Integer(), server_default="5", nullable=False),
        sa.Column("dashboard_layout", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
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
            "default_task_minutes > 0", name=op.f("ck_user_settings_default_task_minutes_positive")
        ),
        sa.CheckConstraint(
            "week_starts_on BETWEEN 0 AND 6", name=op.f("ck_user_settings_week_starts_on_range")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_settings_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_settings")),
    )
    op.create_table(
        "calendar_events",
        sa.Column(
            "kind",
            postgresql.ENUM(name="event_kind", create_type=False),
            server_default="event",
            nullable=False,
        ),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("location", sa.Text(), nullable=True),
        sa.Column("area_id", sa.UUID(), nullable=True),
        sa.Column("color", sa.Text(), nullable=True),
        sa.Column(
            "flexibility",
            postgresql.ENUM(name="flexibility", create_type=False),
            server_default="fixed",
            nullable=False,
        ),
        sa.Column("busy", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("all_day", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("timezone", sa.Text(), nullable=False),
        sa.Column("recurrence_rule", sa.Text(), nullable=True),
        sa.Column("recurrence_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recurrence_parent_id", sa.UUID(), nullable=True),
        sa.Column("original_start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_cancelled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "source",
            postgresql.ENUM(name="event_source", create_type=False),
            server_default="user",
            nullable=False,
        ),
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
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "kind <> 'event' OR title IS NOT NULL", name=op.f("ck_calendar_events_event_has_title")
        ),
        sa.CheckConstraint(
            "kind <> 'work_block' OR (title IS NULL AND recurrence_rule IS NULL"
            " AND recurrence_parent_id IS NULL AND NOT all_day)",
            name=op.f("ck_calendar_events_work_block_shape"),
        ),
        sa.CheckConstraint(
            "(all_day AND end_date > start_date) OR (NOT all_day AND end_at > start_at)",
            name=op.f("ck_calendar_events_end_after_start"),
        ),
        sa.CheckConstraint(
            "(all_day AND start_date IS NOT NULL AND end_date IS NOT NULL"
            " AND start_at IS NULL AND end_at IS NULL)"
            " OR (NOT all_day AND start_at IS NOT NULL AND end_at IS NOT NULL"
            " AND start_date IS NULL AND end_date IS NULL)",
            name=op.f("ck_calendar_events_one_time_representation"),
        ),
        sa.CheckConstraint(
            "(recurrence_parent_id IS NULL) = (original_start_at IS NULL)",
            name=op.f("ck_calendar_events_exception_keys"),
        ),
        sa.CheckConstraint(
            "recurrence_parent_id IS NULL OR recurrence_rule IS NULL",
            name=op.f("ck_calendar_events_exception_not_series"),
        ),
        sa.ForeignKeyConstraint(
            ["area_id"],
            ["areas.id"],
            name=op.f("fk_calendar_events_area_id_areas"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["recurrence_parent_id"],
            ["calendar_events.id"],
            name=op.f("fk_calendar_events_recurrence_parent_id_calendar_events"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_calendar_events_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calendar_events")),
        sa.UniqueConstraint(
            "recurrence_parent_id", "original_start_at", name="uq_calendar_events_exception"
        ),
    )
    op.create_index(
        op.f("ix_calendar_events_recurrence_parent_id"),
        "calendar_events",
        ["recurrence_parent_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_calendar_events_user_id"), "calendar_events", ["user_id"], unique=False
    )
    op.create_index(
        "ix_calendar_events_user_recurring",
        "calendar_events",
        ["user_id", sa.literal_column("(recurrence_rule IS NOT NULL)")],
        unique=False,
    )
    op.create_index(
        "ix_calendar_events_user_start", "calendar_events", ["user_id", "start_at"], unique=False
    )
    op.create_table(
        "goals",
        sa.Column("parent_goal_id", sa.UUID(), nullable=True),
        sa.Column("area_id", sa.UUID(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("completion_criteria", sa.Text(), nullable=True),
        sa.Column(
            "horizon", postgresql.ENUM(name="goal_horizon", create_type=False), nullable=False
        ),
        sa.Column(
            "status",
            postgresql.ENUM(name="goal_status", create_type=False),
            server_default="active",
            nullable=False,
        ),
        sa.Column(
            "priority",
            postgresql.ENUM(name="priority", create_type=False),
            server_default="medium",
            nullable=False,
        ),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=True),
        sa.Column(
            "progress_mode",
            postgresql.ENUM(name="progress_mode", create_type=False),
            server_default="tasks",
            nullable=False,
        ),
        sa.Column("manual_progress", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("metric_unit", sa.Text(), nullable=True),
        sa.Column("metric_start", sa.Numeric(), nullable=True),
        sa.Column("metric_target", sa.Numeric(), nullable=True),
        sa.Column("metric_current", sa.Numeric(), nullable=True),
        sa.Column(
            "source",
            postgresql.ENUM(name="source", create_type=False),
            server_default="user",
            nullable=False,
        ),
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
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "progress_mode <> 'metric' OR (metric_start IS NOT NULL AND metric_target IS NOT NULL"
            " AND metric_target <> metric_start)",
            name=op.f("ck_goals_metric_fields_required"),
        ),
        sa.CheckConstraint(
            "manual_progress IS NULL OR (manual_progress >= 0 AND manual_progress <= 1)",
            name=op.f("ck_goals_manual_progress_range"),
        ),
        sa.CheckConstraint("parent_goal_id <> id", name=op.f("ck_goals_not_own_parent")),
        sa.CheckConstraint(
            "target_date IS NULL OR target_date >= start_date",
            name=op.f("ck_goals_target_after_start"),
        ),
        sa.ForeignKeyConstraint(
            ["area_id"], ["areas.id"], name=op.f("fk_goals_area_id_areas"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["parent_goal_id"],
            ["goals.id"],
            name=op.f("fk_goals_parent_goal_id_goals"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_goals_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_goals")),
    )
    op.create_index(op.f("ix_goals_parent_goal_id"), "goals", ["parent_goal_id"], unique=False)
    op.create_index(op.f("ix_goals_user_id"), "goals", ["user_id"], unique=False)
    op.create_index("ix_goals_user_status", "goals", ["user_id", "status"], unique=False)
    op.create_table(
        "goal_dependencies",
        sa.Column("goal_id", sa.UUID(), nullable=False),
        sa.Column("depends_on_goal_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "goal_id <> depends_on_goal_id", name=op.f("ck_goal_dependencies_not_self")
        ),
        sa.ForeignKeyConstraint(
            ["depends_on_goal_id"],
            ["goals.id"],
            name=op.f("fk_goal_dependencies_depends_on_goal_id_goals"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["goal_id"],
            ["goals.id"],
            name=op.f("fk_goal_dependencies_goal_id_goals"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("goal_id", "depends_on_goal_id", name=op.f("pk_goal_dependencies")),
    )
    op.create_index(
        op.f("ix_goal_dependencies_depends_on_goal_id"),
        "goal_dependencies",
        ["depends_on_goal_id"],
        unique=False,
    )
    op.create_table(
        "milestones",
        sa.Column("goal_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("completion_criteria", sa.Text(), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("target_date", sa.Date(), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM(name="milestone_status", create_type=False),
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "source",
            postgresql.ENUM(name="source", create_type=False),
            server_default="user",
            nullable=False,
        ),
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
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["goal_id"], ["goals.id"], name=op.f("fk_milestones_goal_id_goals"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_milestones_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_milestones")),
        sa.UniqueConstraint("id", "goal_id", name="uq_milestones_id_goal_id"),
    )
    op.create_index(op.f("ix_milestones_goal_id"), "milestones", ["goal_id"], unique=False)
    op.create_index(op.f("ix_milestones_user_id"), "milestones", ["user_id"], unique=False)
    op.create_table(
        "tasks",
        sa.Column("goal_id", sa.UUID(), nullable=True),
        sa.Column("milestone_id", sa.UUID(), nullable=True),
        sa.Column("parent_task_id", sa.UUID(), nullable=True),
        sa.Column("area_id", sa.UUID(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM(name="task_status", create_type=False),
            server_default="todo",
            nullable=False,
        ),
        sa.Column(
            "priority",
            postgresql.ENUM(name="priority", create_type=False),
            server_default="medium",
            nullable=False,
        ),
        sa.Column("blocked_reason", sa.Text(), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("due_all_day", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("estimated_minutes", sa.Integer(), nullable=True),
        sa.Column("difficulty", sa.SmallInteger(), nullable=True),
        sa.Column("energy", postgresql.ENUM(name="energy", create_type=False), nullable=True),
        sa.Column("sort_key", sa.Text(collation="C"), nullable=False),
        sa.Column("recurrence_rule", sa.Text(), nullable=True),
        sa.Column("recurrence_parent_id", sa.UUID(), nullable=True),
        sa.Column(
            "source",
            postgresql.ENUM(name="source", create_type=False),
            server_default="user",
            nullable=False,
        ),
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
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'completed') = (completed_at IS NOT NULL)",
            name=op.f("ck_tasks_completed_at_matches"),
        ),
        sa.CheckConstraint(
            "difficulty IS NULL OR difficulty BETWEEN 1 AND 5",
            name=op.f("ck_tasks_difficulty_range"),
        ),
        sa.CheckConstraint(
            "estimated_minutes IS NULL OR estimated_minutes > 0",
            name=op.f("ck_tasks_estimate_positive"),
        ),
        sa.CheckConstraint(
            "milestone_id IS NULL OR goal_id IS NOT NULL",
            name=op.f("ck_tasks_milestone_needs_goal"),
        ),
        sa.CheckConstraint("parent_task_id <> id", name=op.f("ck_tasks_not_own_parent")),
        sa.ForeignKeyConstraint(
            ["area_id"], ["areas.id"], name=op.f("fk_tasks_area_id_areas"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["goal_id"], ["goals.id"], name=op.f("fk_tasks_goal_id_goals"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["milestone_id", "goal_id"],
            ["milestones.id", "milestones.goal_id"],
            name="fk_tasks_milestone_goal",
        ),
        sa.ForeignKeyConstraint(
            ["parent_task_id"],
            ["tasks.id"],
            name=op.f("fk_tasks_parent_task_id_tasks"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["recurrence_parent_id"],
            ["tasks.id"],
            name=op.f("fk_tasks_recurrence_parent_id_tasks"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_tasks_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tasks")),
    )
    op.create_index(op.f("ix_tasks_goal_id"), "tasks", ["goal_id"], unique=False)
    op.create_index(op.f("ix_tasks_milestone_id"), "tasks", ["milestone_id"], unique=False)
    op.create_index(op.f("ix_tasks_parent_task_id"), "tasks", ["parent_task_id"], unique=False)
    op.create_index(
        op.f("ix_tasks_recurrence_parent_id"), "tasks", ["recurrence_parent_id"], unique=False
    )
    op.create_index("ix_tasks_user_due", "tasks", ["user_id", "due_at"], unique=False)
    op.create_index(op.f("ix_tasks_user_id"), "tasks", ["user_id"], unique=False)
    op.create_index(
        "ix_tasks_user_status_sort", "tasks", ["user_id", "status", "sort_key"], unique=False
    )
    op.create_table(
        "task_dependencies",
        sa.Column("task_id", sa.UUID(), nullable=False),
        sa.Column("depends_on_task_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "task_id <> depends_on_task_id", name=op.f("ck_task_dependencies_not_self")
        ),
        sa.ForeignKeyConstraint(
            ["depends_on_task_id"],
            ["tasks.id"],
            name=op.f("fk_task_dependencies_depends_on_task_id_tasks"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.id"],
            name=op.f("fk_task_dependencies_task_id_tasks"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("task_id", "depends_on_task_id", name=op.f("pk_task_dependencies")),
    )
    op.create_index(
        op.f("ix_task_dependencies_depends_on_task_id"),
        "task_dependencies",
        ["depends_on_task_id"],
        unique=False,
    )
    op.create_table(
        "task_tags",
        sa.Column("task_id", sa.UUID(), nullable=False),
        sa.Column("tag_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tag_id"], ["tags.id"], name=op.f("fk_task_tags_tag_id_tags"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["task_id"], ["tasks.id"], name=op.f("fk_task_tags_task_id_tasks"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("task_id", "tag_id", name=op.f("pk_task_tags")),
    )
    op.create_index(op.f("ix_task_tags_tag_id"), "task_tags", ["tag_id"], unique=False)
    op.create_table(
        "work_sessions",
        sa.Column("task_id", sa.UUID(), nullable=True),
        sa.Column("calendar_event_id", sa.UUID(), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM(name="session_status", create_type=False),
            server_default="planned",
            nullable=False,
        ),
        sa.Column("actual_start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_end_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_minutes", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "source",
            postgresql.ENUM(name="source", create_type=False),
            server_default="user",
            nullable=False,
        ),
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
            "status <> 'planned' OR (actual_start_at IS NULL AND actual_end_at IS NULL"
            " AND actual_minutes IS NULL)",
            name=op.f("ck_work_sessions_planned_has_no_actuals"),
        ),
        sa.CheckConstraint(
            "status NOT IN ('completed', 'partial') OR actual_minutes IS NOT NULL",
            name=op.f("ck_work_sessions_done_has_minutes"),
        ),
        sa.CheckConstraint(
            "actual_minutes IS NULL OR actual_minutes >= 0",
            name=op.f("ck_work_sessions_minutes_non_negative"),
        ),
        sa.CheckConstraint(
            "actual_start_at IS NULL OR actual_end_at IS NULL OR actual_end_at >= actual_start_at",
            name=op.f("ck_work_sessions_actual_end_after_start"),
        ),
        sa.ForeignKeyConstraint(
            ["calendar_event_id"],
            ["calendar_events.id"],
            name=op.f("fk_work_sessions_calendar_event_id_calendar_events"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.id"],
            name=op.f("fk_work_sessions_task_id_tasks"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_work_sessions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_work_sessions")),
        sa.UniqueConstraint("calendar_event_id", name=op.f("uq_work_sessions_calendar_event_id")),
    )
    op.create_index(op.f("ix_work_sessions_task_id"), "work_sessions", ["task_id"], unique=False)
    op.create_index(
        "ix_work_sessions_user_actual_start",
        "work_sessions",
        ["user_id", "actual_start_at"],
        unique=False,
    )
    op.create_index(op.f("ix_work_sessions_user_id"), "work_sessions", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_work_sessions_user_id"), table_name="work_sessions")
    op.drop_index("ix_work_sessions_user_actual_start", table_name="work_sessions")
    op.drop_index(op.f("ix_work_sessions_task_id"), table_name="work_sessions")
    op.drop_table("work_sessions")
    op.drop_index(op.f("ix_task_tags_tag_id"), table_name="task_tags")
    op.drop_table("task_tags")
    op.drop_index(op.f("ix_task_dependencies_depends_on_task_id"), table_name="task_dependencies")
    op.drop_table("task_dependencies")
    op.drop_index("ix_tasks_user_status_sort", table_name="tasks")
    op.drop_index(op.f("ix_tasks_user_id"), table_name="tasks")
    op.drop_index("ix_tasks_user_due", table_name="tasks")
    op.drop_index(op.f("ix_tasks_recurrence_parent_id"), table_name="tasks")
    op.drop_index(op.f("ix_tasks_parent_task_id"), table_name="tasks")
    op.drop_index(op.f("ix_tasks_milestone_id"), table_name="tasks")
    op.drop_index(op.f("ix_tasks_goal_id"), table_name="tasks")
    op.drop_table("tasks")
    op.drop_index(op.f("ix_milestones_user_id"), table_name="milestones")
    op.drop_index(op.f("ix_milestones_goal_id"), table_name="milestones")
    op.drop_table("milestones")
    op.drop_index(op.f("ix_goal_dependencies_depends_on_goal_id"), table_name="goal_dependencies")
    op.drop_table("goal_dependencies")
    op.drop_index("ix_goals_user_status", table_name="goals")
    op.drop_index(op.f("ix_goals_user_id"), table_name="goals")
    op.drop_index(op.f("ix_goals_parent_goal_id"), table_name="goals")
    op.drop_table("goals")
    op.drop_index("ix_calendar_events_user_start", table_name="calendar_events")
    op.drop_index("ix_calendar_events_user_recurring", table_name="calendar_events")
    op.drop_index(op.f("ix_calendar_events_user_id"), table_name="calendar_events")
    op.drop_index(op.f("ix_calendar_events_recurrence_parent_id"), table_name="calendar_events")
    op.drop_table("calendar_events")
    op.drop_table("user_settings")
    op.drop_index("uq_tags_user_lower_name", table_name="tags")
    op.drop_index(op.f("ix_tags_user_id"), table_name="tags")
    op.drop_table("tags")
    op.drop_index(op.f("ix_availability_windows_user_id"), table_name="availability_windows")
    op.drop_table("availability_windows")
    op.drop_index(op.f("ix_auth_sessions_user_id"), table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_index("uq_areas_user_lower_name", table_name="areas")
    op.drop_index(op.f("ix_areas_user_id"), table_name="areas")
    op.drop_table("areas")
    op.drop_index("ix_activity_log_user_entity", table_name="activity_log")
    op.drop_table("activity_log")
    op.drop_table("users")
    for name in ENUMS:
        postgresql.ENUM(name=name).drop(op.get_bind(), checkfirst=True)
