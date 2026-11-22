from datetime import date
from typing import Literal

from fastapi import APIRouter, Query

from app.modules.auth.deps import DB, CurrentUser
from app.modules.insights import service
from app.modules.insights.models import BriefingKind
from app.modules.insights.schemas import DailyBriefing, Review, ReviewListItem, ReviewRequest

router = APIRouter(prefix="/insights", tags=["insights"])


@router.get("/daily", response_model=DailyBriefing)
async def daily(user: CurrentUser, db: DB) -> DailyBriefing:
    """Today's facts, and the narrative if it has been written."""
    return await service.daily(db, user)


@router.post("/daily/narrative", response_model=DailyBriefing)
async def write_daily(user: CurrentUser, db: DB) -> DailyBriefing:
    """Write (or rewrite) today's narrative with AI. Changes nothing else."""
    return await service.write_daily(db, user)


@router.get("/reviews", response_model=list[ReviewListItem])
async def list_reviews(
    user: CurrentUser,
    db: DB,
    kind: Literal["weekly", "monthly"] | None = None,
    limit: int = Query(default=52, ge=1, le=200),
) -> list[ReviewListItem]:
    """Reviews written so far, newest first."""
    return await service.list_reviews(db, user.id, BriefingKind(kind) if kind else None, limit)


@router.get("/review", response_model=Review)
async def review(
    user: CurrentUser,
    db: DB,
    kind: Literal["weekly", "monthly"] = "weekly",
    day: date | None = Query(default=None, description="Any day in the period"),
) -> Review:
    """A week's or month's facts (default: the latest finished one) and its narrative."""
    return await service.review(db, user, BriefingKind(kind), day)


@router.post("/review/narrative", response_model=Review)
async def write_review(data: ReviewRequest, user: CurrentUser, db: DB) -> Review:
    """Write (or rewrite) a review's narrative with AI. Changes nothing else."""
    return await service.write_review(db, user, BriefingKind(data.kind), data.start)
