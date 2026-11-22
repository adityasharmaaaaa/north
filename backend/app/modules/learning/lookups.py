"""Owner-checked lookups shared by the learning services (core and review)."""

import uuid

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFound
from app.modules.learning.models import Subject, Topic
from app.modules.learning.schemas import TopicRef


async def get_subject(db: AsyncSession, user_id: uuid.UUID, subject_id: uuid.UUID) -> Subject:
    s = await db.get(Subject, subject_id)
    if s is None or s.user_id != user_id:
        raise NotFound("Subject not found.", code="subject_not_found")
    return s


async def get_topic(db: AsyncSession, user_id: uuid.UUID, topic_id: uuid.UUID) -> Topic:
    t = await db.get(Topic, topic_id)
    if t is None or t.user_id != user_id:
        raise NotFound("Topic not found.", code="topic_not_found")
    return t


async def topic_refs(db: AsyncSession, user_id: uuid.UUID, ids: set[uuid.UUID]) -> list[TopicRef]:
    """Refs for the user's topics among `ids`, in subject then tree-position order."""
    if not ids:
        return []
    rows = await db.execute(
        sa.select(Topic, Subject.name)
        .join(Subject, Subject.id == Topic.subject_id)
        .where(Topic.user_id == user_id, Topic.id.in_(ids))
        .order_by(Subject.position, Topic.position, Topic.id)
    )
    out = []
    for topic, subject_name in rows:
        ref = TopicRef.model_validate(topic)
        ref.subject_name = subject_name
        out.append(ref)
    return out
