"""The assistant (P5.3): kept conversations and a manual tool loop over the model.

A turn: lock the conversation, add the user's message (with a context line giving the local
time), then call the model, run the read tools it asks for, and call it again with their
results until it answers. Text streams to the browser as it arrives. Each turn is limited
(tool calls, tokens across every call, wall time); at a limit the model is told to answer
with what it has. Every API message of the turn is kept on the reply, unchanged, and
replayed on later turns. The turn is audited in `ai_runs` (ADR 0022). Write tools only
propose actions for the user to approve (assistant/actions.py, ADR 0023)."""

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa
import structlog
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.core.time import utcnow
from app.modules.activity import service as activity
from app.modules.assistant import actions as actions_mod  # registers the write tools
from app.modules.assistant import model as model_mod
from app.modules.assistant import tools
from app.modules.assistant.keys import Refs
from app.modules.assistant.models import (
    Action,
    ActionStatus,
    Conversation,
    Message,
    MessageRole,
    ReplyStatus,
)
from app.modules.assistant.prompt import SYSTEM
from app.modules.assistant.schemas import (
    ActionOut,
    ConversationCreate,
    ConversationDetail,
    ConversationOut,
    ConversationPatch,
    LinkRef,
    MessageOut,
    ToolCall,
)
from app.modules.goalpilot.models import AiRun
from app.modules.users import service as users
from app.shared.enums import ActivityAction, Actor

log = structlog.get_logger()

DEFAULT_TITLE = "New conversation"
LINK_KINDS = {"note", "document", "journal", "goal", "project", "task"}
LIMIT_NOTE = (
    "Limit reached for this turn: no more lookups. Answer now with what you have, and say "
    "briefly what you couldn't check."
)


# --- conversations -------------------------------------------------------------------------


async def get_conversation(
    db: AsyncSession, user_id: uuid.UUID, conv_id: uuid.UUID
) -> Conversation:
    c = await db.get(Conversation, conv_id)
    if c is None or c.user_id != user_id:
        raise NotFound("Conversation not found.", code="conversation_not_found")
    return c


def conversation_out(c: Conversation) -> ConversationOut:
    out = ConversationOut.model_validate(c)
    out.archived = c.archived_at is not None
    return out


async def list_conversations(
    db: AsyncSession, user_id: uuid.UUID, *, archived: bool = False, limit: int = 100
) -> list[ConversationOut]:
    rows = await db.scalars(
        sa.select(Conversation)
        .where(
            Conversation.user_id == user_id,
            Conversation.archived_at.is_not(None)
            if archived
            else Conversation.archived_at.is_(None),
        )
        .order_by(Conversation.pinned.desc(), Conversation.updated_at.desc(), Conversation.id)
        .limit(limit)
    )
    return [conversation_out(c) for c in rows.all()]


async def _record(
    db: AsyncSession, user_id: uuid.UUID, c: Conversation, action: ActivityAction, changes: Any
) -> None:
    await activity.record(
        db,
        user_id=user_id,
        entity_type="assistant_conversation",
        entity_id=c.id,
        action=action,
        actor=Actor.user,
        changes=changes,
    )


async def create_conversation(
    db: AsyncSession, user: users.User, data: ConversationCreate
) -> Conversation:
    c = Conversation(user_id=user.id, title=data.title or DEFAULT_TITLE)
    db.add(c)
    await db.flush()
    await _record(db, user.id, c, ActivityAction.created, {"title": [None, c.title]})
    return c


async def update_conversation(
    db: AsyncSession, user: users.User, conv_id: uuid.UUID, patch: ConversationPatch
) -> Conversation:
    c = await get_conversation(db, user.id, conv_id)
    data = {k: v for k, v in patch.model_dump(exclude_unset=True).items() if v is not None}
    if "archived" in data:
        archived = data.pop("archived")
        if archived != (c.archived_at is not None):
            data["archived_at"] = utcnow() if archived else None
    changes = activity.diff(c, data)
    for k, v in data.items():
        setattr(c, k, v)
    await db.flush()
    if changes:
        await _record(db, user.id, c, ActivityAction.updated, changes)
    return c


async def delete_conversation(db: AsyncSession, user: users.User, conv_id: uuid.UUID) -> None:
    c = await get_conversation(db, user.id, conv_id)
    await _record(db, user.id, c, ActivityAction.deleted, {"title": [c.title, None]})
    await db.delete(c)
    await db.flush()


async def _messages(db: AsyncSession, conv_id: uuid.UUID) -> list[Message]:
    rows = await db.scalars(
        sa.select(Message).where(Message.conversation_id == conv_id).order_by(Message.seq)
    )
    return list(rows.all())


def action_out(a: Action) -> ActionOut:
    out = ActionOut.model_validate(a)
    if a.status == ActionStatus.stale:
        out.code = "action_stale"
    return out


