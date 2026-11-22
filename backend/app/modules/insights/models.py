import uuid
from datetime import date
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin, str_enum


class BriefingKind(StrEnum):
    daily = "daily"
    weekly = "weekly"
    monthly = "monthly"


class Briefing(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """The AI narrative of a day, week or month, kept so it is written once per period.
    The facts are recomputed on every read; `facts` keeps what the narrative was written
    from, so a stale narrative can be spotted and regenerated."""

    __tablename__ = "briefings"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "kind", "period_start", name="uq_briefings_period"),
        sa.CheckConstraint("period_end >= period_start", name="period_order"),
    )

    kind: Mapped[BriefingKind] = mapped_column(
        str_enum(BriefingKind, "briefing_kind"), nullable=False
    )
    period_start: Mapped[date] = mapped_column(sa.Date, nullable=False)
    period_end: Mapped[date] = mapped_column(sa.Date, nullable=False)
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    # schemas.Narrative as JSON (normalised: goal keys already mapped back to ids).
    narrative: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("ai_runs.id", ondelete="SET NULL")
    )
