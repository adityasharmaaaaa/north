import uuid
from datetime import datetime, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.modules.notifications.models import NotificationKind, Urgency


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: NotificationKind
    urgency: Urgency
    title: str
    body: str
    link: str | None
    created_at: datetime
    read_at: datetime | None


class NotificationList(BaseModel):
    items: list[NotificationOut]
    unread: int


class KindPref(BaseModel):
    push: bool
    email: bool


class KindInfo(BaseModel):
    kind: NotificationKind
    label: str
    # Email only goes out for urgent kinds (and the digest); others are push or in-app.
    email_allowed: bool
    push: bool
    email: bool


class PrefsOut(BaseModel):
    push_enabled: bool
    email_enabled: bool
    email: str | None
    digest_enabled: bool
    digest_time: time
    quiet_start: time | None
    quiet_end: time | None
    kinds: list[KindInfo]
    # What the server can do: push needs VAPID keys, email needs SMTP.
    push_available: bool
    email_available: bool
    vapid_public_key: str | None
    devices: int


class PrefsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    push_enabled: bool | None = None
    email_enabled: bool | None = None
    email: EmailStr | None = None
    digest_enabled: bool | None = None
    digest_time: time | None = None
    quiet_start: time | None = None
    quiet_end: time | None = None
    kinds: dict[NotificationKind, KindPref] | None = None


class SubscriptionKeys(BaseModel):
    p256dh: str = Field(min_length=10, max_length=300)
    auth: str = Field(min_length=8, max_length=100)


class SubscriptionIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    endpoint: str = Field(min_length=10, max_length=2000, pattern=r"^https://")
    keys: SubscriptionKeys


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_agent: str | None
    created_at: datetime
    last_ok_at: datetime | None


class TestIn(BaseModel):
    channel: Literal["push", "email"]


class TestOut(BaseModel):
    sent: int
    detail: str


class CheckOut(BaseModel):
    created: int
    pushed: int
    emailed: int
