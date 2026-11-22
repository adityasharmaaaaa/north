import uuid

from fastapi import APIRouter, Query, Response

from app.modules.auth.deps import DB, CurrentUser
from app.modules.learning import service
from app.modules.learning.schemas import (
    Move,
    NextTopic,
    PrerequisiteIn,
    ResourceCreate,
    ResourceOut,
    ResourcePatch,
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
