"""phase 5: assistant actions

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-23 01:54:11.170227
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "assistant_actions",
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column("message_id", sa.UUID(), nullable=True),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("preview", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("target_id", sa.UUID(), nullable=True),
        sa.Column("target_version", sa.String(length=64), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "proposed",
                "approved",
                "rejected",
                "failed",
                "stale",
                name="assistant_action_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="proposed",
            nullable=False,
        ),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["assistant_conversations.id"],
            name=op.f("fk_assistant_actions_conversation_id_assistant_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["assistant_messages.id"],
            name=op.f("fk_assistant_actions_message_id_assistant_messages"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_assistant_actions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assistant_actions")),
    )
    op.create_index(
        op.f("ix_assistant_actions_conversation_id"),
        "assistant_actions",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assistant_actions_message_id"), "assistant_actions", ["message_id"], unique=False
    )
    op.create_index(
        op.f("ix_assistant_actions_user_id"), "assistant_actions", ["user_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_assistant_actions_user_id"), table_name="assistant_actions")
    op.drop_index(op.f("ix_assistant_actions_message_id"), table_name="assistant_actions")
    op.drop_index(op.f("ix_assistant_actions_conversation_id"), table_name="assistant_actions")
    op.drop_table("assistant_actions")
