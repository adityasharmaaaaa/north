import uuid

from fastapi import APIRouter, Query, Response

from app.modules.auth.deps import DB, CurrentUser
from app.modules.projects import service
from app.modules.projects.schemas import (
    ProjectCreate,
    ProjectDetail,
    ProjectMove,
    ProjectOut,
    ProjectPatch,
)
from app.shared.enums import ProjectStatus

router = APIRouter(tags=["projects"])


@router.get("/projects", response_model=list[ProjectOut])
async def list_projects(
    user: CurrentUser,
    db: DB,
    status: list[ProjectStatus] | None = Query(None, description="Default: all but archived"),
) -> list[ProjectOut]:
    return await service.list_projects(db, user, status=status)


@router.post("/projects", response_model=ProjectDetail, status_code=201)
async def create_project(data: ProjectCreate, user: CurrentUser, db: DB) -> ProjectDetail:
    p = await service.create_project(db, user, data)
    return await service.project_detail(db, user, p.id)


@router.get("/projects/{project_id}", response_model=ProjectDetail)
async def get_project(project_id: uuid.UUID, user: CurrentUser, db: DB) -> ProjectDetail:
    return await service.project_detail(db, user, project_id)


@router.patch("/projects/{project_id}", response_model=ProjectDetail)
async def update_project(
    project_id: uuid.UUID, patch: ProjectPatch, user: CurrentUser, db: DB
) -> ProjectDetail:
    await service.update_project(db, user, project_id, patch)
    return await service.project_detail(db, user, project_id)


@router.post("/projects/{project_id}/move", response_model=ProjectOut)
async def move_project(
    project_id: uuid.UUID, body: ProjectMove, user: CurrentUser, db: DB
) -> ProjectOut:
    await service.move_project(db, user, project_id, body)
    return await service.project_detail(db, user, project_id)


@router.delete("/projects/{project_id}", status_code=204)
async def delete_project(project_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_project(db, user, project_id)
    return Response(status_code=204)
