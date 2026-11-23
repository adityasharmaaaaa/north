import uuid
from urllib.parse import urlencode

from fastapi import APIRouter, Query, Response
from fastapi.responses import RedirectResponse

from app.core.errors import AppError
from app.modules.auth.deps import DB, CurrentUser
from app.modules.integrations import service
from app.modules.integrations.models import Provider
from app.modules.integrations.schemas import (
    ConnectOut,
    GitHubActivityOut,
    GitHubConnectIn,
    GitHubItemOut,
    GitHubLinkIn,
    GitHubLinkPatch,
    GitHubRepoOut,
    GitHubSyncOut,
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


@router.post("/github", response_model=IntegrationOut, status_code=201)
async def github_connect(data: GitHubConnectIn, user: CurrentUser, db: DB) -> IntegrationOut:
    """Connect with a fine-grained personal access token (read-only). It is checked against
    GitHub, then stored encrypted; it is never returned."""
    await service.github_connect(db, user, data.token)
    return next(
        i for i in await service.list_integrations(db, user.id) if i.provider == Provider.github
    )


@router.get("/github/repos", response_model=list[GitHubRepoOut])
async def github_repos(user: CurrentUser, db: DB) -> list[GitHubRepoOut]:
    return await service.github_repos(db, user)


@router.post("/github/repos", response_model=GitHubRepoOut, status_code=201)
async def link_repo(data: GitHubLinkIn, user: CurrentUser, db: DB) -> GitHubRepoOut:
    return await service.link_repo(db, user, data)


@router.patch("/github/repos/{link_id}", response_model=GitHubRepoOut)
async def update_repo_link(
    link_id: uuid.UUID, data: GitHubLinkPatch, user: CurrentUser, db: DB
) -> GitHubRepoOut:
    return await service.update_repo_link(db, user, link_id, data)


@router.delete("/github/repos/{link_id}", status_code=204)
async def unlink_repo(link_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.unlink_repo(db, user, link_id)
    return Response(status_code=204)


@router.post("/github/sync", response_model=GitHubSyncOut)
async def github_sync(user: CurrentUser, db: DB) -> GitHubSyncOut:
    return await service.github_sync(db, user)


@router.get("/github/activity", response_model=GitHubActivityOut)
async def github_activity(
    user: CurrentUser,
    db: DB,
    project_id: uuid.UUID | None = None,
    weeks: int = Query(12, ge=1, le=52),
) -> GitHubActivityOut:
    return await service.github_activity(db, user, project_id, weeks)


@router.post("/github/items/{item_id}/task", response_model=GitHubItemOut)
async def issue_to_task(item_id: uuid.UUID, user: CurrentUser, db: DB) -> GitHubItemOut:
    """Make a task from an issue. Closing the issue later completes the task."""
    return await service.issue_to_task(db, user, item_id)


@router.delete("/{provider}", status_code=204)
async def disconnect(provider: Provider, user: CurrentUser, db: DB) -> Response:
    await service.disconnect(db, user, provider)
    return Response(status_code=204)
