"""phase 6: google calendar sync

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-23 10:10:16.400298
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Postgres can't drop enum values; the downgrade maps 'google' rows to 'import'.
    op.execute("ALTER TYPE event_source ADD VALUE IF NOT EXISTS 'google'")
    op.create_table(
        "integrations",
        sa.Column(
            "provider",
            sa.Enum(
                "google",
                "github",
                name="integration_provider",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("account", sa.Text(), nullable=True),
        sa.Column("credentials", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "ok",
                "error",
                "revoked",
                name="integration_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="ok",
            nullable=False,
        ),
        sa.Column(
            "settings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "connected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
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
            name=op.f("fk_integrations_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_integrations")),
        sa.UniqueConstraint("user_id", "provider", name="uq_integrations_user_provider"),
    )
    op.create_index(op.f("ix_integrations_user_id"), "integrations", ["user_id"], unique=False)
    op.create_table(
        "calendar_links",
        sa.Column("integration_id", sa.UUID(), nullable=False),
        sa.Column("calendar_id", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("sync_token", sa.Text(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["integration_id"],
            ["integrations.id"],
            name=op.f("fk_calendar_links_integration_id_integrations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_calendar_links_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calendar_links")),
        sa.UniqueConstraint("integration_id", "calendar_id", name="uq_calendar_links_calendar"),
    )
    op.create_index(
        op.f("ix_calendar_links_integration_id"), "calendar_links", ["integration_id"], unique=False
    )
    op.create_index(op.f("ix_calendar_links_user_id"), "calendar_links", ["user_id"], unique=False)
    op.add_column(
        "calendar_events", sa.Column("external_provider", sa.String(length=20), nullable=True)
    )
    op.add_column("calendar_events", sa.Column("external_calendar_id", sa.Text(), nullable=True))
    op.add_column("calendar_events", sa.Column("external_id", sa.Text(), nullable=True))
    op.add_column("calendar_events", sa.Column("external_etag", sa.Text(), nullable=True))
    op.add_column(
        "calendar_events",
        sa.Column("external_updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("calendar_events", sa.Column("sync_state", sa.String(length=12), nullable=True))
    op.create_index(
        "ix_calendar_events_sync_pending",
        "calendar_events",
        ["user_id"],
        unique=False,
        postgresql_where=sa.text("sync_state = 'pending'"),
    )
    op.create_index(
        "uq_calendar_events_external",
        "calendar_events",
        ["user_id", "external_provider", "external_calendar_id", "external_id"],
        unique=True,
        postgresql_where=sa.text("external_id IS NOT NULL AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.execute("UPDATE calendar_events SET source = 'import' WHERE source = 'google'")
    op.drop_index(
        "uq_calendar_events_external",
        table_name="calendar_events",
        postgresql_where=sa.text("external_id IS NOT NULL AND deleted_at IS NULL"),
    )
    op.drop_index(
        "ix_calendar_events_sync_pending",
        table_name="calendar_events",
        postgresql_where=sa.text("sync_state = 'pending'"),
    )
    op.drop_column("calendar_events", "sync_state")
    op.drop_column("calendar_events", "external_updated_at")
    op.drop_column("calendar_events", "external_etag")
    op.drop_column("calendar_events", "external_id")
    op.drop_column("calendar_events", "external_calendar_id")
    op.drop_column("calendar_events", "external_provider")
    op.drop_index(op.f("ix_calendar_links_user_id"), table_name="calendar_links")
    op.drop_index(op.f("ix_calendar_links_integration_id"), table_name="calendar_links")
    op.drop_table("calendar_links")
    op.drop_index(op.f("ix_integrations_user_id"), table_name="integrations")
    op.drop_table("integrations")
