import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin, str_enum


class MessageRole(StrEnum):
    user = "user"
    assistant = "assistant"


class ReplyStatus(StrEnum):
    ok = "ok"
    # The turn hit its tool-call or token limit and answered with what it had.
    limited = "limited"
    error = "error"


class Conversation(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """A kept chat with the assistant. `refs` maps the short keys the model uses (T3, G1,
    N2…) to records, so keys stay stable for the whole conversation (assistant/keys.py)."""

    __tablename__ = "assistant_conversations"

    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    pinned: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.false())
    archived_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    refs: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
    )


class Message(IdMixin, UserOwnedMixin, Base):
    """One side of a turn. A user message keeps the exact content blocks sent (the text and
    the turn's context line). An assistant message keeps every API message the turn
    produced in `steps` (assistant content with tool calls, then the tool results, and so
    on), replayed unchanged on later turns so thinking and the prompt cache stay valid. A
    failed turn is kept for display but never replayed."""

    __tablename__ = "assistant_messages"
    __table_args__ = (
        sa.UniqueConstraint("conversation_id", "seq", name="uq_assistant_messages_seq"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("assistant_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    seq: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    role: Mapped[MessageRole] = mapped_column(str_enum(MessageRole, "assistant_role"))
    # What the chat shows: the question, or the final answer (markdown with [N2] citations).
    text: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="")
    content: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    steps: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    # The lookups made, for display: [{"name", "label"}].
    tool_calls: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    status: Mapped[ReplyStatus | None] = mapped_column(str_enum(ReplyStatus, "assistant_status"))
    error: Mapped[str | None] = mapped_column(sa.Text)
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("ai_runs.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
