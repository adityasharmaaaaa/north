from datetime import datetime, time
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin, str_enum


class NotificationKind(StrEnum):
    session_soon = "session_soon"
    task_due_soon = "task_due_soon"
    overdue_critical = "overdue_critical"
    deadline_unplanned = "deadline_unplanned"
    bill_due = "bill_due"
    habits_left = "habits_left"
    cards_waiting = "cards_waiting"
    plan_ready = "plan_ready"
    digest = "digest"
    test = "test"


class Urgency(StrEnum):
    normal = "normal"
    urgent = "urgent"


class Notification(IdMixin, UserOwnedMixin, Base):
    """One thing worth telling you. The bell lists these; push and email deliver from them,
    so `pushed_at` / `emailed_at` record what went out. `dedupe_key` makes every rule
    idempotent: the same reminder is never created twice."""

    __tablename__ = "notifications"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "dedupe_key", name="uq_notifications_dedupe"),
        sa.Index("ix_notifications_user_created", "user_id", "created_at"),
    )

    kind: Mapped[NotificationKind] = mapped_column(str_enum(NotificationKind, "notification_kind"))
    urgency: Mapped[Urgency] = mapped_column(
        str_enum(Urgency, "notification_urgency"),
        nullable=False,
        server_default=Urgency.normal.value,
    )
    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    body: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="")
    link: Mapped[str | None] = mapped_column(sa.Text)
    dedupe_key: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    read_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    # Set once delivery was decided (sent, or not wanted), so a row is handled once.
    pushed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    emailed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class PushSubscription(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """A browser that allowed notifications. Pruned when the push service says it's gone."""

    __tablename__ = "push_subscriptions"
    __table_args__ = (sa.UniqueConstraint("endpoint", name="uq_push_subscriptions_endpoint"),)

    endpoint: Mapped[str] = mapped_column(sa.Text, nullable=False)
    p256dh: Mapped[str] = mapped_column(sa.Text, nullable=False)
    auth: Mapped[str] = mapped_column(sa.Text, nullable=False)
    user_agent: Mapped[str | None] = mapped_column(sa.Text)
    last_ok_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    failures: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")


class NotificationPrefs(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """Per-user delivery choices. Missing row = defaults (prefs.py)."""

    __tablename__ = "notification_prefs"
    __table_args__ = (sa.UniqueConstraint("user_id", name="uq_notification_prefs_user"),)

    push_enabled: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.true())
    email_enabled: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.true()
    )
    # Defaults to the account email.
    email: Mapped[str | None] = mapped_column(sa.Text)
    digest_enabled: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.true()
    )
    digest_time: Mapped[time] = mapped_column(sa.Time, nullable=False, server_default="07:00")
    # NULL = no quiet hours. The 22:00-07:00 default comes from the service, so clearing
    # them isn't undone by a server default on insert.
    quiet_start: Mapped[time | None] = mapped_column(sa.Time)
    quiet_end: Mapped[time | None] = mapped_column(sa.Time)
    # {kind: {"push": bool, "email": bool}}; kinds left out use the defaults.
    kinds: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
    )
