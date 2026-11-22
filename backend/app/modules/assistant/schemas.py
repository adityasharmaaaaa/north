import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.modules.assistant.models import MessageRole, ReplyStatus

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Prompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]

# Kinds a citation or mention can link to.
LinkKind = Literal["note", "document", "journal", "goal", "project", "task"]


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title | None = None


class ConversationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title | None = None
    pinned: bool | None = None
    archived: bool | None = None


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    pinned: bool
    archived: bool = False
    created_at: datetime
    updated_at: datetime


class ToolCall(BaseModel):
    name: str
    label: str
    error: bool = False


class MessageOut(BaseModel):
    id: uuid.UUID
    role: MessageRole
    text: str
    tool_calls: list[ToolCall] = []
    status: ReplyStatus | None = None
    error: str | None = None
    created_at: datetime


class LinkRef(BaseModel):
    """What a key in an answer ([N4], or a goal's key) points at."""

    kind: LinkKind
    id: uuid.UUID
    title: str | None = None
    day: str | None = None


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]
    links: dict[str, LinkRef]


class SendIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Prompt


class AssistantStatus(BaseModel):
    configured: bool
    model: str
    max_tool_calls: int


# Server-sent events of one turn (documented for the client; serialised as JSON).
class TurnEvent(BaseModel):
    type: Literal["start", "text", "tool", "step", "done", "error"]
    data: dict[str, Any] = {}
