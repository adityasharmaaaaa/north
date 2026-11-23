"""Polling GitHub (P6.3, ADR 0026). Read-only: nothing is ever written to GitHub.

For each linked repo: your commits, your pull requests, and issues assigned to you. Each
list sends its last ETag (a 304 skips it). An issue that backs a task drives the task:
closed completes it, reopened reopens it (actor `system`)."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.time import utcnow
from app.modules.integrations.github.api import BadToken, GitHubApi, GitHubError, RateLimited
from app.modules.integrations.models import GitHubItem, GitHubItemKind, GitHubRepo
from app.modules.tasks import service as tasks
from app.modules.tasks.schemas import TaskPatch
from app.modules.users import service as users
from app.shared.enums import Actor, TaskStatus

log = structlog.get_logger()

OVERLAP = timedelta(days=1)


@dataclass
class Stats:
    repos: int = 0
    new_items: int = 0
    tasks_closed: int = 0
    tasks_reopened: int = 0
    errors: list[str] = field(default_factory=list)


def _when(v: str) -> datetime:
    return datetime.fromisoformat(v.replace("Z", "+00:00"))


async def _existing(
    db: AsyncSession, repo: GitHubRepo, kind: GitHubItemKind
) -> dict[str, GitHubItem]:
    rows = await db.scalars(
        sa.select(GitHubItem).where(GitHubItem.repo_id == repo.id, GitHubItem.kind == kind)
    )
    return {i.key: i for i in rows.all()}


def _upsert(
    db: AsyncSession,
    have: dict[str, GitHubItem],
    repo: GitHubRepo,
    kind: GitHubItemKind,
    key: str,
    **values: Any,
) -> tuple[GitHubItem, str | None, bool]:
    """Returns (item, previous state, created)."""
    item = have.get(key)
    if item is None:
        item = GitHubItem(user_id=repo.user_id, repo_id=repo.id, kind=kind, key=key, **values)
        db.add(item)
        have[key] = item
        return item, None, True
    before = item.state
    for k, v in values.items():
        setattr(item, k, v)
    return item, before, False


async def _follow_issue(
    db: AsyncSession, user: users.User, item: GitHubItem, before: str | None, stats: Stats
) -> None:
    if item.task_id is None or before == item.state:
        return
    try:
        task = await tasks.get_task(db, user.id, item.task_id)
    except AppError:
        return
    if item.state == "closed" and task.status not in (TaskStatus.completed, TaskStatus.archived):
        await tasks.update_task(
            db, user, task.id, TaskPatch(status=TaskStatus.completed), Actor.system
        )
        stats.tasks_closed += 1
    elif item.state == "open" and task.status == TaskStatus.completed:
        await tasks.update_task(db, user, task.id, TaskPatch(status=TaskStatus.todo), Actor.system)
        stats.tasks_reopened += 1


async def sync_repo(
    db: AsyncSession, user: users.User, login: str, repo: GitHubRepo, api: GitHubApi, stats: Stats
) -> None:
    since = (repo.last_synced_at - OVERLAP).isoformat() if repo.last_synced_at else None
    etags = dict(repo.etags or {})

    page = await api.commits(repo.full_name, login, since, etags.get("commits"))
    if page.items is not None:
        have = await _existing(db, repo, GitHubItemKind.commit)
        for c in page.items:
            commit = c.get("commit") or {}
            _, _, created = _upsert(
                db,
                have,
                repo,
                GitHubItemKind.commit,
                c["sha"][:40],
                title=(commit.get("message") or "").splitlines()[0][:300] or c["sha"][:7],
                url=c.get("html_url") or repo.html_url,
                author=(c.get("author") or {}).get("login")
                or (commit.get("author") or {}).get("name"),
                occurred_at=_when(
                    (commit.get("author") or {}).get("date")
                    or (commit.get("committer") or {})["date"]
                ),
                state=None,
            )
            stats.new_items += created
        etags["commits"] = page.etag

    page = await api.pulls(repo.full_name, etags.get("pulls"))
    if page.items is not None:
        have = await _existing(db, repo, GitHubItemKind.pr)
        for p in page.items:
            if (p.get("user") or {}).get("login") != login:
                continue
            _, _, created = _upsert(
                db,
                have,
                repo,
                GitHubItemKind.pr,
                str(p["number"]),
                title=p.get("title") or f"PR #{p['number']}",
                url=p["html_url"],
                author=login,
                state="merged" if p.get("merged_at") else p.get("state"),
                occurred_at=_when(p.get("updated_at") or p["created_at"]),
            )
            stats.new_items += created
        etags["pulls"] = page.etag

    page = await api.issues(repo.full_name, login, since, etags.get("issues"))
    if page.items is not None:
        have = await _existing(db, repo, GitHubItemKind.issue)
        for i in page.items:
            if "pull_request" in i:
                continue  # GitHub lists PRs as issues too
            item, before, created = _upsert(
                db,
                have,
                repo,
                GitHubItemKind.issue,
                str(i["number"]),
                title=i.get("title") or f"Issue #{i['number']}",
                url=i["html_url"],
                author=(i.get("user") or {}).get("login"),
                state=i.get("state"),
                occurred_at=_when(i.get("updated_at") or i["created_at"]),
            )
            stats.new_items += created
            await db.flush()
            if not created:
                await _follow_issue(db, user, item, before, stats)
        etags["issues"] = page.etag

    repo.etags = etags
    repo.last_synced_at = utcnow()
    await db.flush()


async def sync(
    db: AsyncSession, user: users.User, login: str, repos: list[GitHubRepo], api: GitHubApi
) -> Stats:
    stats = Stats()
    for repo in repos:
        try:
            await sync_repo(db, user, login, repo, api, stats)
            stats.repos += 1
        except (BadToken, RateLimited):
            raise
        except GitHubError as exc:
            stats.errors.append(f"{repo.full_name}: {exc}")
            log.warning("github.sync_failed", repo=repo.full_name, status=exc.status)
    return stats
