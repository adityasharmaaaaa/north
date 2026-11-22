"""Draft review cards from a topic's notes (P3.3). The model only reads that topic's notes
and its existing card prompts; it returns drafts the user edits, and nothing is stored
until they save them through `POST /topics/{id}/cards/batch` (source `ai`)."""

import json

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Unprocessable
from app.modules.goalpilot import provider
from app.modules.goalpilot.models import AiRun
from app.modules.goalpilot.schemas import CardDraftOut, CardDraftRequest, DraftCard, LlmCards
from app.modules.learning import review
from app.modules.learning import service as learning
from app.modules.users import service as users

KIND = "card_drafts"
MAX_NOTES = 30_000  # characters sent to the model
MAX_PROMPT, MAX_ANSWER = 2000, 4000


def _clean(text: str, limit: int) -> str:
    return text.strip()[:limit].strip()


def normalize(raw: LlmCards, existing: list[str], count: int) -> list[DraftCard]:
    """Trim, drop empty or duplicate prompts (including ones already on the topic) and cap
    the number of cards. Pure."""
    seen = {" ".join(p.lower().split()) for p in existing}
    out: list[DraftCard] = []
    for c in raw.cards:
        prompt, answer = _clean(c.prompt, MAX_PROMPT), _clean(c.answer, MAX_ANSWER)
        key = " ".join(prompt.lower().split())
        if not prompt or not answer or key in seen:
            continue
        seen.add(key)
        out.append(DraftCard(prompt=prompt, answer=answer))
        if len(out) == count:
            break
    return out


async def draft_cards(db: AsyncSession, user: users.User, req: CardDraftRequest) -> CardDraftOut:
    writer = provider.get_card_writer()
    topic = await learning.get_topic(db, user.id, req.topic_id)
    notes = (topic.notes or "").strip()
    if not notes:
        raise Unprocessable(
            "Add some notes to this topic first; cards are drafted from them.",
            code="topic_has_no_notes",
        )
    existing = [c.prompt for c in await review.topic_cards(db, user.id, topic.id)]
    context = {
        "topic": topic.title,
        "notes": notes[:MAX_NOTES],
        "existing_card_prompts": existing[:200],
        "cards_wanted": req.count,
    }
    message = (
        f"Write up to {req.count} cards for this topic.\n\n"
        f"```json\n{json.dumps(context, ensure_ascii=False, indent=1)}\n```"
    )
    result = await writer.draft_cards(provider.CARDS_PROMPT, message)
    run = AiRun(
        user_id=user.id,
        kind=KIND,
        provider=result.provider,
        model=result.model,
        input={"topic_id": str(topic.id), "count": req.count, "context": context},
        output=result.cards.model_dump(mode="json"),
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        duration_ms=result.duration_ms,
        request_id=result.request_id,
    )
    db.add(run)
    await db.flush()
    cards = normalize(result.cards, existing, req.count)
    if not cards:
        raise Unprocessable(
            "The AI found nothing new to turn into cards in these notes.", code="ai_no_cards"
        )
    return CardDraftOut(ai_run_id=run.id, topic_id=topic.id, cards=cards)
