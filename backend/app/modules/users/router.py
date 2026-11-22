import uuid

from fastapi import APIRouter, Response, status

from app.modules.auth.deps import DB, CurrentUser
from app.modules.users import service
from app.modules.users.schemas import (
    AreaIn,
    AreaOut,
    AreaPatch,
    AvailabilityPut,
    AvailabilityWindowOut,
    ProfilePatch,
    SettingsOut,
    SettingsPatch,
    TagIn,
    TagOut,
    UserOut,
)

router = APIRouter(tags=["me"])


@router.get("/me", response_model=UserOut)
async def get_me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.patch("/me", response_model=UserOut)
async def patch_me(patch: ProfilePatch, user: CurrentUser, db: DB) -> UserOut:
    return UserOut.model_validate(await service.update_profile(db, user, patch))


@router.get("/me/settings", response_model=SettingsOut)
async def get_settings(user: CurrentUser, db: DB) -> SettingsOut:
    return SettingsOut.model_validate(await service.get_settings(db, user.id))


@router.patch("/me/settings", response_model=SettingsOut)
async def patch_settings(patch: SettingsPatch, user: CurrentUser, db: DB) -> SettingsOut:
    return SettingsOut.model_validate(await service.update_settings(db, user.id, patch))


@router.get("/me/availability", response_model=list[AvailabilityWindowOut])
async def get_availability(user: CurrentUser, db: DB) -> list[AvailabilityWindowOut]:
    rows = await service.get_availability(db, user.id)
    return [AvailabilityWindowOut.model_validate(r) for r in rows]


@router.put("/me/availability", response_model=list[AvailabilityWindowOut])
async def put_availability(
    body: AvailabilityPut, user: CurrentUser, db: DB
) -> list[AvailabilityWindowOut]:
    rows = await service.replace_availability(db, user.id, body.windows)
    return [AvailabilityWindowOut.model_validate(r) for r in rows]


@router.get("/areas", response_model=list[AreaOut], tags=["areas"])
async def list_areas(user: CurrentUser, db: DB) -> list[AreaOut]:
    return [AreaOut.model_validate(a) for a in await service.list_areas(db, user.id)]


@router.post("/areas", response_model=AreaOut, status_code=201, tags=["areas"])
async def create_area(data: AreaIn, user: CurrentUser, db: DB) -> AreaOut:
    return AreaOut.model_validate(await service.create_area(db, user.id, data))


@router.patch("/areas/{area_id}", response_model=AreaOut, tags=["areas"])
async def patch_area(area_id: uuid.UUID, patch: AreaPatch, user: CurrentUser, db: DB) -> AreaOut:
    return AreaOut.model_validate(await service.update_area(db, user.id, area_id, patch))


@router.delete("/areas/{area_id}", status_code=204, tags=["areas"])
async def delete_area(area_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_area(db, user.id, area_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/tags", response_model=list[TagOut], tags=["tags"])
async def list_tags(user: CurrentUser, db: DB) -> list[TagOut]:
    return [TagOut.model_validate(t) for t in await service.list_tags(db, user.id)]


@router.post("/tags", response_model=TagOut, status_code=201, tags=["tags"])
async def create_tag(data: TagIn, user: CurrentUser, db: DB) -> TagOut:
    return TagOut.model_validate(await service.create_tag(db, user.id, data))


@router.delete("/tags/{tag_id}", status_code=204, tags=["tags"])
async def delete_tag(tag_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_tag(db, user.id, tag_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
