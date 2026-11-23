from functools import lru_cache
from pathlib import Path
from typing import Literal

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
    # Knowledge index (P5.2). Uploaded files live on disk under DATA_DIR/documents (back it up
    # beside pg_dump). Embeddings run locally with fastembed; `hash` is a deterministic
    # lexical stand-in for tests and machines that can't download the model.
    data_dir: Path = Path("data")
    max_upload_mb: int = Field(default=25, ge=1, le=200)
    embedder: Literal["fastembed", "hash"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    # Assistant (P5.3). Per-turn limits on the tool loop.
    assistant_model: str = "claude-opus-5-5"
    assistant_max_tool_calls: int = Field(default=8, ge=1, le=20)
    # Per model call (thinking included), and across every call of one turn.
    assistant_max_tokens: int = Field(default=16000, ge=1000, le=64000)
    assistant_turn_token_budget: int = Field(default=200_000, ge=10_000)
    assistant_timeout_seconds: float = 120.0
    # Notifications (P6.1). Web Push keys come from `make vapid`; without them push is off.
    # Email goes over SMTP (e.g. Gmail with an app password); without a host it is off.
    vapid_public_key: str | None = None
    vapid_private_key: SecretStr | None = None
    vapid_subject: str = "mailto:admin@localhost"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None
    smtp_starttls: bool = True
    # Links in emails point here.
    public_url: str = "http://localhost:3000"
    # Integrations (P6.2, P6.3). Credentials are encrypted at rest with ENCRYPTION_KEY
    # (`make encryption-key`). Google needs an OAuth client (Web application) whose redirect
    # URI is GOOGLE_REDIRECT_URI.
    encryption_key: SecretStr | None = None
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_redirect_uri: str = "http://localhost:3000/api/v1/integrations/google/callback"
    # Monitoring (P6.6): where scripts/backup.sh writes, to report the last backup's age.
    backup_dir: Path = Path("../backups")
    # End-to-end tests only: a JSON file of scripted replies instead of Claude (never in
    # production). See assistant/model.py ScriptedAssistant.
    assistant_script: Path | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
