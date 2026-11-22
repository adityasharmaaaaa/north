from datetime import date

from fastapi import APIRouter, Query, Response

from app.modules.auth.deps import DB, CurrentUser
from app.modules.journal import service
from app.modules.journal.schemas import (
    INSIGHT_DAYS,
    JournalDay,
    JournalIn,
    JournalInsights,
    JournalListItem,
)

router = APIRouter(prefix="/journal", tags=["journal"])


@router.get("", response_model=list[JournalListItem])
async def list_entries(
    user: CurrentUser,
    db: DB,
    before: date | None = Query(None, description="Entries before this day (paging)"),
    limit: int = Query(30, ge=1, le=366),
) -> list[JournalListItem]:
    return await service.list_entries(db, user, before=before, limit=limit)


@router.get("/insights", response_model=JournalInsights)
async def journal_insights(
    user: CurrentUser, db: DB, days: int = Query(INSIGHT_DAYS, ge=7, le=366)
) -> JournalInsights:
    return await service.insights(db, user, days)


@router.get("/{day}", response_model=JournalDay)
async def get_day(day: date, user: CurrentUser, db: DB) -> JournalDay:
    return await service.journal_day(db, user, day)


@router.put("/{day}", response_model=JournalDay)
async def put_day(day: date, data: JournalIn, user: CurrentUser, db: DB) -> JournalDay:
    await service.put_entry(db, user, day, data)
    return await service.journal_day(db, user, day)


@router.delete("/{day}", status_code=204)
async def delete_day(day: date, user: CurrentUser, db: DB) -> Response:
    await service.delete_entry(db, user, day)
    return Response(status_code=204)