def message_out(m: Message, actions: list[Action] | None = None) -> MessageOut:
    return MessageOut(
        id=m.id,
        role=m.role,
        text=m.text,
        tool_calls=[ToolCall(**t) for t in (m.tool_calls or [])],
        status=m.status,
        error=m.error,
        actions=[action_out(a) for a in actions or []],
        created_at=m.created_at,
    )


def links(refs: dict[str, Any]) -> dict[str, LinkRef]:
    return {
        k: LinkRef(kind=v["kind"], id=v["id"], title=v.get("title"), day=v.get("day"))
        for k, v in refs.items()
        if v["kind"] in LINK_KINDS
    }


async def conversation_detail(
    db: AsyncSession, user_id: uuid.UUID, conv_id: uuid.UUID
) -> ConversationDetail:
    c = await get_conversation(db, user_id, conv_id)
    rows = await db.scalars(
        sa.select(Action).where(Action.conversation_id == c.id).order_by(Action.created_at)
    )
    by_message: dict[uuid.UUID | None, list[Action]] = {}
    for a in rows.all():
        by_message.setdefault(a.message_id, []).append(a)
    return ConversationDetail(
        **conversation_out(c).model_dump(),
        messages=[message_out(m, by_message.get(m.id)) for m in await _messages(db, c.id)],
        links=links(c.refs),
    )


def history(messages: list[Message]) -> list[dict[str, Any]]:
    """The API messages of every completed turn, in order. A question whose reply failed is
    left out with it, so the replayed history always alternates correctly."""
    out: list[dict[str, Any]] = []
    for i, m in enumerate(messages):
        if m.role != MessageRole.user:
            continue
        reply = messages[i + 1] if i + 1 < len(messages) else None
        if reply is None or reply.role != MessageRole.assistant or not reply.steps:
            continue
        out.append({"role": "user", "content": m.content})
        out.extend(reply.steps)
    return out


# --- a turn --------------------------------------------------------------------------------


@dataclass
class Turn:
    conversation: Conversation
    user: users.User
    question: Message
    messages: list[dict[str, Any]]
    refs: Refs
    steps: list[dict[str, Any]] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)
    status: ReplyStatus = ReplyStatus.ok
    error: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    model: str | None = None
    request_ids: list[str] = field(default_factory=list)
    proposed: list[Action] = field(default_factory=list)


async def start_turn(
    db: AsyncSession, user: users.User, conv_id: uuid.UUID, text: str
) -> tuple[Turn, model_mod.AssistantModel]:
    """Everything that can refuse the turn happens here, before the stream starts, so the
    client gets an ordinary problem+json error."""
    model = model_mod.get_model()
    await get_conversation(db, user.id, conv_id)
    try:
        c = await db.scalar(
            sa.select(Conversation).where(Conversation.id == conv_id).with_for_update(nowait=True)
        )
    except OperationalError as exc:
        raise Conflict(
            "The assistant is still answering in this conversation.", code="assistant_busy"
        ) from exc
    assert c is not None
    if c.archived_at is not None:
        raise Conflict("Restore the conversation to continue it.", code="conversation_archived")

    previous = await _messages(db, c.id)
    seq = (previous[-1].seq + 1) if previous else 0
    question = Message(
        user_id=user.id,
        conversation_id=c.id,
        seq=seq,
        role=MessageRole.user,
        text=text,
        content=[
            {"type": "text", "text": f"<context>{tools.today_line(user, utcnow())}</context>"},
            {"type": "text", "text": text},
        ],
    )
    db.add(question)
    if c.title == DEFAULT_TITLE:
        c.title = text if len(text) <= 60 else text[:59].rstrip() + "…"
    await db.flush()
    api_messages = [*history(previous), {"role": "user", "content": question.content}]
    return Turn(c, user, question, api_messages, Refs(dict(c.refs))), model


def _event(kind: str, **data: Any) -> dict[str, Any]:
    return {"type": kind, **data}


