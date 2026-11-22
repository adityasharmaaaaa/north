from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: str = "development"
    database_url: str = "postgresql+asyncpg://localhost:5432/command_center"
    # Signup is meant for first-user bootstrap only; turn it off afterwards.
    allow_signup: bool = True
    session_cookie_name: str = "cc_session"
    session_ttl_days: int = 30
    cookie_secure: bool = False
    # Origins allowed to send mutating requests (CSRF defence on top of SameSite=Lax).
    allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    default_timezone: str = "Asia/Kolkata"
    login_rate_limit_attempts: int = 10
    login_rate_limit_window_seconds: int = 900
    log_json: bool = False
    # GoalPilot AI. Server-side only; without a key the AI features report `ai_not_configured`
    # and everything else (including the deterministic planner) keeps working.
    anthropic_api_key: SecretStr | None = None
    goalpilot_model: str = "claude-opus-5-5"
    goalpilot_timeout_seconds: float = 180.0
    # Background jobs (Celery). Redis is the broker; beat runs re-planning on this interval.
    redis_url: str = "redis://localhost:6379/0"
    replan_interval_minutes: int = Field(default=30, ge=5, le=24 * 60)


@lru_cache
def get_settings() -> Settings:
    return Settings()
