import uuid

from fastapi import APIRouter, Query

from app.modules.auth.deps import DB, CurrentUser
from app.modules.goalpilot import cards, scheduling, service
from app.modules.goalpilot.schemas import (
    AiStatus,
    ApproveDraft,
    CardDraftOut,
    CardDraftRequest,
    CommandOut,
    CommandRequest,
    DecomposeRequest,
    DraftOut,
    DraftPlan,
    DraftSummary,
)

router = APIRouter(tags=["goalpilot"])


@router.get("/goalpilot/status", response_model=AiStatus)
async def ai_status(user: CurrentUser) -> AiStatus:
    return service.status()


@router.post("/goalpilot/drafts", response_model=DraftOut, status_code=201)
async def decompose(data: DecomposeRequest, user: CurrentUser, db: DB) -> DraftOut:
    """Ask the AI to break a goal into milestones and tasks. The result is an editable draft;
    nothing is created until it is approved."""
    d = await service.decompose(db, user, data)
    return await service.draft_out(db, user, d.id)


@router.get("/goalpilot/drafts", response_model=list[DraftSummary])
async def list_drafts(
    user: CurrentUser, db: DB, limit: int = Query(20, ge=1, le=100)
) -> list[DraftSummary]:
    return await service.list_drafts(db, user, limit)


@router.get("/goalpilot/drafts/{draft_id}", response_model=DraftOut)
async def get_draft(draft_id: uuid.UUID, user: CurrentUser, db: DB) -> DraftOut:
    return await service.draft_out(db, user, draft_id)


@router.put("/goalpilot/drafts/{draft_id}/plan", response_model=DraftOut)
async def update_plan(draft_id: uuid.UUID, plan: DraftPlan, user: CurrentUser, db: DB) -> DraftOut:
    await service.update_plan(db, user, draft_id, plan)
    return await service.draft_out(db, user, draft_id)


@router.post("/goalpilot/drafts/{draft_id}/approve", response_model=DraftOut)
async def approve(draft_id: uuid.UUID, data: ApproveDraft, user: CurrentUser, db: DB) -> DraftOut:
    """Create the goal, milestones and tasks. With `schedule`, also ask the planner for a
    schedule proposal, which still needs its own approval."""
    await service.approve(db, user, draft_id, data)
    return await service.draft_out(db, user, draft_id)


@router.post("/goalpilot/drafts/{draft_id}/discard", response_model=DraftOut)
async def discard(draft_id: uuid.UUID, user: CurrentUser, db: DB) -> DraftOut:
    await service.discard(db, user, draft_id)
    return await service.draft_out(db, user, draft_id)


@router.post("/goalpilot/commands", response_model=CommandOut)
async def command(data: CommandRequest, user: CurrentUser, db: DB) -> CommandOut:
    """Read a natural-language scheduling command. A change becomes a pending planner
    proposal (approve it there); a what-if question is simulated and nothing is stored."""
    return await scheduling.run_command(db, user, data)


@router.post("/goalpilot/cards", response_model=CardDraftOut)
async def draft_cards(data: CardDraftRequest, user: CurrentUser, db: DB) -> CardDraftOut:
    """Draft review cards from a topic's notes. Nothing is saved: post the edited cards to
    `/topics/{id}/cards/batch` with `source: ai` to keep them."""
    return await cards.draft_cards(db, user, data)
