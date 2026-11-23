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


class GitHubRepo(IdMixin, UserOwnedMixin, Base):
    """A repository linked to a project (P6.3). `etags` holds the last ETag per endpoint, so
    an unchanged poll costs a 304 and no rate limit."""

    __tablename__ = "github_repos"
    __table_args__ = (
        sa.UniqueConstraint("integration_id", "full_name", name="uq_github_repos_name"),
    )

    integration_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("integrations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    full_name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="SET NULL"), index=True
    )
    html_url: Mapped[str] = mapped_column(sa.Text, nullable=False)
    etags: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class GitHubItemKind(StrEnum):
    commit = "commit"
    pr = "pr"
    issue = "issue"


class GitHubItem(IdMixin, UserOwnedMixin, Base):
    """A commit, pull request or issue seen in a linked repo. Read-only mirror; an issue can
    back a task (`task_id`), which follows the issue's open/closed state."""

    __tablename__ = "github_items"
    __table_args__ = (
        sa.UniqueConstraint("repo_id", "kind", "key", name="uq_github_items_key"),
        sa.Index("ix_github_items_repo_time", "repo_id", "occurred_at"),
    )

    repo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("github_repos.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[GitHubItemKind] = mapped_column(str_enum(GitHubItemKind, "github_item_kind"))
    # The commit sha, or the PR / issue number.
    key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    # open / closed / merged (PRs); none for commits.
    state: Mapped[str | None] = mapped_column(sa.String(12))
    url: Mapped[str] = mapped_column(sa.Text, nullable=False)
    author: Mapped[str | None] = mapped_column(sa.Text)
    occurred_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="SET NULL"), index=True
    )
