"""P6.3: GitHub, read-only, against a fake. Token check and encrypted storage, linking repos
to projects, polling commits, PRs and assigned issues with ETags (304 = no work), an issue
becoming a task that follows the issue's state, weekly commit counts, a revoked token and
the rate limit recorded, unlinking, disconnecting, and privacy."""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from cryptography.fernet import Fernet
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.modules.activity.models import ActivityLog
from app.modules.integrations.github import api as gh
from app.modules.integrations.models import GitHubItem, Integration

Make = Callable[..., Any]
TOKEN = "github_pat_" + "x" * 40
REPO = "me-dev/thesis"


class FakeGitHub:
    def __init__(self) -> None:
        self.version = 1
        self.bad_token = False
        self.rate_limited = False
        now = datetime.now(UTC)
        self.commit_data = [
            {
                "sha": f"{n:040x}",
                "html_url": f"https://github.com/{REPO}/commit/{n}",
                "author": {"login": "me-dev"},
                "commit": {
                    "message": f"Commit {n}\n\nbody",
                    "author": {"date": (now - timedelta(days=n)).isoformat()},
                },
            }
            for n in range(3)
        ]
        self.pull_data = [
            {
                "number": 4,
                "title": "Add chapter 1",
                "html_url": f"https://github.com/{REPO}/pull/4",
                "state": "open",
                "merged_at": None,
                "user": {"login": "me-dev"},
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            },
            {
                "number": 5,
                "title": "Someone else's",
                "html_url": "u",
                "state": "open",
                "merged_at": None,
                "user": {"login": "other"},
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            },
        ]
        self.issue_data = [
            {
                "number": 7,
                "title": "Fix the bibliography",
                "html_url": f"https://github.com/{REPO}/issues/7",
                "state": "open",
                "user": {"login": "advisor"},
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            },
            {
                "number": 4,
                "title": "PR as issue",
                "html_url": "u",
                "state": "open",
                "pull_request": {},
                "user": {"login": "me-dev"},
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            },
        ]
        self.calls: list[str] = []

    def bump(self) -> None:
        self.version += 1

    def bind(self, token: str) -> "FakeGitHub":
        self.token = token
        return self

    def _check(self) -> None:
        if self.bad_token or self.token != TOKEN:
            raise gh.BadToken(401, "bad credentials")
        if self.rate_limited:
            raise gh.RateLimited(403, "rate limited")

    async def user(self) -> dict[str, Any]:
        self._check()
        return {"login": "me-dev"}

    async def repos(self) -> list[dict[str, Any]]:
        self._check()
        return [
            {"full_name": REPO, "html_url": f"https://github.com/{REPO}", "private": True},
            {
                "full_name": "me-dev/dotfiles",
                "html_url": "https://github.com/me-dev/dotfiles",
                "private": False,
            },
        ]

    def _page(self, what: str, items: list[dict[str, Any]], etag: str | None) -> gh.Page:
        self._check()
        self.calls.append(what)
        current = f'W/"{self.version}"'
        if etag == current:
            return gh.Page(None, etag)
        return gh.Page([dict(i) for i in items], current)

    async def commits(self, repo: str, author: str, since: str | None, etag: str | None) -> gh.Page:
        return self._page(
            "commits", [c for c in self.commit_data if c["author"]["login"] == author], etag
        )

    async def pulls(self, repo: str, etag: str | None) -> gh.Page:
        return self._page("pulls", self.pull_data, etag)

    async def issues(
        self, repo: str, assignee: str, since: str | None, etag: str | None
    ) -> gh.Page:
        return self._page("issues", self.issue_data, etag)


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeGitHub]:
    monkeypatch.setenv("ENCRYPTION_KEY", Fernet.generate_key().decode())
    get_settings.cache_clear()
    fake = FakeGitHub()
    gh.set_fake(fake.bind)
    yield fake
    gh.set_fake(None)


async def connect(client: AsyncClient) -> None:
    r = await client.post("/integrations/github", json={"token": TOKEN})
    assert r.status_code == 201, r.text
    assert r.json()["account"] == "me-dev" and r.json()["connected"]


async def test_connect_and_link(
    client: AsyncClient, other: AsyncClient, make: Make, db: AsyncSession, github: FakeGitHub
) -> None:
    r = await client.post("/integrations/github", json={"token": "github_pat_" + "y" * 40})
    assert r.status_code == 422 and r.json()["code"] == "github_bad_token"
    await connect(client)
    row = await db.scalar(sa.select(Integration).where(Integration.provider == "github"))
    assert row is not None and TOKEN not in row.credentials

    repos = (await client.get("/integrations/github/repos")).json()
    assert [r["full_name"] for r in repos] == ["me-dev/dotfiles", REPO]
    project = await make("projects", name="Thesis")
    r = await client.post(
        "/integrations/github/repos", json={"full_name": REPO, "project_id": project["id"]}
    )
    assert r.status_code == 201 and r.json()["project_id"] == project["id"] and r.json()["private"]
    r = await client.post("/integrations/github/repos", json={"full_name": REPO})
    assert r.status_code == 409 and r.json()["code"] == "repo_linked"
    r = await client.post("/integrations/github/repos", json={"full_name": "someone/else"})
    assert r.status_code == 422 and r.json()["code"] == "unknown_repo"
    theirs = (await other.post("/projects", json={"name": "Theirs"})).json()
    r = await client.post(
        "/integrations/github/repos",
        json={"full_name": "me-dev/dotfiles", "project_id": theirs["id"]},
    )
    assert r.status_code == 404
    # Linked repos list first.
    assert (await client.get("/integrations/github/repos")).json()[0]["full_name"] == REPO
    assert (await other.get("/integrations/github/repos")).status_code == 404


