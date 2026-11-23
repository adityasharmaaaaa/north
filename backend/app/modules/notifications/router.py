import uuid

from fastapi import APIRouter, Query, Request, Response

from app.modules.auth.deps import DB, CurrentUser
from app.modules.notifications import service
from app.modules.notifications.schemas import (
    CheckOut,
    DeviceOut,
    NotificationList,
    PrefsIn,
    PrefsOut,
    SubscriptionIn,
    TestIn,
    TestOut,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationList)
async def list_notifications(
    user: CurrentUser, db: DB, unread: bool = False, limit: int = Query(30, ge=1, le=100)
) -> NotificationList:
    return await service.list_notifications(db, user.id, unread_only=unread, limit=limit)


@router.post("/{notification_id}/read", status_code=204)
async def mark_read(notification_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.mark_read(db, user.id, notification_id)
    return Response(status_code=204)


@router.post("/read-all", status_code=204)
async def mark_all_read(user: CurrentUser, db: DB) -> Response:
    await service.mark_read(db, user.id, None)
    return Response(status_code=204)


@router.post("/check", response_model=CheckOut)
async def check_now(user: CurrentUser, db: DB) -> CheckOut:
    """Run the reminder rules for you now (the job does this every 5 minutes)."""
    return await service.run_user(db, user)


@router.get("/prefs", response_model=PrefsOut)
async def get_prefs(user: CurrentUser, db: DB) -> PrefsOut:
    return await service.prefs_out(db, user)


@router.patch("/prefs", response_model=PrefsOut)
async def update_prefs(data: PrefsIn, user: CurrentUser, db: DB) -> PrefsOut:
    return await service.update_prefs(db, user, data)


@router.get("/devices", response_model=list[DeviceOut])
async def list_devices(user: CurrentUser, db: DB) -> list[DeviceOut]:
    return await service.list_devices(db, user.id)


@router.post("/devices", response_model=DeviceOut, status_code=201)
async def subscribe(data: SubscriptionIn, request: Request, user: CurrentUser, db: DB) -> DeviceOut:
    return await service.subscribe(db, user, data, request.headers.get("user-agent"))


@router.delete("/devices/{device_id}", status_code=204)
async def remove_device(device_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.remove_device(db, user, device_id)
    return Response(status_code=204)


@router.post("/test", response_model=TestOut)
async def send_test(data: TestIn, user: CurrentUser, db: DB) -> TestOut:
    return await service.send_test(db, user, data.channel)
