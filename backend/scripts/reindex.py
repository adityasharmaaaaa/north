"""Rebuild the knowledge index from notes, journal entries and documents: `make reindex`.

Unchanged chunks keep their vectors, so a second run is quick. Use it after installing, after
changing EMBEDDER/EMBEDDING_MODEL (every chunk is re-embedded), or to drop orphaned chunks."""

import argparse
import asyncio

import sqlalchemy as sa

from app.core.db import get_sessionmaker
from app.models import load_all_models
from app.modules.knowledge import service as knowledge
from app.modules.users.models import User


async def main(email: str | None) -> None:
    load_all_models()
    async with get_sessionmaker()() as db:
        stmt = sa.select(User).order_by(User.created_at)
        if email:
            stmt = stmt.where(User.email == email)
        for user in (await db.scalars(stmt)).all():
            stats = await knowledge.reindex_user(db, user)
            await db.commit()
            print(
                f"{user.email}: {stats.sources} sources, {stats.chunks} chunks, "
                f"{stats.embedded} embedded, {stats.skipped} unchanged, {stats.removed} removed"
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", help="only this user")
    asyncio.run(main(parser.parse_args().email))
