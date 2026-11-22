import uuid

from fastapi import APIRouter, Query

from app.modules.auth.deps import DB, CurrentUser
from app.modules.planner import service
from app.modules.planner.schemas import ItemsPatch, PlanRequest, ProposalOut, ProposalSummary

router = APIRouter(tags=["planner"])


@router.post("/planner/proposals", response_model=ProposalOut, status_code=201)
async def propose(data: PlanRequest, user: CurrentUser, db: DB) -> ProposalOut:
    """Run the scheduler and store its plan as a pending proposal. The calendar is not
    changed until the proposal is approved."""
    p = await service.propose(db, user, data)
    return await service.proposal_out(db, user, p.id)


@router.get("/planner/proposals", response_model=list[ProposalSummary])
async def list_proposals(
    user: CurrentUser, db: DB, limit: int = Query(20, ge=1, le=100)
) -> list[ProposalSummary]:
    return await service.list_proposals(db, user, limit)


@router.get("/planner/proposals/{proposal_id}", response_model=ProposalOut)
async def get_proposal(proposal_id: uuid.UUID, user: CurrentUser, db: DB) -> ProposalOut:
    return await service.proposal_out(db, user, proposal_id)


@router.patch("/planner/proposals/{proposal_id}/items", response_model=ProposalOut)
async def set_items(
    proposal_id: uuid.UUID, data: ItemsPatch, user: CurrentUser, db: DB
) -> ProposalOut:
    await service.set_accepted(db, user, proposal_id, data)
    return await service.proposal_out(db, user, proposal_id)


@router.post("/planner/proposals/{proposal_id}/approve", response_model=ProposalOut)
async def approve(proposal_id: uuid.UUID, user: CurrentUser, db: DB) -> ProposalOut:
    await service.approve(db, user, proposal_id)
    return await service.proposal_out(db, user, proposal_id)


@router.post("/planner/proposals/{proposal_id}/reject", response_model=ProposalOut)
async def reject(proposal_id: uuid.UUID, user: CurrentUser, db: DB) -> ProposalOut:
    await service.reject(db, user, proposal_id)
    return await service.proposal_out(db, user, proposal_id)
