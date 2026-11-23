from urllib.parse import urlencode

from fastapi import APIRouter, Response
from fastapi.responses import RedirectResponse

from app.core.errors import AppError
from app.modules.auth.deps import DB, CurrentUser
from app.modules.integrations import service
from app.modules.integrations.models import Provider
from app.modules.integrations.schemas import (
    ConnectOut,
    GoogleSettingsIn,
    GoogleSettingsOut,
    IntegrationOut,
    SyncOut,
)

router = APIRouter(prefix="/integrations", tags=["integrations"])


@router.get("", response_model=list[IntegrationOut])
async def list_integrations(user: CurrentUser, db: DB) -> list[IntegrationOut]:
    return await service.list_integrations(db, user.id)


@router.post("/google/connect", response_model=ConnectOut)
async def google_connect(user: CurrentUser) -> ConnectOut:
    """Where to send the browser to grant calendar access."""
    return ConnectOut(url=service.google_connect_url(user))


@router.get("/google/callback", include_in_schema=False)
async def google_callback(
    user: CurrentUser,
    db: DB,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """Google redirects the browser here; we land it back on Settings with the outcome."""
    result = {"integration": "google"}
    if error or not code or not state:
        result["error"] = error or "cancelled"
    else:
        try:
            await service.google_callback(db, user, code, state)
            result["status"] = "connected"
        except AppError as exc:
            result["error"] = exc.code
    return RedirectResponse(f"/settings?{urlencode(result)}#integrations", status_code=303)


@router.get("/google/settings", response_model=GoogleSettingsOut)
async def google_settings(user: CurrentUser, db: DB) -> GoogleSettingsOut:
    return await service.google_settings(db, user)


@router.patch("/google/settings", response_model=GoogleSettingsOut)
async def update_google_settings(
    data: GoogleSettingsIn, user: CurrentUser, db: DB
) -> GoogleSettingsOut:
    return await service.update_google_settings(db, user, data)


@router.post("/google/sync", response_model=SyncOut)
async def google_sync(user: CurrentUser, db: DB) -> SyncOut:
    return await service.google_sync(db, user)


@router.delete("/{provider}", status_code=204)
async def disconnect(provider: Provider, user: CurrentUser, db: DB) -> Response:
    await service.disconnect(db, user, provider)
    return Response(status_code=204)