async def run_turn(
    db: AsyncSession, turn: Turn, model: model_mod.AssistantModel
) -> AsyncIterator[dict[str, Any]]:
    s = get_settings()
    ctx = tools.Ctx(db, turn.user, turn.refs, turn.conversation.id, turn.proposed)
    schemas = tools.schemas()
    started = time.monotonic()
    limited = False
    yield _event("start", question_id=str(turn.question.id))
    try:
        async with asyncio.timeout(s.assistant_timeout_seconds):
            while True:
                step: model_mod.Step | None = None
                async for item in model.stream(
                    system=SYSTEM, tools=schemas, messages=[*turn.messages, *turn.steps]
                ):
                    if isinstance(item, str):
                        yield _event("text", text=item)
                    else:
                        step = item
                assert step is not None, "the model stream ended without a final step"
                turn.model = step.model
                turn.input_tokens += step.input_tokens
                turn.output_tokens += step.output_tokens
                turn.cache_read_tokens += step.cache_read_tokens
                if step.request_id:
                    turn.request_ids.append(step.request_id)

                if step.stop_reason == "refusal":
                    turn.status = ReplyStatus.error
                    turn.error = "The AI declined to answer this. Try rephrasing it."
                    break
                text = "".join(b.get("text", "") for b in step.content if b["type"] == "text")
                if text.strip():
                    turn.texts.append(text.strip())
                uses = [b for b in step.content if b["type"] == "tool_use"]
                if step.stop_reason == "max_tokens" and uses:
                    # A cut-off tool call can't run; keep the turn out of the history.
                    turn.status = ReplyStatus.error
                    turn.error = "The answer was cut off. Try a narrower question."
                    break
                turn.steps.append({"role": "assistant", "content": step.content})
                if step.stop_reason == "pause_turn":
                    continue
                if not uses:
                    if step.stop_reason == "max_tokens":
                        turn.status = ReplyStatus.limited
                    break

                # Every tool_use gets a result, even refused ones, so the history stays valid.
                told = limited
                spent = turn.input_tokens + turn.output_tokens
                room = (
                    0
                    if spent > s.assistant_turn_token_budget
                    else (s.assistant_max_tool_calls - len(turn.calls))
                )
                results: list[dict[str, Any]] = []
                for i, use in enumerate(uses):
                    if told or i >= room:
                        limited = True
                        results.append(_result(use["id"], LIMIT_NOTE, True))
                        continue
                    before = len(turn.proposed)
                    outcome = await tools.run(ctx, use["name"], use.get("input") or {})
                    call = {"name": use["name"], "label": outcome.label, "error": outcome.is_error}
                    turn.calls.append(call)
                    yield _event("tool", **call)
                    for a in turn.proposed[before:]:
                        yield _event("action", action=action_out(a).model_dump(mode="json"))
                    results.append(_result(use["id"], outcome.content, outcome.is_error))
                turn.steps.append({"role": "user", "content": results})
                if limited:
                    turn.status = ReplyStatus.limited
                if told:
                    break  # it was told to stop once and still asked for more
                yield _event("step")
    except TimeoutError:
        turn.status, turn.error = ReplyStatus.error, "The assistant took too long. Try again."
    except AppError as exc:
        turn.status, turn.error = ReplyStatus.error, exc.detail
        log.warning("assistant.turn_failed", code=exc.code, error=exc.detail)

    reply = await _finish(db, turn, int((time.monotonic() - started) * 1000))
    dumped = _dump(reply, turn.proposed)
    if reply.status == ReplyStatus.error:
        yield _event("error", message=reply.error or "Something went wrong.", reply=dumped)
    else:
        yield _event("done", reply=dumped, links=_links_dump(turn))


async def approve_action(db: AsyncSession, user: users.User, action_id: uuid.UUID) -> ActionOut:
    return action_out(await actions_mod.approve(db, user, action_id))


async def reject_action(db: AsyncSession, user: users.User, action_id: uuid.UUID) -> ActionOut:
    return action_out(await actions_mod.reject(db, user, action_id))


def _result(tool_use_id: str, content: str, is_error: bool) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "tool_result", "tool_use_id": tool_use_id, "content": content}
    if is_error:
        out["is_error"] = True
    return out


def _dump(m: Message, actions: list[Action] | None = None) -> dict[str, Any]:
    return message_out(m, actions).model_dump(mode="json")


def _links_dump(turn: Turn) -> dict[str, Any]:
    return {k: v.model_dump(mode="json") for k, v in links(turn.refs.data).items()}


async def _finish(db: AsyncSession, turn: Turn, duration_ms: int) -> Message:
    c = turn.conversation
    run_id = None
    if turn.model is not None:
        run = AiRun(
            user_id=turn.user.id,
            kind="assistant_turn",
            provider=model_mod.get_model().name,
            model=turn.model,
            input={"conversation_id": str(c.id), "question": turn.question.text},
            output={
                "text": "\n\n".join(turn.texts),
                "tools": turn.calls,
                "status": turn.status.value,
                "cache_read_tokens": turn.cache_read_tokens,
            },
            input_tokens=turn.input_tokens,
            output_tokens=turn.output_tokens,
            duration_ms=duration_ms,
            request_id=",".join(turn.request_ids)[:120] or None,
        )
        db.add(run)
        await db.flush()
        run_id = run.id
    ok = turn.status != ReplyStatus.error
    reply = Message(
        user_id=turn.user.id,
        conversation_id=c.id,
        seq=turn.question.seq + 1,
        role=MessageRole.assistant,
        text="\n\n".join(turn.texts),
        steps=turn.steps if ok and turn.steps else None,
        tool_calls=turn.calls,
        status=turn.status,
        error=turn.error,
        ai_run_id=run_id,
    )
    db.add(reply)
    await db.flush()
    for a in turn.proposed:
        a.message_id = reply.id
    if turn.refs.changed:
        c.refs = dict(turn.refs.data)
    c.updated_at = utcnow()
    await db.flush()
    await db.refresh(reply)
    return reply
