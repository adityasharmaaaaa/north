"""Quick find for the command palette (P6.4). Every module ranks its own titles
(`quick_find`); this merges them: best match first, then most recently touched. With no
text, the most recently touched items of each kind."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.goals import service as goals
from app.modules.habits import service as habits
from app.modules.learning import service as learning
from app.modules.notes import service as notes
from app.modules.projects import service as projects
from app.modules.search.schemas import SearchItem, SearchOut
from app.modules.tasks import service as tasks
from app.shared.quickfind import Found

FINDERS = {
    "task": tasks.quick_find,
    "goal": goals.quick_find,
    "project": projects.quick_find,
    "note": notes.quick_find,
    "topic": learning.quick_find,
    "habit": habits.quick_find,
}
RECENT_PER_KIND = 3


async def search(db: AsyncSession, user_id: uuid.UUID, q: str, limit: int = 20) -> SearchOut:
    q = " ".join(q.split())[:100]
    per_kind = limit if q else RECENT_PER_KIND
    found: list[Found] = []
    for find in FINDERS.values():
        found.extend(await find(db, user_id, q, per_kind))
    found.sort(
        key=lambda f: (-f.score, -f.updated_at.timestamp()) if q else (-f.updated_at.timestamp(),)
    )
    return SearchOut(
        query=q,
        items=[
            SearchItem(kind=f.kind, id=f.id, title=f.title, subtitle=f.subtitle, href=f.href)
            for f in found[:limit]
        ],
    )
