from fastapi import APIRouter

from app.modules.auth.deps import DB, CurrentUser
from app.modules.dashboard import service
from app.modules.dashboard.schemas import Layout, TodayOut

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/today", response_model=TodayOut)
async def today(user: CurrentUser, db: DB) -> TodayOut:
    return await service.today(db, user)


@router.get("/layout", response_model=Layout)
async def get_layout(user: CurrentUser, db: DB) -> Layout:
    return await service.get_layout(db, user.id)


@router.put("/layout", response_model=Layout)
async def put_layout(layout: Layout, user: CurrentUser, db: DB) -> Layout:
    return await service.set_layout(db, user.id, layout)
