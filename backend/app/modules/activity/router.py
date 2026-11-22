import uuid

from fastapi import APIRouter, Query

from app.modules.activity import service
from app.modules.activity.schemas import ActivityOut
from app.modules.auth.deps import DB, CurrentUser
from app.shared.schemas import Page

router = APIRouter(prefix="/activity", tags=["activity"])


@router.get("", response_model=Page[ActivityOut])
async def list_activity(
    user: CurrentUser,
    db: DB,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=200),
) -> Page[ActivityOut]:
    rows, next_cursor = await service.list_activity(
        db, user.id, entity_type=entity_type, entity_id=entity_id, cursor=cursor, limit=limit
    )
    return Page[ActivityOut](
        items=[ActivityOut.model_validate(r) for r in rows], next_cursor=next_cursor
    )
