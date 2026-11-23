"""Integrations (P6.2 Google Calendar, P6.3 GitHub): connecting, encrypted credentials,
settings and the background sync. Provider details live in `google/` and `github/`."""

import secrets
import time
import uuid
from datetime import date, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa
import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import local_today, utcnow
from app.modules.activity import service as activity
from app.modules.calendar import service as calendar
from app.modules.integrations import crypto
from app.modules.integrations.github import api as github_api
from app.modules.integrations.github import sync as github_sync_mod
from app.modules.integrations.github.api import GitHubApi
from app.modules.integrations.google import api as gapi
from app.modules.integrations.google import sync as gsync
from app.modules.integrations.models import (
    CalendarLink,
    GitHubItem,
    GitHubItemKind,
    GitHubRepo,
    Integration,
    IntegrationStatus,
    Provider,
)
from app.modules.integrations.schemas import (
    GitHubActivityOut,
    GitHubItemOut,
    GitHubLinkIn,
    GitHubLinkPatch,
    GitHubRepoOut,
    GitHubSyncOut,
    GoogleCalendarOut,
    GoogleSettingsIn,
    GoogleSettingsOut,
    IntegrationOut,
    SyncOut,
    WeekCount,
)
from app.modules.projects import service as projects
from app.modules.tasks import service as tasks
from app.modules.tasks.schemas import TaskCreate
from app.modules.users import service as users
from app.shared.enums import ActivityAction, Actor, EventSource, Source, TaskStatus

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


# --- GitHub (P6.3) -----------------------------------------------------------------------


def _github(integ: Integration) -> GitHubApi:
    return github_api.client(crypto.unseal(integ.credentials)["token"])


async def github_connect(db: AsyncSession, user: users.User, token: str) -> Integration:
    """Check the token against GitHub, then store it encrypted."""
    api = github_api.client(token)
    try:
        me = await api.user()
    except github_api.BadToken as exc:
        raise Unprocessable("GitHub rejected that token.", code="github_bad_token") from exc
    sealed = crypto.seal({"token": token})
    integ = await get_integration(db, user.id, Provider.github)
    if integ is None:
        integ = Integration(user_id=user.id, provider=Provider.github, credentials=sealed)
        db.add(integ)
    else:
        integ.credentials, integ.status, integ.last_error = sealed, IntegrationStatus.ok, None
    integ.account = me.get("login")
    await db.flush()
    await _record(
        db,
        integ,
        ActivityAction.created,
        {"provider": [None, "github"], "account": [None, integ.account]},
    )
    return integ


async def _repo_links(db: AsyncSession, integ: Integration) -> list[GitHubRepo]:
    rows = await db.scalars(
        sa.select(GitHubRepo)
        .where(GitHubRepo.integration_id == integ.id)
        .order_by(GitHubRepo.full_name)
    )
    return list(rows.all())


def _repo_out(link: GitHubRepo, private: bool = False) -> GitHubRepoOut:
    return GitHubRepoOut(
        full_name=link.full_name,
        html_url=link.html_url,
        private=private,
        link_id=link.id,
        project_id=link.project_id,
        last_synced_at=link.last_synced_at,
    )


async def github_repos(db: AsyncSession, user: users.User) -> list[GitHubRepoOut]:
    """Your repositories, linked ones first."""
    integ = await _require(db, user.id, Provider.github)
    links = {r.full_name: r for r in await _repo_links(db, integ)}
    try:
        available = await _github(integ).repos()
    except github_api.BadToken as exc:
        raise Conflict(
            "GitHub rejected the token. Connect again.", code="integration_revoked"
        ) from exc
    out = [
        _repo_out(links[r["full_name"]], bool(r.get("private")))
        if r["full_name"] in links
        else GitHubRepoOut(
            full_name=r["full_name"], html_url=r["html_url"], private=bool(r.get("private"))
        )
        for r in available
    ]
    out.sort(key=lambda r: (r.link_id is None, r.full_name.lower()))
    return out


async def link_repo(db: AsyncSession, user: users.User, data: GitHubLinkIn) -> GitHubRepoOut:
    integ = await _require(db, user.id, Provider.github)
    repo = next((r for r in await _github(integ).repos() if r["full_name"] == data.full_name), None)
    if repo is None:
        raise Unprocessable("That repository isn't visible to the token.", code="unknown_repo")
    if data.project_id is not None:
        await projects.get_project(db, user.id, data.project_id)
    if any(r.full_name == data.full_name for r in await _repo_links(db, integ)):
        raise Conflict("That repository is already linked.", code="repo_linked")
    link = GitHubRepo(
        user_id=user.id,
        integration_id=integ.id,
        full_name=data.full_name,
        html_url=repo["html_url"],
        project_id=data.project_id,
    )
    db.add(link)
    await db.flush()
    await _record(db, integ, ActivityAction.updated, {"linked_repo": [None, data.full_name]})
    return _repo_out(link, bool(repo.get("private")))


async def _get_link(db: AsyncSession, user_id: uuid.UUID, link_id: uuid.UUID) -> GitHubRepo:
    link = await db.get(GitHubRepo, link_id)
    if link is None or link.user_id != user_id:
        raise NotFound("Repository link not found.", code="repo_link_not_found")
    return link


async def update_repo_link(
    db: AsyncSession, user: users.User, link_id: uuid.UUID, data: GitHubLinkPatch
) -> GitHubRepoOut:
    link = await _get_link(db, user.id, link_id)
    if data.project_id is not None:
        await projects.get_project(db, user.id, data.project_id)
    link.project_id = data.project_id
    await db.flush()
    return _repo_out(link)