async def test_sync_issue_tasks_and_activity(
    client: AsyncClient, other: AsyncClient, make: Make, db: AsyncSession, github: FakeGitHub
) -> None:
    await connect(client)
    project = await make("projects", name="Thesis")
    link = (
        await client.post(
            "/integrations/github/repos", json={"full_name": REPO, "project_id": project["id"]}
        )
    ).json()

    out = (await client.post("/integrations/github/sync")).json()
    assert out["status"] == "ok" and out["repos"] == 1
    # 3 commits, my PR (not someone else's), the issue (not the PR listed as an issue).
    assert out["new_items"] == 5
    # Unchanged: every list answers 304 and nothing is written.
    github.calls.clear()
    assert (await client.post("/integrations/github/sync")).json()["new_items"] == 0
    assert github.calls == ["commits", "pulls", "issues"]

    act = (
        await client.get(
            "/integrations/github/activity", params={"project_id": project["id"], "weeks": 4}
        )
    ).json()
    assert [p["title"] for p in act["open_prs"]] == ["Add chapter 1"]
    [issue] = act["open_issues"]
    assert issue["key"] == "7" and issue["repo"] == REPO
    assert (
        sum(w["commits"] for w in act["commits_per_week"]) == 3
        and len(act["commits_per_week"]) == 4
    )
    assert act["recent_commits"][0]["title"] == "Commit 0"

    # The issue becomes a task in the repo's project.
    assert (await other.post(f"/integrations/github/items/{issue['id']}/task")).status_code == 404
    r = await client.post(f"/integrations/github/items/{issue['id']}/task")
    assert r.status_code == 200, r.text
    task_id = r.json()["task_id"]
    task = (await client.get(f"/tasks/{task_id}")).json()
    assert task["title"] == "#7 Fix the bibliography" and task["project_id"] == project["id"]
    assert "github.com" in task["description"]
    r = await client.post(f"/integrations/github/items/{issue['id']}/task")
    assert r.status_code == 409 and r.json()["code"] == "issue_has_task"
    pr = act["open_prs"][0]
    r = await client.post(f"/integrations/github/items/{pr['id']}/task")
    assert r.status_code == 422 and r.json()["code"] == "not_an_issue"

    # Closing the issue on GitHub completes the task; reopening reopens it.
    github.issue_data[0]["state"] = "closed"
    github.bump()
    out = (await client.post("/integrations/github/sync")).json()
    assert out["tasks_closed"] == 1
    assert (await client.get(f"/tasks/{task_id}")).json()["status"] == "completed"
    log = await db.scalar(
        sa.select(ActivityLog).where(
            ActivityLog.entity_type == "task", ActivityLog.actor == "system"
        )
    )
    assert log is not None
    github.issue_data[0]["state"] = "open"
    github.bump()
    assert (await client.post("/integrations/github/sync")).json()["tasks_reopened"] == 1
    assert (await client.get(f"/tasks/{task_id}")).json()["status"] == "todo"

    # Unlinking forgets its items; the task stays.
    assert (await client.delete(f"/integrations/github/repos/{link['link_id']}")).status_code == 204
    assert await db.scalar(sa.select(sa.func.count()).select_from(GitHubItem)) == 0
    assert (await client.get(f"/tasks/{task_id}")).status_code == 200


async def test_bad_token_and_rate_limit_are_recorded(
    client: AsyncClient, make: Make, github: FakeGitHub
) -> None:
    await connect(client)
    await client.post("/integrations/github/repos", json={"full_name": REPO})
    github.rate_limited = True
    out = (await client.post("/integrations/github/sync")).json()
    assert out["status"] == "error" and "rate limit" in out["errors"][0]
    github.rate_limited = False
    github.bad_token = True
    out = (await client.post("/integrations/github/sync")).json()
    assert out["status"] == "revoked"
    r = await client.post("/integrations/github/sync")
    assert r.status_code == 409 and r.json()["code"] == "integration_revoked"
    # Connecting again with a working token clears it.
    github.bad_token = False
    await connect(client)
    assert (await client.post("/integrations/github/sync")).json()["status"] == "ok"

    assert (await client.delete("/integrations/github")).status_code == 204
    listed = {i["provider"]: i for i in (await client.get("/integrations")).json()}
    assert not listed["github"]["connected"]
