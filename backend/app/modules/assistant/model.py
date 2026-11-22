"""The model behind the assistant, behind a Protocol so tests can script it.

`ClaudeAssistant` streams one Messages API call: adaptive thinking at effort `medium`,
strict tools, a cache breakpoint on the frozen system prompt (tools render before it, so they
are cached too) and automatic caching of the growing conversation. On a safety decline the
API retries on a fallback model (`fallbacks="default"`), as GoalPilot does. The key lives
only in server settings."""

import json
import re
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

import anthropic
import structlog

from app.core.config import get_settings
from app.core.errors import ServiceUnavailable
from app.modules.goalpilot.provider import AiUnavailable

log = structlog.get_logger()


@dataclass(frozen=True)
class Step:
    """One finished model call."""

    content: list[dict[str, Any]]
    stop_reason: str | None
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    duration_ms: int
    request_id: str | None


class AssistantModel(Protocol):
    name: str
    model: str

    def stream(
        self, *, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]
    ) -> AsyncIterator[str | Step]:
        """Yields text deltas as they arrive, then the finished `Step` last."""
        ...


class ClaudeAssistant:
    name = "anthropic"

    def __init__(self, api_key: str, model: str, timeout: float, max_tokens: int) -> None:
        self.model = model
        self.max_tokens = max_tokens
        self._client = anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout, max_retries=2)

    async def stream(
        self, *, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]
    ) -> AsyncIterator[str | Step]:
        started = time.monotonic()
        try:
            async with self._client.beta.messages.stream(
                model=self.model,
                max_tokens=self.max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                tools=tools,  # type: ignore[arg-type]
                messages=messages,  # type: ignore[arg-type]
                thinking={"type": "adaptive"},
                output_config={"effort": "medium"},
                cache_control={"type": "ephemeral"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                async for event in stream:
                    if event.type == "text":
                        yield event.text
                final = await stream.get_final_message()
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            log.error("assistant.auth_failed", error=str(exc))
            raise AiUnavailable(
                "The AI key was rejected. Check ANTHROPIC_API_KEY on the server.",
                code="ai_auth_failed",
            ) from exc
        except anthropic.RateLimitError as exc:
            raise AiUnavailable(
                "The AI service is rate limiting requests. Try again in a minute.",
                code="ai_rate_limited",
            ) from exc
        except anthropic.APIStatusError as exc:
            log.error("assistant.api_error", status=exc.status_code, error=str(exc))
            raise AiUnavailable("The AI service returned an error. Try again.") from exc
        except anthropic.APIConnectionError as exc:
            log.error("assistant.connection_error", error=str(exc))
            raise AiUnavailable("Could not reach the AI service. Try again.") from exc

        usage = final.usage
        yield Step(
            # Kept exactly as returned (thinking signatures, fallback blocks) for replay.
            content=[block.to_dict() for block in final.content],
            stop_reason=final.stop_reason,
            model=final.model,
            input_tokens=(usage.input_tokens or 0) + (usage.cache_creation_input_tokens or 0),
            output_tokens=usage.output_tokens or 0,
            cache_read_tokens=usage.cache_read_input_tokens or 0,
            duration_ms=int((time.monotonic() - started) * 1000),
            request_id=getattr(final, "_request_id", None),
        )


class ScriptedAssistant:
    """Replays canned replies (end-to-end tests run the real UI and API without a key).
    The file is a list of {"match": regex, "steps": [[content blocks], ...]}; the first rule
    whose regex matches the latest question plays its steps in order, one per model call.
    Tool-use blocks get fresh ids."""

    name = "scripted"
    model = "scripted"

    def __init__(self, rules: list[dict[str, Any]]) -> None:
        self.rules = rules

    async def stream(
        self, *, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]
    ) -> AsyncIterator[str | Step]:
        # The latest question is the last user message with text (not tool results); the
        # number of assistant messages after it says which step comes next.
        last = max(
            i
            for i, m in enumerate(messages)
            if m["role"] == "user" and any(b.get("type") == "text" for b in m["content"])
        )
        question = messages[last]["content"][-1]["text"]
        step_no = sum(1 for m in messages[last:] if m["role"] == "assistant")
        rule = next(
            (r for r in self.rules if re.search(r["match"], question, re.I)),
            {"steps": [[{"type": "text", "text": "I don't have a scripted answer for that."}]]},
        )
        content = [dict(b) for b in rule["steps"][min(step_no, len(rule["steps"]) - 1)]]
        for b in content:
            if b["type"] == "tool_use":
                b["id"] = f"toolu_{uuid.uuid4().hex[:12]}"
            elif b["type"] == "text":
                yield b["text"]
        stop = "tool_use" if any(b["type"] == "tool_use" for b in content) else "end_turn"
        yield Step(content, stop, self.model, 0, 0, 0, 1, None)


_override: AssistantModel | None = None


def set_model(model: AssistantModel | None) -> None:
    """Swap in a scripted model (tests)."""
    global _override
    _override = model


def configured() -> bool:
    s = get_settings()
    key = s.anthropic_api_key
    return (
        _override is not None
        or s.assistant_script is not None
        or bool(key and key.get_secret_value())
    )


def get_model() -> AssistantModel:
    if _override is not None:
        return _override
    s = get_settings()
    if s.assistant_script is not None:
        if s.env == "production":
            raise RuntimeError("ASSISTANT_SCRIPT is for end-to-end tests, never production.")
        return ScriptedAssistant(json.loads(s.assistant_script.read_text()))
    key = s.anthropic_api_key.get_secret_value() if s.anthropic_api_key else ""
    if not key:
        raise ServiceUnavailable(
            "The assistant is not set up. Add ANTHROPIC_API_KEY to backend/.env.",
            code="ai_not_configured",
        )
    return _claude(key, s.assistant_model, s.assistant_timeout_seconds, s.assistant_max_tokens)


@lru_cache(maxsize=2)
def _claude(key: str, model: str, timeout: float, max_tokens: int) -> ClaudeAssistant:
    return ClaudeAssistant(key, model, timeout, max_tokens)
