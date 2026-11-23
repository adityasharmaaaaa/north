from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class Check(BaseModel):
    name: str
    level: Literal["ok", "warn", "fail"]
    detail: str


class JobOut(BaseModel):
    job: str
    every: str
    last_run_at: datetime | None
    last_ok_at: datetime | None
    last_ok: bool | None
    last_detail: dict[str, Any] | None
    runs_24h: int
    failures_24h: int


class ErrorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    at: datetime
    method: str
    path: str
    exc_type: str
    message: str
    request_id: str | None


class SystemStatus(BaseModel):
    level: Literal["ok", "warn", "fail"]
    checks: list[Check]
    jobs: list[JobOut]
    errors: list[ErrorOut]
    versions: dict[str, str]
