import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Query, Response
from fastapi.responses import StreamingResponse

from app.core.config import get_settings
from app.modules.assistant import model as model_mod
from app.modules.assistant import service
from app.modules.assistant.schemas import (
    ActionOut,
    AssistantStatus,
    ConversationCreate,
    ConversationDetail,
    ConversationOut,
    ConversationPatch,
    SendIn,
)
from app.modules.auth.deps import DB, CurrentUser, StreamDB, StreamUser

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.get("/status", response_model=AssistantStatus)
async def status(user: CurrentUser) -> AssistantStatus:
    s = get_settings()
    return AssistantStatus(
        configured=model_mod.configured(),
        model=s.assistant_model,
        max_tool_calls=s.assistant_max_tool_calls,
    )


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    user: CurrentUser, db: DB, archived: bool = False, limit: int = Query(100, ge=1, le=300)
) -> list[ConversationOut]:
    return await service.list_conversations(db, user.id, archived=archived, limit=limit)


@router.post("/conversations", response_model=ConversationOut, status_code=201)
async def create_conversation(
    data: ConversationCreate, user: CurrentUser, db: DB
) -> ConversationOut:
    return service.conversation_out(await service.create_conversation(db, user, data))


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, db: DB
) -> ConversationDetail:
    return await service.conversation_detail(db, user.id, conversation_id)


@router.patch("/conversations/{conversation_id}", response_model=ConversationOut)
async def update_conversation(
    conversation_id: uuid.UUID, patch: ConversationPatch, user: CurrentUser, db: DB
) -> ConversationOut:
    c = await service.update_conversation(db, user, conversation_id, patch)
    return service.conversation_out(c)


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_conversation(db, user, conversation_id)
    return Response(status_code=204)


def _sse(event: dict[str, Any]) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.post(
    "/conversations/{conversation_id}/messages",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def send_message(
    conversation_id: uuid.UUID, data: SendIn, user: StreamUser, db: StreamDB
) -> StreamingResponse:
    """Ask a question. The reply streams as server-sent events: `start`, then `text`
    deltas, `tool` (a lookup made) and `step` (more text follows a lookup), and finally
    `done` with the saved reply and its links, or `error`. The request's transaction stays
    open until the stream ends (a request-scoped session, auth.deps.StreamDB)."""
    turn, model = await service.start_turn(db, user, conversation_id, data.text)

    async def events() -> AsyncIterator[str]:
        async for event in service.run_turn(db, turn, model):
            yield _sse(event)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/actions/{action_id}/approve", response_model=ActionOut)
async def approve_action(action_id: uuid.UUID, user: CurrentUser, db: DB) -> ActionOut:
    """Apply a proposed action with the owning module's service (actor `ai`). The result is
    on the action: `approved` with a link, `failed` with the reason, or `stale` (code
    `action_stale`) when its target changed after the proposal."""
    return await service.approve_action(db, user, action_id)


@router.post("/actions/{action_id}/reject", response_model=ActionOut)
async def reject_action(action_id: uuid.UUID, user: CurrentUser, db: DB) -> ActionOut:
    return await service.reject_action(db, user, action_id)
