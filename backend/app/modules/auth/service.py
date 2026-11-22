import uuid
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import Forbidden, TooManyRequests, Unauthorized
from app.core.security import hash_password, hash_token, new_session_token, verify_password
from app.modules.auth.models import AuthSession
from app.modules.auth.ratelimit import SlidingWindowLimiter
from app.modules.auth.schemas import LoginIn, RegisterIn
from app.modules.users import service as users

_settings = get_settings()
login_limiter = SlidingWindowLimiter(
    _settings.login_rate_limit_attempts, _settings.login_rate_limit_window_seconds
)
# Refresh last_seen_at at most this often to avoid a write on every request.
_LAST_SEEN_RESOLUTION = timedelta(minutes=5)


async def register(db: AsyncSession, data: RegisterIn) -> users.User:
    if not get_settings().allow_signup:
        raise Forbidden("Signup is disabled on this deployment.", code="signup_disabled")
    return await users.create_user(
        db,
        email=data.email,
        password_hash=hash_password(data.password),
        display_name=data.display_name or data.email.split("@")[0],
        timezone=data.timezone,
    )


async def authenticate(db: AsyncSession, data: LoginIn, ip: str | None) -> users.User:
    key = f"{ip or '-'}|{data.email.lower()}"
    if login_limiter.is_limited(key):
        raise TooManyRequests("Too many login attempts. Try again later.")
    user = await users.get_user_by_email(db, data.email)
    if not verify_password(user.password_hash if user else None, data.password) or user is None:
        login_limiter.hit(key)
        raise Unauthorized("Incorrect email or password.", code="invalid_credentials")
    login_limiter.reset(key)
    await users.mark_login(db, user)
    return user


async def create_session(
    db: AsyncSession, user_id: uuid.UUID, *, user_agent: str | None, ip: str | None
) -> tuple[str, AuthSession]:
    token = new_session_token()
    now = datetime.now(UTC)
    session = AuthSession(
        user_id=user_id,
        token_hash=hash_token(token),
        expires_at=now + timedelta(days=get_settings().session_ttl_days),
        last_seen_at=now,
        user_agent=(user_agent or "")[:500] or None,
        ip=ip,
    )
    db.add(session)
    await db.flush()
    return token, session


async def resolve_session(db: AsyncSession, token: str | None) -> users.User | None:
    if not token:
        return None
    now = datetime.now(UTC)
    session = await db.scalar(
        sa.select(AuthSession).where(
            AuthSession.token_hash == hash_token(token),
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
        )
    )
    if session is None:
        return None
    if session.last_seen_at is None or now - session.last_seen_at > _LAST_SEEN_RESOLUTION:
        session.last_seen_at = now
    return await users.get_user(db, session.user_id)


async def revoke_session(db: AsyncSession, token: str | None) -> None:
    if not token:
        return
    await db.execute(
        sa.update(AuthSession)
        .where(AuthSession.token_hash == hash_token(token), AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


async def require_user(db: AsyncSession, token: str | None) -> users.User:
    user = await resolve_session(db, token)
    if user is None:
        raise Unauthorized()
    return user
