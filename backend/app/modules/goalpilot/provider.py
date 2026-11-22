"""The LLM behind GoalPilot, behind a small interface so tests (and, later, other providers)
can stand in for Claude. The API key lives only in server settings."""

import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal, Protocol, TypeVar

import anthropic
import structlog
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.errors import AppError, ServiceUnavailable, Unprocessable
from app.modules.goalpilot.schemas import LlmBrief, LlmCards, LlmCommand, LlmPlan

log = structlog.get_logger()


@dataclass(frozen=True)
class Completion:
    plan: LlmPlan
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    duration_ms: int
    request_id: str | None


@dataclass(frozen=True)
class CommandCompletion:
    command: LlmCommand
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    duration_ms: int
    request_id: str | None


@dataclass(frozen=True)
class CardsCompletion:
    cards: LlmCards
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    duration_ms: int
    request_id: str | None


@dataclass(frozen=True)
class BriefCompletion:
    brief: LlmBrief
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    duration_ms: int
    request_id: str | None


class Decomposer(Protocol):
    name: str
    model: str

    async def decompose(self, system: str, prompt: str) -> Completion: ...


class Interpreter(Protocol):
    """Reads a natural-language scheduling command into structured changes."""

    name: str
    model: str

    async def interpret(self, system: str, prompt: str) -> CommandCompletion: ...


class CardWriter(Protocol):
    """Drafts review cards from a topic's notes."""

    name: str
    model: str

    async def draft_cards(self, system: str, prompt: str) -> CardsCompletion: ...


class BriefWriter(Protocol):
    """Writes the narrative of a daily briefing or a weekly/monthly review."""

    name: str
    model: str

    async def write_brief(self, system: str, prompt: str) -> BriefCompletion: ...


T = TypeVar("T", bound=BaseModel)
Effort = Literal["low", "medium", "high", "xhigh", "max"]


class AiUnavailable(AppError):
    status = 502
    code = "ai_unavailable"
    title = "AI service unavailable"


SYSTEM_PROMPT = """\
You are GoalPilot, the planning engine inside a personal productivity app. The user describes \
a goal in plain language; you turn it into an execution plan: one goal, 3 to 9 ordered \
milestones, and concrete tasks under each milestone.

How to plan:
- Tasks are single sittings of focused work, usually 30 to 120 minutes (never more than 240). \
Split anything bigger. Titles start with a verb and name a concrete deliverable or activity \
("Read chapter 3 of …", "Build a … that …", "Solve 10 problems on …").
- Estimates must be honest for the user's stated level. The sum of all estimates must fit \
the time the user actually has before the target date, given their weekly availability and \
existing goals in the context; if it cannot, plan the most valuable subset and say so in \
`assumptions`.
- Order milestones so prerequisites come first. Use `depends_on` only for real \
prerequisites (a task that cannot start before another is done), referencing task keys.
- Give each milestone a target_date between today and the goal's target date, spaced \
according to its share of the work. Resolve relative dates ("in 30 days", "next semester") \
against today's date in the context. Leave dates empty if there is no basis for them.
- End with a milestone that checks the outcome (a project, assessment or review) when the \
goal is about learning or skill.
- `completion_criteria` is a measurable definition of done.
- Put anything you inferred but the user did not state (current level, hours per day, \
scope) in `assumptions`. Put a question in `questions` only when a missing fact would change \
the plan substantially; otherwise leave it empty and make a sensible assumption.
- Horizon: daily/weekly/monthly/quarterly/annual/life, by the length of time to the \
target date.
- When the context has a `subject` with topics, build the study tasks around those topics: \
cover unfinished topics (skip completed ones unless revision is asked for), respect their \
prerequisites when ordering, spend more time on low-confidence topics, and set `topic` to \
the key of the topic a task studies. Leave `topic` empty for tasks that cover no single \
topic."""


CARDS_PROMPT = """\
You write active-recall flashcards for a learner, inside a personal study app. You get one \
topic, the learner's own notes on it, and the cards they already have.

- Use only what the notes say; do not add facts that are not in them. If the notes are thin, \
write fewer cards rather than padding.
- One idea per card. The prompt makes the learner retrieve it: ask why, how, when or what \
follows, not just "define X". Prefer questions a good teacher would ask.
- Answers are short (one to three sentences, or a formula, or a few items), in the notes' \
own terms. Keep code and formulas exact.
- Skip anything an existing card already covers.
- Write in the language of the notes."""


