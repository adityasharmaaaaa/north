import uuid

from fastapi import APIRouter, Query, Response

from app.modules.auth.deps import DB, CurrentUser
from app.modules.learning import analytics, review, service
from app.modules.learning.models import CardSource
from app.modules.learning.schemas import (
    CardBatch,
    CardCreate,
    CardOut,
    CardPatch,
    LearningAnalytics,
    Move,
    NextTopic,
    PrerequisiteIn,
    QueueCard,
    ResourceCreate,
    ResourceOut,
    ResourcePatch,
    ReviewIn,
    ReviewQueue,
    ReviewSummary,
    RevisionComplete,
    RevisionOut,
    SubjectCreate,
    SubjectDetail,
    SubjectOut,
    SubjectPatch,
    TopicCreate,
    TopicDetail,
    TopicMove,
    TopicPatch,
    TopicRef,
)
from app.shared.enums import Actor

router = APIRouter(tags=["learning"])


# --- subjects --------------------------------------------------------------------------


@router.get("/subjects", response_model=list[SubjectOut])
async def list_subjects(
    user: CurrentUser, db: DB, include_archived: bool = False
) -> list[SubjectOut]:
    return await service.list_subjects(db, user, include_archived=include_archived)


@router.post("/subjects", response_model=SubjectDetail, status_code=201)
async def create_subject(data: SubjectCreate, user: CurrentUser, db: DB) -> SubjectDetail:
    s = await service.create_subject(db, user, data)
    return await service.subject_detail(db, user, s.id)


@router.get("/subjects/{subject_id}", response_model=SubjectDetail)
async def get_subject(subject_id: uuid.UUID, user: CurrentUser, db: DB) -> SubjectDetail:
    return await service.subject_detail(db, user, subject_id)


@router.patch("/subjects/{subject_id}", response_model=SubjectDetail)
async def patch_subject(
    subject_id: uuid.UUID, patch: SubjectPatch, user: CurrentUser, db: DB
) -> SubjectDetail:
    await service.update_subject(db, user, subject_id, patch)
    return await service.subject_detail(db, user, subject_id)


@router.post("/subjects/{subject_id}/move", response_model=list[SubjectOut])
async def move_subject(
    subject_id: uuid.UUID, body: Move, user: CurrentUser, db: DB
) -> list[SubjectOut]:
    await service.move_subject(db, user, subject_id, body)
    return await service.list_subjects(db, user, include_archived=True)


