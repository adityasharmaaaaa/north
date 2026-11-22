import uuid

from fastapi import APIRouter, Query, Response

from app.modules.auth.deps import DB, CurrentUser
from app.modules.goals import service
from app.modules.goals.schemas import (
    DependencyIn,
    GoalCreate,
    GoalDetail,
    GoalOut,
    GoalPatch,
    MilestoneCreate,
    MilestoneOrder,
    MilestoneOut,
    MilestonePatch,
)
from app.shared.enums import GoalHorizon, GoalStatus

router = APIRouter(tags=["goals"])


@router.get("/goals", response_model=list[GoalOut])
async def list_goals(
    user: CurrentUser,
    db: DB,
    status: list[GoalStatus] | None = Query(None),
    horizon: GoalHorizon | None = None,
    parent_id: uuid.UUID | None = None,
    top_level: bool = False,
    area_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
) -> list[GoalOut]:
    return await service.list_goals(
        db,
        user,
        status=status,
        horizon=horizon,
        parent_id=parent_id,
        top_level=top_level,
        area_id=area_id,
        project_id=project_id,
    )


@router.post("/goals", response_model=GoalDetail, status_code=201)
async def create_goal(data: GoalCreate, user: CurrentUser, db: DB) -> GoalDetail:
    goal = await service.create_goal(db, user, data)
    return await service.goal_detail(db, user, goal.id)


@router.get("/goals/{goal_id}", response_model=GoalDetail)
async def get_goal(goal_id: uuid.UUID, user: CurrentUser, db: DB) -> GoalDetail:
    return await service.goal_detail(db, user, goal_id)


@router.patch("/goals/{goal_id}", response_model=GoalDetail)
async def patch_goal(goal_id: uuid.UUID, patch: GoalPatch, user: CurrentUser, db: DB) -> GoalDetail:
    await service.update_goal(db, user, goal_id, patch)
    return await service.goal_detail(db, user, goal_id)


@router.delete("/goals/{goal_id}", status_code=204)
async def delete_goal(goal_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_goal(db, user, goal_id)
    return Response(status_code=204)


@router.post("/goals/{goal_id}/dependencies", response_model=GoalDetail, status_code=201)
async def add_dependency(
    goal_id: uuid.UUID, body: DependencyIn, user: CurrentUser, db: DB
) -> GoalDetail:
    await service.add_dependency(db, user, goal_id, body.depends_on_goal_id)
    return await service.goal_detail(db, user, goal_id)


@router.delete("/goals/{goal_id}/dependencies/{dep_id}", status_code=204)
async def remove_dependency(
    goal_id: uuid.UUID, dep_id: uuid.UUID, user: CurrentUser, db: DB
) -> Response:
    await service.remove_dependency(db, user, goal_id, dep_id)
    return Response(status_code=204)


@router.post("/goals/{goal_id}/milestones", response_model=MilestoneOut, status_code=201)
async def create_milestone(
    goal_id: uuid.UUID, data: MilestoneCreate, user: CurrentUser, db: DB
) -> MilestoneOut:
    ms = await service.create_milestone(db, user, goal_id, data)
    return next(m for m in await service.list_milestones(db, user, goal_id) if m.id == ms.id)


@router.put("/goals/{goal_id}/milestones/order", response_model=list[MilestoneOut])
async def reorder_milestones(
    goal_id: uuid.UUID, body: MilestoneOrder, user: CurrentUser, db: DB
) -> list[MilestoneOut]:
    await service.reorder_milestones(db, user, goal_id, body.ids)
    return await service.list_milestones(db, user, goal_id)


@router.patch("/milestones/{milestone_id}", response_model=MilestoneOut)
async def patch_milestone(
    milestone_id: uuid.UUID, patch: MilestonePatch, user: CurrentUser, db: DB
) -> MilestoneOut:
    ms = await service.update_milestone(db, user, milestone_id, patch)
    return next(m for m in await service.list_milestones(db, user, ms.goal_id) if m.id == ms.id)


@router.delete("/milestones/{milestone_id}", status_code=204)
async def delete_milestone(milestone_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_milestone(db, user, milestone_id)
    return Response(status_code=204)
