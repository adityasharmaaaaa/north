import uuid

from fastapi import APIRouter, Query

from app.modules.auth.deps import DB, CurrentUser
from app.modules.planner import changes, replan, service, whatif
from app.modules.planner.schemas import (
    ChangeRequest,
    ItemsPatch,
    PlanRequest,
    ProposalOut,
    ProposalSummary,
    ReplanCheckOut,
    WhatIfOut,
    WhatIfRequest,
)

router = APIRouter(tags=["planner"])


@router.post("/planner/proposals", response_model=ProposalOut, status_code=201)
async def propose(data: PlanRequest, user: CurrentUser, db: DB) -> ProposalOut:
    """Run the scheduler and store its plan as a pending proposal. The calendar is not
    changed until the proposal is approved."""
    p = await service.propose(db, user, data)
    return await service.proposal_out(db, user, p.id)


@router.post("/planner/changes", response_model=ProposalOut, status_code=201)
async def propose_changes(data: ChangeRequest, user: CurrentUser, db: DB) -> ProposalOut:
    """Turn structured schedule changes (keep days free, move sessions, add time, limit a
    goal's load, finish a goal earlier) into a pending proposal."""
    p = await changes.propose_changes(db, user, data)
    return await service.proposal_out(db, user, p.id)


@router.post("/planner/what-if", response_model=WhatIfOut)
async def what_if(data: WhatIfRequest, user: CurrentUser, db: DB) -> WhatIfOut:
    """Simulate a hypothetical against today's plan. Nothing is stored."""
    return await whatif.what_if(db, user, data)


@router.post("/planner/replan", response_model=ReplanCheckOut)
async def replan_now(user: CurrentUser, db: DB) -> ReplanCheckOut:
    """Run the background re-planning check now: find missed sessions and sessions that
    clash with the calendar, and prepare (never apply) a proposal for them."""
    return await replan.check_user(db, user)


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
