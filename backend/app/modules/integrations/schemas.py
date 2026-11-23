from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.modules.integrations.models import IntegrationStatus, Provider


class IntegrationOut(BaseModel):
    provider: Provider
    # What the server can do: Google needs an OAuth client, both need ENCRYPTION_KEY.
    available: bool
    connected: bool
    account: str | None = None
    status: IntegrationStatus | None = None
    last_sync_at: datetime | None = None
    last_error: str | None = None


class GoogleCalendarOut(BaseModel):
    id: str
    summary: str
    primary: bool
    synced: bool
    color: str | None = None


class GoogleSettingsOut(BaseModel):
    calendars: list[GoogleCalendarOut]
    default_calendar: str | None
    push_new: bool
    work_blocks: bool


class GoogleSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    synced: list[str] | None = None
    default_calendar: str | None = None
    push_new: bool | None = None
    work_blocks: bool | None = None


class SyncOut(BaseModel):
    # `revoked` when Google refused the connection: reconnect from Settings.
    status: IntegrationStatus
    pushed: int
    pulled: int
    deleted: int
    conflicts: int
    skipped: int
    errors: list[str]


class ConnectOut(BaseModel):
    url: str
