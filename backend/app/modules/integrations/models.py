import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin, str_enum


class Provider(StrEnum):
    google = "google"
    github = "github"


class IntegrationStatus(StrEnum):
    ok = "ok"
    error = "error"
    # The provider refused the credentials (revoked, expired); reconnect to fix.
    revoked = "revoked"


class Integration(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """A connected account. `credentials` is Fernet-encrypted JSON (crypto.py); nothing
    secret is ever returned by the API."""

    __tablename__ = "integrations"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "provider", name="uq_integrations_user_provider"),
    )

    provider: Mapped[Provider] = mapped_column(str_enum(Provider, "integration_provider"))
    account: Mapped[str | None] = mapped_column(sa.Text)
    credentials: Mapped[str] = mapped_column(sa.Text, nullable=False)
    status: Mapped[IntegrationStatus] = mapped_column(
        str_enum(IntegrationStatus, "integration_status"),
        nullable=False,
        server_default=IntegrationStatus.ok.value,
    )
    # Provider options, e.g. Google: {"default_calendar", "push_new", "work_calendar"}.
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
    )
    connected_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    last_sync_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(sa.Text)


class CalendarLink(IdMixin, UserOwnedMixin, Base):
    """A Google calendar the user chose to sync both ways, with its incremental sync token."""

    __tablename__ = "calendar_links"
    __table_args__ = (
        sa.UniqueConstraint("integration_id", "calendar_id", name="uq_calendar_links_calendar"),
    )

    integration_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("integrations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    calendar_id: Mapped[str] = mapped_column(sa.Text, nullable=False)
    summary: Mapped[str] = mapped_column(sa.Text, nullable=False)
    sync_token: Mapped[str | None] = mapped_column(sa.Text)
    last_synced_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