class ClaudeDecomposer:
    """Claude behind the GoalPilot interfaces (decomposition, command reading, card
    drafting)."""

    name = "anthropic"

    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        self.model = model
        self._client = anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout, max_retries=2)

    async def _parse(
        self, system: str, prompt: str, output: type[T], effort: Effort, what: str
    ) -> tuple[T, Any, int]:
        started = time.monotonic()
        try:
            response = await self._client.beta.messages.parse(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_format=output,
                output_config={"effort": effort},
                # On a safety-classifier decline, let the API retry on a fallback model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            log.error("goalpilot.auth_failed", error=str(exc))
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
            log.error("goalpilot.api_error", status=exc.status_code, error=str(exc))
            raise AiUnavailable("The AI service returned an error. Try again.") from exc
        except anthropic.APIConnectionError as exc:
            log.error("goalpilot.connection_error", error=str(exc))
            raise AiUnavailable("Could not reach the AI service. Try again.") from exc

        elapsed = int((time.monotonic() - started) * 1000)
        if response.stop_reason == "refusal":
            raise Unprocessable(f"The AI declined to {what}. Try rephrasing it.", code="ai_refused")
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            log.error("goalpilot.bad_output", stop_reason=response.stop_reason)
            raise AiUnavailable(
                "The AI's answer was incomplete. Try a narrower request.",
                code="ai_invalid_output",
            )
        return response.parsed_output, response, elapsed

    async def decompose(self, system: str, prompt: str) -> Completion:
        plan, response, elapsed = await self._parse(
            system, prompt, LlmPlan, "medium", "plan this goal"
        )
        return Completion(
            plan=plan,
            provider=self.name,
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            duration_ms=elapsed,
            request_id=response._request_id,
        )

    async def interpret(self, system: str, prompt: str) -> CommandCompletion:
        command, response, elapsed = await self._parse(
            system, prompt, LlmCommand, "low", "read this command"
        )
        return CommandCompletion(
            command=command,
            provider=self.name,
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            duration_ms=elapsed,
            request_id=response._request_id,
        )

    async def draft_cards(self, system: str, prompt: str) -> CardsCompletion:
        cards, response, elapsed = await self._parse(
            system, prompt, LlmCards, "low", "write cards for this topic"
        )
        return CardsCompletion(
            cards=cards,
            provider=self.name,
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            duration_ms=elapsed,
            request_id=response._request_id,
        )

    async def write_brief(self, system: str, prompt: str) -> BriefCompletion:
        brief, response, elapsed = await self._parse(
            system, prompt, LlmBrief, "low", "write this briefing"
        )
        return BriefCompletion(
            brief=brief,
            provider=self.name,
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            duration_ms=elapsed,
            request_id=response._request_id,
        )


_override: Decomposer | None = None


_interpreter_override: Interpreter | None = None
_card_writer_override: CardWriter | None = None
_brief_writer_override: BriefWriter | None = None


def set_decomposer(decomposer: Decomposer | None) -> None:
    """Swap in a different provider (tests use a scripted fake)."""
    global _override
    _override = decomposer


def set_interpreter(interpreter: Interpreter | None) -> None:
    global _interpreter_override
    _interpreter_override = interpreter


def set_card_writer(writer: CardWriter | None) -> None:
    global _card_writer_override
    _card_writer_override = writer


def set_brief_writer(writer: BriefWriter | None) -> None:
    global _brief_writer_override
    _brief_writer_override = writer


def configured() -> bool:
    key = get_settings().anthropic_api_key
    return (
        _override is not None
        or _interpreter_override is not None
        or _card_writer_override is not None
        or _brief_writer_override is not None
        or bool(key and key.get_secret_value())
    )


def get_decomposer() -> Decomposer:
    if _override is not None:
        return _override
    return _configured_claude()


def get_interpreter() -> Interpreter:
    if _interpreter_override is not None:
        return _interpreter_override
    return _configured_claude()


def get_card_writer() -> CardWriter:
    if _card_writer_override is not None:
        return _card_writer_override
    return _configured_claude()


def get_brief_writer() -> BriefWriter:
    if _brief_writer_override is not None:
        return _brief_writer_override
    return _configured_claude()


def _configured_claude() -> ClaudeDecomposer:
    s = get_settings()
    key = s.anthropic_api_key.get_secret_value() if s.anthropic_api_key else ""
    if not key:
        raise ServiceUnavailable(
            "GoalPilot AI is not set up. Add ANTHROPIC_API_KEY to backend/.env.",
            code="ai_not_configured",
        )
    return _claude(key, s.goalpilot_model, s.goalpilot_timeout_seconds)


@lru_cache(maxsize=2)
def _claude(key: str, model: str, timeout: float) -> ClaudeDecomposer:
    # One client (and connection pool) per configuration, reused across requests.
    return ClaudeDecomposer(key, model, timeout)
