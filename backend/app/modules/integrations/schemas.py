import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.modules.integrations.models import GitHubItemKind, IntegrationStatus, Provider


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


# --- GitHub (P6.3) -----------------------------------------------------------------------


class GitHubConnectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=300)


class GitHubRepoOut(BaseModel):
    full_name: str
    html_url: str
    private: bool
    # Set when linked.
    link_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    last_synced_at: datetime | None = None


class GitHubLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=3, max_length=200)
    project_id: uuid.UUID | None = None


class GitHubLinkPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: uuid.UUID | None


class GitHubItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    repo: str = ""
    kind: GitHubItemKind
    key: str
    title: str
    state: str | None
    url: str
    occurred_at: datetime
    task_id: uuid.UUID | None


class WeekCount(BaseModel):
    week_start: date
    commits: int


class GitHubActivityOut(BaseModel):
    repos: list[GitHubRepoOut]
    commits_per_week: list[WeekCount]
    open_prs: list[GitHubItemOut]
    open_issues: list[GitHubItemOut]
    recent_commits: list[GitHubItemOut]


class GitHubSyncOut(BaseModel):
    status: IntegrationStatus
    repos: int
    new_items: int
    tasks_closed: int
    tasks_reopened: int
    errors: list[str]
