from fastapi import APIRouter, Query

from app.modules.analytics import service
from app.modules.analytics.schemas import AnalyticsOut
from app.modules.auth.deps import DB, CurrentUser

router = APIRouter(tags=["analytics"])


@router.get("/analytics", response_model=AnalyticsOut)
async def analytics(user: CurrentUser, db: DB, weeks: int = Query(12, ge=4, le=52)) -> AnalyticsOut:
    """Cross-domain analytics over the last `weeks` weeks (this one included)."""
    return await service.analytics(db, user, weeks)
