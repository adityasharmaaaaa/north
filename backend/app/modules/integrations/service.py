"""Integrations (P6.2 Google Calendar, P6.3 GitHub): connecting, encrypted credentials,
settings and the background sync. Provider details live in `google/` and `github/`."""

import secrets
import time
import uuid
from typing import Any

import sqlalchemy as sa
import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import utcnow
from app.modules.activity import service as activity
from app.modules.calendar import service as calendar
from app.modules.integrations import crypto
from app.modules.integrations.google import api as gapi
from app.modules.integrations.google import sync as gsync
from app.modules.integrations.models import CalendarLink, Integration, IntegrationStatus, Provider
from app.modules.integrations.schemas import (
    GoogleCalendarOut,
    GoogleSettingsIn,
    GoogleSettingsOut,
    IntegrationOut,
    SyncOut,
)
from app.modules.users import service as users
from app.shared.enums import ActivityAction, Actor, EventSource

log = structlog.get_logger()

STATE_MAX_AGE = 600


async def get_integration(
    db: AsyncSession, user_id: uuid.UUID, provider: Provider
) -> Integration | None:
    return await db.scalar(
        sa.select(Integration).where(
            Integration.user_id == user_id, Integration.provider == provider
        )
    )


async def _require(db: AsyncSession, user_id: uuid.UUID, provider: Provider) -> Integration:
    integ = await get_integration(db, user_id, provider)
    if integ is None:
        raise NotFound(
            f"{provider.value.title()} is not connected.", code="integration_not_connected"
        )
    return integ


def _available(provider: Provider) -> bool:
    if not crypto.configured():
        return False
    return gapi.oauth_configured() if provider == Provider.google else True


async def list_integrations(db: AsyncSession, user_id: uuid.UUID) -> list[IntegrationOut]:
    out = []
    for provider in Provider:
        integ = await get_integration(db, user_id, provider)
        out.append(
            IntegrationOut(
                provider=provider,
                available=_available(provider),
                connected=integ is not None,
                account=integ.account if integ else None,
                status=integ.status if integ else None,
                last_sync_at=integ.last_sync_at if integ else None,
                last_error=integ.last_error if integ else None,
            )
        )
    return out


async def _record(
    db: AsyncSession, integ: Integration, action: ActivityAction, changes: Any
) -> None:
    await activity.record(
        db,
        user_id=integ.user_id,
        entity_type="integration",
        entity_id=integ.id,
        action=action,
        actor=Actor.user,
        changes=changes,
    )


# --- Google: connecting ------------------------------------------------------------------


def google_connect_url(user: users.User) -> str:
    state = crypto.seal({"user": str(user.id), "nonce": secrets.token_urlsafe(8)})
    return gapi.auth_url(state)


def _google_api(db: AsyncSession, integ: Integration) -> gapi.CalendarApi:
    """A Calendar client whose token refreshes itself and saves the new one."""

    async def refresh() -> str:
        creds = crypto.unseal(integ.credentials)
        try:
            tokens = await gapi.oauth().refresh(creds["refresh_token"])
        except gapi.Revoked:
            integ.status = IntegrationStatus.revoked
            integ.last_error = "Google no longer accepts this connection. Reconnect it."
            raise
        creds.update(access_token=tokens.access_token, expires_at=tokens.expires_at)
        integ.credentials = crypto.seal(creds)
        return tokens.access_token

    async def token() -> str:
        creds = crypto.unseal(integ.credentials)
        if creds.get("access_token") and float(creds.get("expires_at", 0)) > time.time() + 60:
            return str(creds["access_token"])
        return await refresh()

    return gapi.calendar_api(token, refresh)


async def google_callback(db: AsyncSession, user: users.User, code: str, state: str) -> Integration:
    data = crypto.unseal(state, max_age=STATE_MAX_AGE)
    if data.get("user") != str(user.id):
        raise Unprocessable("This sign-in was started by someone else.", code="invalid_state")
    tokens = await gapi.oauth().exchange(code)
    if not tokens.refresh_token:
        raise Unprocessable(
            "Google didn't grant offline access. Remove the app's access in your Google "
            "account and connect again.",
            code="google_no_refresh_token",
        )
    creds = {
        "access_token": tokens.access_token,
        "refresh_token": tokens.refresh_token,
        "expires_at": tokens.expires_at,
    }
    integ = await get_integration(db, user.id, Provider.google)
    if integ is None:
        integ = Integration(
            user_id=user.id, provider=Provider.google, credentials=crypto.seal(creds)
        )
        db.add(integ)
    else:
        integ.credentials, integ.status, integ.last_error = (
            crypto.seal(creds),
            IntegrationStatus.ok,
            None,
        )
    await db.flush()
    api = _google_api(db, integ)
    cals = await api.list_calendars()
    primary = next((c for c in cals if c.get("primary")), cals[0] if cals else None)
    integ.account = primary["id"] if primary else None
    integ.settings = {
        "default_calendar": primary["id"] if primary else None,
        "push_new": True,
        "work_blocks": True,
        **{k: v for k, v in (integ.settings or {}).items() if k == "work_calendar"},
    }
    if primary and not await _links(db, integ):
        db.add(
            CalendarLink(
                user_id=user.id,
                integration_id=integ.id,
                calendar_id=primary["id"],
                summary=primary.get("summary") or primary["id"],
            )
        )
    await db.flush()
    await _record(
        db,
        integ,
        ActivityAction.created,
        {"provider": [None, "google"], "account": [None, integ.account]},
    )
    return integ


