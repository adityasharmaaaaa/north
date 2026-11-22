import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import ActivityAction, Actor
from app.shared.models import pg_enum


class ActivityLog(Base):
    __tablename__ = "activity_log"
    __table_args__ = (
        sa.Index(
            "ix_activity_log_user_entity",
            "user_id",
            "entity_type",
            "entity_id",
            sa.text("created_at DESC"),
        ),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    entity_type: Mapped[str] = mapped_column(sa.Text, nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    action: Mapped[ActivityAction] = mapped_column(
        pg_enum(ActivityAction, "activity_action"), nullable=False
    )
    actor: Mapped[Actor] = mapped_column(pg_enum(Actor, "actor"), nullable=False)
    changes: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
