"""phase 6: github

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-23 10:20:37.476311
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "github_repos",
        sa.Column("integration_id", sa.UUID(), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=True),
        sa.Column("html_url", sa.Text(), nullable=False),
        sa.Column(
            "etags",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["integration_id"],
            ["integrations.id"],
            name=op.f("fk_github_repos_integration_id_integrations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_github_repos_project_id_projects"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_github_repos_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_github_repos")),
        sa.UniqueConstraint("integration_id", "full_name", name="uq_github_repos_name"),
    )
    op.create_index(
        op.f("ix_github_repos_integration_id"), "github_repos", ["integration_id"], unique=False
    )
    op.create_index(
        op.f("ix_github_repos_project_id"), "github_repos", ["project_id"], unique=False
    )
    op.create_index(op.f("ix_github_repos_user_id"), "github_repos", ["user_id"], unique=False)
    op.create_table(
        "github_items",
        sa.Column("repo_id", sa.UUID(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "commit",
                "pr",
                "issue",
                name="github_item_kind",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("state", sa.String(length=12), nullable=True),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("author", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("task_id", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["repo_id"],
            ["github_repos.id"],
            name=op.f("fk_github_items_repo_id_github_repos"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.id"],
            name=op.f("fk_github_items_task_id_tasks"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_github_items_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_github_items")),
        sa.UniqueConstraint("repo_id", "kind", "key", name="uq_github_items_key"),
    )
    op.create_index(
        "ix_github_items_repo_time", "github_items", ["repo_id", "occurred_at"], unique=False
    )
    op.create_index(op.f("ix_github_items_task_id"), "github_items", ["task_id"], unique=False)
    op.create_index(op.f("ix_github_items_user_id"), "github_items", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_github_items_user_id"), table_name="github_items")
    op.drop_index(op.f("ix_github_items_task_id"), table_name="github_items")
    op.drop_index("ix_github_items_repo_time", table_name="github_items")
    op.drop_table("github_items")
    op.drop_index(op.f("ix_github_repos_user_id"), table_name="github_repos")
    op.drop_index(op.f("ix_github_repos_project_id"), table_name="github_repos")
    op.drop_index(op.f("ix_github_repos_integration_id"), table_name="github_repos")
    op.drop_table("github_repos")
