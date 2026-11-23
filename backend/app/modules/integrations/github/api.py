"""GitHub's REST API (read-only), behind a Protocol so tests use a fake.

Authenticated with a fine-grained personal access token. Every list call sends the last
ETag; a 304 means nothing changed and costs no rate limit. Lists follow `Link: next` for a
few pages, which is plenty for one person's hourly poll."""

import re
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

API = "https://api.github.com"
MAX_PAGES = 5


class GitHubError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"{status}: {message}")
        self.status = status


class BadToken(GitHubError):
    """401: the token is wrong, expired or revoked."""


class RateLimited(GitHubError):
    """403/429 with no requests left: try again after the reset."""


@dataclass
class Page:
    """A list response: `items` is None when unchanged since `etag` (304)."""

    items: list[dict[str, Any]] | None
    etag: str | None


class GitHubApi(Protocol):
    async def user(self) -> dict[str, Any]: ...

    async def repos(self) -> list[dict[str, Any]]: ...

    async def commits(
        self, repo: str, author: str, since: str | None, etag: str | None
    ) -> Page: ...

    async def pulls(self, repo: str, etag: str | None) -> Page: ...

    async def issues(
        self, repo: str, assignee: str, since: str | None, etag: str | None
    ) -> Page: ...


_NEXT = re.compile(r'<([^>]+)>;\s*rel="next"')


class HttpGitHub:
    def __init__(self, token: str) -> None:
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "command-center",
        }

    def _check(self, r: httpx.Response) -> None:
        if r.status_code == 401:
            raise BadToken(401, "GitHub rejected the token.")
        if r.status_code in (403, 429) and r.headers.get("x-ratelimit-remaining") == "0":
            raise RateLimited(r.status_code, "GitHub's rate limit is used up for now.")
        if r.status_code >= 400:
            raise GitHubError(r.status_code, r.text[:200])

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        async with httpx.AsyncClient(base_url=API, headers=self._headers, timeout=20) as c:
            r = await c.get(path, params=params)
        self._check(r)
        return r.json()

    async def _list(self, path: str, params: dict[str, Any], etag: str | None) -> Page:
        items: list[dict[str, Any]] = []
        headers = {"If-None-Match": etag} if etag else {}
        async with httpx.AsyncClient(base_url=API, headers=self._headers, timeout=20) as c:
            r = await c.get(path, params={**params, "per_page": 100}, headers=headers)
            if r.status_code == 304:
                return Page(None, etag)
            self._check(r)
            first_etag = r.headers.get("etag")
            items.extend(r.json())
            for _ in range(MAX_PAGES - 1):
                m = _NEXT.search(r.headers.get("link", ""))
                if not m:
                    break
                r = await c.get(m.group(1))
                self._check(r)
                items.extend(r.json())
        return Page(items, first_etag)

    async def user(self) -> dict[str, Any]:
        return await self._get("/user")  # type: ignore[no-any-return]

    async def repos(self) -> list[dict[str, Any]]:
        page = await self._list(
            "/user/repos",
            {"sort": "pushed", "affiliation": "owner,collaborator,organization_member"},
            None,
        )
        return page.items or []

    async def commits(self, repo: str, author: str, since: str | None, etag: str | None) -> Page:
        params = {"author": author}
        if since:
            params["since"] = since
        return await self._list(f"/repos/{repo}/commits", params, etag)

    async def pulls(self, repo: str, etag: str | None) -> Page:
        return await self._list(
            f"/repos/{repo}/pulls", {"state": "all", "sort": "updated", "direction": "desc"}, etag
        )

    async def issues(self, repo: str, assignee: str, since: str | None, etag: str | None) -> Page:
        params = {"state": "all", "assignee": assignee}
        if since:
            params["since"] = since
        return await self._list(f"/repos/{repo}/issues", params, etag)


_factory: Any = None


def set_fake(factory: Any) -> None:
    """Tests: a callable token -> GitHubApi."""
    global _factory
    _factory = factory


def client(token: str) -> GitHubApi:
    return _factory(token) if _factory else HttpGitHub(token)
