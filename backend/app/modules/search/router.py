from fastapi import APIRouter, Query

from app.modules.auth.deps import DB, CurrentUser
from app.modules.search import service
from app.modules.search.schemas import SearchOut

router = APIRouter(tags=["search"])


@router.get("/search", response_model=SearchOut)
async def search(
    user: CurrentUser,
    db: DB,
    q: str = Query("", max_length=100),
    limit: int = Query(20, ge=1, le=50),
) -> SearchOut:
    """Titles of tasks, goals, projects, notes, topics and habits, for the command palette."""
    return await service.search(db, user.id, q, limit)
