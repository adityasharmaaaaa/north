import uuid
from datetime import date

from fastapi import APIRouter, Query, Response

from app.modules.auth.deps import DB, CurrentUser
from app.modules.tasks import service
from app.modules.tasks.schemas import (
    DependencyIn,
    TaskCreate,
    TaskDetail,
    TaskMove,
    TaskOrder,
    TaskOut,
    TaskPatch,
)
from app.shared.enums import Priority, TaskKind, TaskStatus
from app.shared.schemas import Page

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=Page[TaskOut])
async def list_tasks(
    user: CurrentUser,
    db: DB,
    status: list[TaskStatus] | None = Query(None),
    priority: list[Priority] | None = Query(None),
    goal_id: uuid.UUID | None = None,
    milestone_id: uuid.UUID | None = None,
    area_id: uuid.UUID | None = None,
    topic_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    kind: TaskKind | None = None,
    tag: uuid.UUID | None = Query(None, description="Tag id"),
    parent_id: uuid.UUID | None = None,
    top_level: bool = False,
    due_from: date | None = Query(None, description="Local date, inclusive"),
    due_to: date | None = Query(None, description="Local date, inclusive"),
    overdue: bool | None = None,
    q: str | None = Query(None, max_length=200),
    include_completed: bool = False,
    order: TaskOrder = "sort",
    cursor: str | None = None,
    limit: int = Query(100, ge=1, le=500),
) -> Page[TaskOut]:
    items, next_cursor = await service.list_tasks(
        db,
        user,
        status=status,
        priority=[p.value for p in priority] if priority else None,
        goal_id=goal_id,
        milestone_id=milestone_id,
        area_id=area_id,
        topic_id=topic_id,
        project_id=project_id,
        kind=kind,
        tag_id=tag,
        parent_id=parent_id,
        top_level=top_level,
        due_from=due_from,
        due_to=due_to,
        overdue=overdue,
        q=q,
        include_completed=include_completed,
        order=order,
        cursor=cursor,
        limit=limit,
    )
    return Page[TaskOut](items=items, next_cursor=next_cursor)


@router.get("/history", response_model=list[TaskOut])
async def task_history(
    user: CurrentUser,
    db: DB,
    start: date = Query(alias="from"),
    end: date = Query(alias="to"),
) -> list[TaskOut]:
    return await service.history(db, user, start, end)


@router.post("", response_model=TaskDetail, status_code=201)
async def create_task(data: TaskCreate, user: CurrentUser, db: DB) -> TaskDetail:
    task = await service.create_task(db, user, data)
    return await service.task_detail(db, user, task.id)


@router.get("/{task_id}", response_model=TaskDetail)
async def get_task(task_id: uuid.UUID, user: CurrentUser, db: DB) -> TaskDetail:
    return await service.task_detail(db, user, task_id)


@router.patch("/{task_id}", response_model=TaskDetail)
async def patch_task(task_id: uuid.UUID, patch: TaskPatch, user: CurrentUser, db: DB) -> TaskDetail:
    await service.update_task(db, user, task_id, patch)
    return await service.task_detail(db, user, task_id)


@router.delete("/{task_id}", status_code=204)
async def delete_task(task_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_task(db, user, task_id)
    return Response(status_code=204)


@router.post("/{task_id}/move", response_model=TaskDetail)
async def move_task(task_id: uuid.UUID, body: TaskMove, user: CurrentUser, db: DB) -> TaskDetail:
    await service.move_task(db, user, task_id, body)
    return await service.task_detail(db, user, task_id)


@router.post("/{task_id}/dependencies", response_model=TaskDetail, status_code=201)
async def add_dependency(
    task_id: uuid.UUID, body: DependencyIn, user: CurrentUser, db: DB
) -> TaskDetail:
    await service.add_dependency(db, user, task_id, body.depends_on_task_id)
    return await service.task_detail(db, user, task_id)


@router.delete("/{task_id}/dependencies/{dep_id}", status_code=204)
async def remove_dependency(
    task_id: uuid.UUID, dep_id: uuid.UUID, user: CurrentUser, db: DB
) -> Response:
    await service.remove_dependency(db, user, task_id, dep_id)
    return Response(status_code=204)