@router.delete("/subjects/{subject_id}", status_code=204)
async def delete_subject(subject_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_subject(db, user, subject_id)
    return Response(status_code=204)


# --- topics ----------------------------------------------------------------------------


@router.get("/topics", response_model=list[TopicRef])
async def search_topics(
    user: CurrentUser,
    db: DB,
    subject_id: uuid.UUID | None = None,
    q: str | None = Query(None, max_length=200),
    include_completed: bool = True,
    limit: int = Query(50, ge=1, le=200),
) -> list[TopicRef]:
    return await service.search_topics(
        db, user, subject_id=subject_id, q=q, include_completed=include_completed, limit=limit
    )


@router.post("/subjects/{subject_id}/topics", response_model=TopicDetail, status_code=201)
async def create_topic(
    subject_id: uuid.UUID, data: TopicCreate, user: CurrentUser, db: DB
) -> TopicDetail:
    t = await service.create_topic(db, user, subject_id, data)
    return await service.topic_detail(db, user, t.id)


@router.get("/topics/{topic_id}", response_model=TopicDetail)
async def get_topic(topic_id: uuid.UUID, user: CurrentUser, db: DB) -> TopicDetail:
    return await service.topic_detail(db, user, topic_id)


@router.patch("/topics/{topic_id}", response_model=TopicDetail)
async def patch_topic(
    topic_id: uuid.UUID, patch: TopicPatch, user: CurrentUser, db: DB
) -> TopicDetail:
    await service.update_topic(db, user, topic_id, patch)
    return await service.topic_detail(db, user, topic_id)


@router.post("/topics/{topic_id}/move", response_model=TopicDetail)
async def move_topic(
    topic_id: uuid.UUID, body: TopicMove, user: CurrentUser, db: DB
) -> TopicDetail:
    await service.move_topic(db, user, topic_id, body)
    return await service.topic_detail(db, user, topic_id)


@router.delete("/topics/{topic_id}", status_code=204)
async def delete_topic(topic_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_topic(db, user, topic_id)
    return Response(status_code=204)


@router.post("/topics/{topic_id}/prerequisites", response_model=TopicDetail, status_code=201)
async def add_prerequisite(
    topic_id: uuid.UUID, body: PrerequisiteIn, user: CurrentUser, db: DB
) -> TopicDetail:
    await service.add_prerequisite(db, user, topic_id, body.prerequisite_id)
    return await service.topic_detail(db, user, topic_id)


@router.delete("/topics/{topic_id}/prerequisites/{prerequisite_id}", status_code=204)
async def remove_prerequisite(
    topic_id: uuid.UUID, prerequisite_id: uuid.UUID, user: CurrentUser, db: DB
) -> Response:
    await service.remove_prerequisite(db, user, topic_id, prerequisite_id)
    return Response(status_code=204)


@router.get("/learning/analytics", response_model=LearningAnalytics)
async def learning_analytics(
    user: CurrentUser, db: DB, weeks: int = Query(default=12, ge=1, le=52)
) -> LearningAnalytics:
    """Hours per subject, topics completed, confidence, retention, adherence, consistency."""
    return await analytics.analytics(db, user, weeks)


@router.get("/learning/next", response_model=list[NextTopic])
async def next_up(user: CurrentUser, db: DB, limit: int = Query(6, ge=1, le=30)) -> list[NextTopic]:
    """What to study next: ready topics ordered by subject, confidence and staleness."""
    return await service.next_up(db, user, limit=limit)


# --- resources -------------------------------------------------------------------------


@router.post("/subjects/{subject_id}/resources", response_model=ResourceOut, status_code=201)
async def create_resource(
    subject_id: uuid.UUID, data: ResourceCreate, user: CurrentUser, db: DB
) -> ResourceOut:
    return ResourceOut.model_validate(await service.create_resource(db, user, subject_id, data))


@router.patch("/resources/{resource_id}", response_model=ResourceOut)
async def patch_resource(
    resource_id: uuid.UUID, patch: ResourcePatch, user: CurrentUser, db: DB
) -> ResourceOut:
    return ResourceOut.model_validate(await service.update_resource(db, user, resource_id, patch))


@router.delete("/resources/{resource_id}", status_code=204)
async def delete_resource(resource_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_resource(db, user, resource_id)
    return Response(status_code=204)


# --- spaced repetition -----------------------------------------------------------------


@router.post("/topics/{topic_id}/cards", response_model=CardOut, status_code=201)
async def create_card(topic_id: uuid.UUID, data: CardCreate, user: CurrentUser, db: DB) -> CardOut:
    return CardOut.model_validate((await review.create_cards(db, user, topic_id, [data]))[0])


@router.post("/topics/{topic_id}/cards/batch", response_model=list[CardOut], status_code=201)
async def create_cards(
    topic_id: uuid.UUID, body: CardBatch, user: CurrentUser, db: DB
) -> list[CardOut]:
    """Save several cards at once, e.g. approved AI drafts (`source: ai`)."""
    actor = Actor.ai if body.source == CardSource.ai else Actor.user
    cards = await review.create_cards(
        db, user, topic_id, body.cards, body.source, body.ai_run_id, actor
    )
    return [CardOut.model_validate(c) for c in cards]


@router.patch("/cards/{card_id}", response_model=CardOut)
async def patch_card(card_id: uuid.UUID, patch: CardPatch, user: CurrentUser, db: DB) -> CardOut:
    return CardOut.model_validate(await review.update_card(db, user, card_id, patch))


@router.delete("/cards/{card_id}", status_code=204)
async def delete_card(card_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await review.delete_card(db, user, card_id)
    return Response(status_code=204)


@router.get("/learning/review/queue", response_model=ReviewQueue)
async def review_queue(user: CurrentUser, db: DB, topic_id: uuid.UUID | None = None) -> ReviewQueue:
    """Cards due by the end of today, most overdue first (optionally one topic's)."""
    return await review.queue(db, user, topic_id)


@router.post("/cards/{card_id}/review", response_model=QueueCard)
async def review_card(card_id: uuid.UUID, body: ReviewIn, user: CurrentUser, db: DB) -> QueueCard:
    return await review.review_card(db, user, card_id, body.rating)


@router.get("/learning/review", response_model=ReviewSummary)
async def review_summary(user: CurrentUser, db: DB) -> ReviewSummary:
    """Due today: card count, revisions due and coming up, weak concepts. Also makes sure
    revisions coming due have their Revise task."""
    return await review.summary(db, user)


@router.post("/revisions/{revision_id}/complete", response_model=RevisionOut)
async def complete_revision(
    revision_id: uuid.UUID, body: RevisionComplete, user: CurrentUser, db: DB
) -> RevisionOut:
    """Rate recall (1 to 5) for a revision; completes its Revise task, returns the next one."""
    return await review.complete_revision(db, user, revision_id, body.recall)
