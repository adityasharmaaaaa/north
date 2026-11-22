import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin


class DraftStatus(StrEnum):
    pending = "pending"
    approved = "approved"
    discarded = "discarded"


def _text_enum(cls: type[StrEnum], name: str) -> sa.Enum:
    return sa.Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda e: [m.value for m in e],
    )


class AiRun(IdMixin, UserOwnedMixin, Base):
    """One successful call to the LLM: what was asked, what came back and what it cost.
    The audit trail behind every AI suggestion; drafts point at the run that produced them."""

    __tablename__ = "ai_runs"

    kind: Mapped[str] = mapped_column(sa.String(40), nullable=False)
    provider: Mapped[str] = mapped_column(sa.String(40), nullable=False)
    model: Mapped[str] = mapped_column(sa.String(80), nullable=False)
    input: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    output: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    input_tokens: Mapped[int | None] = mapped_column(sa.Integer)
    output_tokens: Mapped[int | None] = mapped_column(sa.Integer)
    duration_ms: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    request_id: Mapped[str | None] = mapped_column(sa.String(120))
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


class GoalDraft(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """An AI-proposed goal → milestones → tasks hierarchy. Editable while pending; nothing is
    created in goals/tasks until the user approves it."""

    __tablename__ = "goal_drafts"

    status: Mapped[DraftStatus] = mapped_column(
        _text_enum(DraftStatus, "goal_draft_status"),
        nullable=False,
        server_default=DraftStatus.pending.value,
    )
    prompt: Mapped[str] = mapped_column(sa.Text, nullable=False)
    # The editable plan (schemas.DraftPlan as JSON). The original AI output stays in ai_runs.
    plan: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("ai_runs.id", ondelete="SET NULL")
    )
    # Set on approval.
    goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("goals.id", ondelete="SET NULL")
    )
    proposal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("schedule_proposals.id", ondelete="SET NULL")
    )
    # Why the follow-up schedule proposal could not be made (e.g. no availability set).
    schedule_error: Mapped[str | None] = mapped_column(sa.Text)
    decided_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