async def _links(db: AsyncSession, integ: Integration) -> list[CalendarLink]:
    rows = await db.scalars(
        sa.select(CalendarLink)
        .where(CalendarLink.integration_id == integ.id)
        .order_by(CalendarLink.summary)
    )
    return list(rows.all())


async def google_settings(db: AsyncSession, user: users.User) -> GoogleSettingsOut:
    integ = await _require(db, user.id, Provider.google)
    linked = {link.calendar_id for link in await _links(db, integ)}
    s = integ.settings or {}
    cals = await _google_api(db, integ).list_calendars()
    return GoogleSettingsOut(
        calendars=[
            GoogleCalendarOut(
                id=c["id"],
                summary=c.get("summaryOverride") or c.get("summary") or c["id"],
                primary=bool(c.get("primary")),
                synced=c["id"] in linked,
                color=c.get("backgroundColor"),
            )
            for c in cals
            if c["id"] != s.get("work_calendar")
        ],
        default_calendar=s.get("default_calendar"),
        push_new=bool(s.get("push_new", True)),
        work_blocks=bool(s.get("work_blocks", True)),
    )


async def update_google_settings(
    db: AsyncSession, user: users.User, data: GoogleSettingsIn
) -> GoogleSettingsOut:
    integ = await _require(db, user.id, Provider.google)
    s = dict(integ.settings or {})
    if data.synced is not None:
        cals = {c["id"]: c for c in await _google_api(db, integ).list_calendars()}
        unknown = [c for c in data.synced if c not in cals]
        if unknown:
            raise Unprocessable("Unknown calendar.", code="unknown_calendar")
        links = {link.calendar_id: link for link in await _links(db, integ)}
        for cal_id in set(data.synced) - set(links):
            db.add(
                CalendarLink(
                    user_id=user.id,
                    integration_id=integ.id,
                    calendar_id=cal_id,
                    summary=cals[cal_id].get("summary") or cal_id,
                )
            )
        for cal_id in set(links) - set(data.synced):
            await calendar.forget_provider(db, user.id, "google", EventSource.google, cal_id)
            await db.delete(links[cal_id])
    if "default_calendar" in data.model_fields_set:
        s["default_calendar"] = data.default_calendar
    if data.push_new is not None:
        s["push_new"] = data.push_new
    if data.work_blocks is not None:
        s["work_blocks"] = data.work_blocks
    integ.settings = s
    await db.flush()
    await _record(
        db, integ, ActivityAction.updated, {"settings": [None, data.model_dump(exclude_unset=True)]}
    )
    return await google_settings(db, user)


async def google_sync(db: AsyncSession, user: users.User) -> SyncOut:
    """Push then pull. A revoked connection is recorded (not raised, which would roll the
    record back) so the background job stops trying until you reconnect."""
    integ = await _require(db, user.id, Provider.google)
    if integ.status == IntegrationStatus.revoked:
        raise Conflict(integ.last_error or "Reconnect Google.", code="integration_revoked")
    stats = gsync.Stats()
    try:
        stats = await gsync.sync(db, user, integ, await _links(db, integ), _google_api(db, integ))
    except gapi.Revoked:
        integ.status = IntegrationStatus.revoked
        integ.last_error = "Google no longer accepts this connection. Reconnect it."
        stats.errors.append(integ.last_error)
    else:
        integ.status = IntegrationStatus.error if stats.errors else IntegrationStatus.ok
        integ.last_error = "; ".join(stats.errors)[:500] or None
    integ.last_sync_at = utcnow()
    await db.flush()
    return SyncOut(
        status=integ.status,
        pushed=stats.pushed,
        pulled=stats.pulled,
        deleted=stats.deleted,
        conflicts=stats.conflicts,
        skipped=stats.skipped,
        errors=stats.errors,
    )


async def disconnect(db: AsyncSession, user: users.User, provider: Provider) -> None:
    integ = await _require(db, user.id, provider)
    if provider == Provider.google:
        await calendar.forget_provider(db, user.id, "google", EventSource.google)
        try:
            creds = crypto.unseal(integ.credentials)
            await gapi.oauth().revoke(creds.get("refresh_token") or creds.get("access_token", ""))
        except Exception:  # best effort: the token may already be gone
            log.info("google.revoke_failed")
    await _record(db, integ, ActivityAction.deleted, {"provider": [provider.value, None]})
    await db.delete(integ)
    await db.flush()


async def run_all(sessionmaker: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    """The background sync: every connected, healthy Google account."""
    stats = {"accounts": 0, "errors": 0}
    async with sessionmaker() as db:
        rows = (
            await db.execute(
                sa.select(Integration.user_id).where(
                    Integration.provider == Provider.google,
                    Integration.status != IntegrationStatus.revoked,
                )
            )
        ).all()
    for (user_id,) in rows:
        stats["accounts"] += 1
        try:
            async with sessionmaker() as db, db.begin():
                user = await users.get_user(db, user_id)
                if user is not None:
                    await google_sync(db, user)
        except Exception:
            stats["errors"] += 1
            log.exception("google.sync_failed", user_id=str(user_id))
    return stats