async def unlink_repo(db: AsyncSession, user: users.User, link_id: uuid.UUID) -> None:
    link = await _get_link(db, user.id, link_id)
    integ = await _require(db, user.id, Provider.github)
    await _record(db, integ, ActivityAction.updated, {"linked_repo": [link.full_name, None]})
    await db.delete(link)
    await db.flush()


async def github_sync(db: AsyncSession, user: users.User) -> GitHubSyncOut:
    integ = await _require(db, user.id, Provider.github)
    if integ.status == IntegrationStatus.revoked:
        raise Conflict(integ.last_error or "Connect GitHub again.", code="integration_revoked")
    stats = github_sync_mod.Stats()
    try:
        stats = await github_sync_mod.sync(
            db, user, integ.account or "", await _repo_links(db, integ), _github(integ)
        )
    except github_api.BadToken:
        integ.status = IntegrationStatus.revoked
        integ.last_error = (
            "GitHub rejected the token (expired or revoked). Connect again with a new one."
        )
        stats.errors.append(integ.last_error)
    except github_api.RateLimited:
        integ.status = IntegrationStatus.error
        integ.last_error = (
            "GitHub's rate limit is used up for now; the next hourly sync will retry."
        )
        stats.errors.append(integ.last_error)
    else:
        integ.status = IntegrationStatus.error if stats.errors else IntegrationStatus.ok
        integ.last_error = "; ".join(stats.errors)[:500] or None
    integ.last_sync_at = utcnow()
    await db.flush()
    return GitHubSyncOut(
        status=integ.status,
        repos=stats.repos,
        new_items=stats.new_items,
        tasks_closed=stats.tasks_closed,
        tasks_reopened=stats.tasks_reopened,
        errors=stats.errors,
    )


def _item_out(item: GitHubItem, repo: str) -> GitHubItemOut:
    out = GitHubItemOut.model_validate(item)
    out.repo = repo
    return out


async def github_activity(
    db: AsyncSession, user: users.User, project_id: uuid.UUID | None, weeks: int = 12
) -> GitHubActivityOut:
    """What happened in your linked repos (all, or one project's): commits per week, open
    PRs and assigned issues, and the latest commits."""
    integ = await _require(db, user.id, Provider.github)
    links = [
        r for r in await _repo_links(db, integ) if project_id is None or r.project_id == project_id
    ]
    names = {r.id: r.full_name for r in links}
    today = local_today(user.timezone)
    first = projects.week_start(today) - timedelta(weeks=weeks - 1)
    items: list[GitHubItem] = []
    if names:
        rows = await db.scalars(
            sa.select(GitHubItem)
            .where(GitHubItem.repo_id.in_(names), GitHubItem.user_id == user.id)
            .order_by(GitHubItem.occurred_at.desc())
        )
        items = list(rows.all())
    counts: dict[date, int] = {first + timedelta(weeks=i): 0 for i in range(weeks)}
    zone = ZoneInfo(user.timezone)
    for i in items:
        if i.kind == GitHubItemKind.commit:
            wk = projects.week_start(i.occurred_at.astimezone(zone).date())
            if wk in counts:
                counts[wk] += 1
    return GitHubActivityOut(
        repos=[_repo_out(r) for r in links],
        commits_per_week=[WeekCount(week_start=w, commits=n) for w, n in sorted(counts.items())],
        open_prs=[
            _item_out(i, names[i.repo_id])
            for i in items
            if i.kind == GitHubItemKind.pr and i.state == "open"
        ],
        open_issues=[
            _item_out(i, names[i.repo_id])
            for i in items
            if i.kind == GitHubItemKind.issue and i.state == "open"
        ],
        recent_commits=[
            _item_out(i, names[i.repo_id]) for i in items if i.kind == GitHubItemKind.commit
        ][:15],
    )


async def issue_to_task(db: AsyncSession, user: users.User, item_id: uuid.UUID) -> GitHubItemOut:
    item = await db.get(GitHubItem, item_id)
    if item is None or item.user_id != user.id:
        raise NotFound("Item not found.", code="github_item_not_found")
    if item.kind != GitHubItemKind.issue:
        raise Unprocessable("Only issues become tasks.", code="not_an_issue")
    if item.task_id is not None:
        raise Conflict("This issue already has a task.", code="issue_has_task")
    repo = await db.get(GitHubRepo, item.repo_id)
    assert repo is not None
    task = await tasks.create_task(
        db,
        user,
        TaskCreate(
            title=f"#{item.key} {item.title}"[:500],
            description=f"GitHub issue: {item.url}",
            project_id=repo.project_id,
            source=Source.import_,
            status=TaskStatus.completed if item.state == "closed" else TaskStatus.todo,
        ),
    )
    item.task_id = task.id
    await db.flush()
    return _item_out(item, repo.full_name)


async def run_github_all(sessionmaker: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    """The hourly GitHub poll for every connected, healthy account."""
    stats = {"accounts": 0, "errors": 0}
    async with sessionmaker() as db:
        rows = (
            await db.execute(
                sa.select(Integration.user_id).where(
                    Integration.provider == Provider.github,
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
                    await github_sync(db, user)
        except Exception:
            stats["errors"] += 1
            log.exception("github.sync_failed", user_id=str(user_id))
    return stats
