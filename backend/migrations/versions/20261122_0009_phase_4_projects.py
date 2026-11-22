"""phase 4: projects, tasks.project_id, tasks.kind (task|bug) and goals.project_id

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "idea",
                "active",
                "paused",
                "shipped",
                "archived",
                name="project_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="active",
            nullable=False,
        ),
        sa.Column("repo_url", sa.Text(), nullable=True),
        sa.Column("deploy_url", sa.Text(), nullable=True),
        sa.Column("tech_stack", postgresql.ARRAY(sa.Text()), server_default="{}", nullable=False),
        sa.Column("objectives", sa.Text(), nullable=True),
        sa.Column("area_id", sa.UUID(), nullable=True),
        sa.Column("color", sa.String(length=20), server_default="slate", nullable=False),
        sa.Column("position", sa.Text(collation="C"), nullable=False),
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
            "color IN ('amber','sage','clay','slate','plum','teal')",
            name=op.f("ck_projects_color_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["area_id"], ["areas.id"], name=op.f("fk_projects_area_id_areas"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_projects_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
    )
    op.create_index(op.f("ix_projects_user_id"), "projects", ["user_id"], unique=False)
    op.create_index(
        "uq_projects_user_lower_name",
        "projects",
        ["user_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.add_column("goals", sa.Column("project_id", sa.UUID(), nullable=True))
    op.create_index(op.f("ix_goals_project_id"), "goals", ["project_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_goals_project_id_projects"),
        "goals",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column("tasks", sa.Column("project_id", sa.UUID(), nullable=True))
    op.add_column(
        "tasks",
        sa.Column(
            "kind",
            sa.Enum(
                "task",
                "bug",
                name="task_kind",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="task",
            nullable=False,
        ),
    )
    op.create_index(op.f("ix_tasks_project_id"), "tasks", ["project_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_tasks_project_id_projects"),
        "tasks",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_tasks_project_id_projects"), "tasks", type_="foreignkey")
    op.drop_index(op.f("ix_tasks_project_id"), table_name="tasks")
    op.drop_column("tasks", "kind")
    op.drop_column("tasks", "project_id")
    op.drop_constraint(op.f("fk_goals_project_id_projects"), "goals", type_="foreignkey")
    op.drop_index(op.f("ix_goals_project_id"), table_name="goals")
    op.drop_column("goals", "project_id")
    op.drop_index("uq_projects_user_lower_name", table_name="projects")
    op.drop_index(op.f("ix_projects_user_id"), table_name="projects")
    op.drop_table("projects")
