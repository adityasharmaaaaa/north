import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin


class ProposalStatus(StrEnum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    superseded = "superseded"


class ItemAction(StrEnum):
    create = "create"  # a new planned session + work block for a task
    mark_missed = "mark_missed"  # a past planned session nobody reviewed
    move = "move"  # an existing planned session moved to a new slot (start_at/end_at)


def _text_enum(cls: type[StrEnum], name: str) -> sa.Enum:
    return sa.Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda e: [m.value for m in e],
    )


class ScheduleProposal(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """A plan the scheduler suggests. Nothing touches the calendar until it is approved."""

    __tablename__ = "schedule_proposals"

    status: Mapped[ProposalStatus] = mapped_column(
        _text_enum(ProposalStatus, "proposal_status"),
        nullable=False,
        server_default=ProposalStatus.pending.value,
    )
    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    # What was asked for: horizon, goal scope, options. Kept so the plan can be re-run.
    request: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    window_start: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    window_end: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    # Human-readable notes: work that did not fit, deadlines at risk, tasks skipped and why.
    warnings: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    decided_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class ScheduleProposalItem(IdMixin, Base):
    __tablename__ = "schedule_proposal_items"
    __table_args__ = (
        sa.CheckConstraint(
            "action <> 'create' OR (task_id IS NOT NULL AND start_at IS NOT NULL"
            " AND end_at > start_at)",
            name="create_has_slot",
        ),
        sa.CheckConstraint(
            "action <> 'mark_missed' OR session_id IS NOT NULL", name="missed_has_session"
        ),
        sa.CheckConstraint(
            "action <> 'move' OR (session_id IS NOT NULL AND start_at IS NOT NULL"
            " AND end_at > start_at AND from_start_at IS NOT NULL)",
            name="move_has_slot",
        ),
    )

    proposal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("schedule_proposals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    position: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    action: Mapped[ItemAction] = mapped_column(
        _text_enum(ItemAction, "proposal_item_action"), nullable=False
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="CASCADE")
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("work_sessions.id", ondelete="CASCADE")
    )
    start_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    end_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    # For `move`: where the session's block was when the proposal was made. Approval refuses
    # if it has been moved since.
    from_start_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    from_end_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="")
    # The user can untick items before approving; only accepted items are applied.
    accepted: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default="true")
    # Set on approval: the session this item created.
    created_session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("work_sessions.id", ondelete="SET NULL")
    )
