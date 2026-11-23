"""Google Calendar over HTTP, behind a Protocol so tests use an in-memory fake.

OAuth 2.0 web flow with offline access (a refresh token). Access tokens are refreshed on
demand and on a 401. Errors map to a few exceptions the sync understands."""

import time
import urllib.parse
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.core.config import get_settings
from app.core.errors import ServiceUnavailable

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/calendar/v3"
SCOPE = "https://www.googleapis.com/auth/calendar"


class GoogleError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"{status}: {message}")
        self.status = status


class SyncTokenExpired(GoogleError):
    """410: the sync token is too old; do a full sync."""


class PreconditionFailed(GoogleError):
    """412: the event changed since our etag."""


class Revoked(GoogleError):
    """The refresh token no longer works; the user must reconnect."""


@dataclass
class Tokens:
    access_token: str
    refresh_token: str | None
    expires_at: float


class CalendarApi(Protocol):
    async def list_calendars(self) -> list[dict[str, Any]]: ...

    async def create_calendar(self, summary: str, timezone: str) -> dict[str, Any]: ...

    async def list_events(
        self,
        calendar_id: str,
        *,
        sync_token: str | None,
        time_min: str | None,
        page_token: str | None,
    ) -> dict[str, Any]: ...

    async def get_event(self, calendar_id: str, event_id: str) -> dict[str, Any] | None: ...

    async def insert_event(self, calendar_id: str, body: dict[str, Any]) -> dict[str, Any]: ...

    async def patch_event(
        self, calendar_id: str, event_id: str, body: dict[str, Any], etag: str | None
    ) -> dict[str, Any]: ...

    async def delete_event(self, calendar_id: str, event_id: str) -> None: ...


def oauth_configured() -> bool:
    s = get_settings()
    return bool(s.google_client_id and s.google_client_secret)


def _client_creds() -> tuple[str, str]:
    s = get_settings()
    if not (s.google_client_id and s.google_client_secret):
        raise ServiceUnavailable(
            "Google isn't set up: add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to backend/.env.",
            code="google_not_configured",
        )
    return s.google_client_id, s.google_client_secret.get_secret_value()


def auth_url(state: str) -> str:
    client_id, _ = _client_creds()
    q = {
        "client_id": client_id,
        "redirect_uri": get_settings().google_redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{AUTH_URL}?{urllib.parse.urlencode(q)}"


class OAuth(Protocol):
    async def exchange(self, code: str) -> Tokens: ...

    async def refresh(self, refresh_token: str) -> Tokens: ...

    async def revoke(self, token: str) -> None: ...


class HttpOAuth:
    async def _token(self, data: dict[str, str]) -> dict[str, Any]:
        client_id, secret = _client_creds()
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.post(
                TOKEN_URL, data={**data, "client_id": client_id, "client_secret": secret}
            )
        body = r.json() if r.content else {}
        if r.status_code == 400 and body.get("error") == "invalid_grant":
            raise Revoked(400, "Google no longer accepts this connection.")
        if r.status_code >= 400:
            raise GoogleError(
                r.status_code, str(body.get("error_description") or body.get("error"))
            )
        return body

    async def exchange(self, code: str) -> Tokens:
        b = await self._token(
            {
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": get_settings().google_redirect_uri,
            }
        )
        return Tokens(
            b["access_token"],
            b.get("refresh_token"),
            time.time() + float(b.get("expires_in", 3600)),
        )

    async def refresh(self, refresh_token: str) -> Tokens:
        b = await self._token({"refresh_token": refresh_token, "grant_type": "refresh_token"})
        return Tokens(
            b["access_token"], refresh_token, time.time() + float(b.get("expires_in", 3600))
        )

    async def revoke(self, token: str) -> None:
        async with httpx.AsyncClient(timeout=10) as c:
            await c.post(REVOKE_URL, params={"token": token})


class HttpCalendar:
    """The Calendar v3 REST API. `token` returns a valid access token; `refresh` forces a
    new one (after a 401)."""

    def __init__(
        self, token: Callable[[], Awaitable[str]], refresh: Callable[[], Awaitable[str]]
    ) -> None:
        self._token, self._refresh = token, refresh

    async def _call(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        token = await self._token()
        async with httpx.AsyncClient(base_url=API, timeout=30) as c:
            for attempt in (1, 2):
                r = await c.request(
                    method,
                    path,
                    params=params,
                    json=json,
                    headers={"Authorization": f"Bearer {token}", **(headers or {})},
                )
                if r.status_code == 401 and attempt == 1:
                    token = await self._refresh()
                    continue
                break
        if r.status_code == 410 and "syncToken" in (params or {}):
            raise SyncTokenExpired(410, "sync token expired")
        if r.status_code == 412:
            raise PreconditionFailed(412, "changed remotely")
        if r.status_code >= 400 and not (method == "DELETE" and r.status_code in (404, 410)):
            raise GoogleError(r.status_code, r.text[:300])
        return r

    async def list_calendars(self) -> list[dict[str, Any]]:
        r = await self._call("GET", "/users/me/calendarList", params={"minAccessRole": "writer"})
        return r.json().get("items", [])  # type: ignore[no-any-return]

    async def create_calendar(self, summary: str, timezone: str) -> dict[str, Any]:
        r = await self._call("POST", "/calendars", json={"summary": summary, "timeZone": timezone})
        return r.json()  # type: ignore[no-any-return]

    async def list_events(
        self,
        calendar_id: str,
        *,
        sync_token: str | None,
        time_min: str | None,
        page_token: str | None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"maxResults": 250, "showDeleted": "true", "singleEvents": "false"}
        if sync_token:
            params["syncToken"] = sync_token
        elif time_min:
            params["timeMin"] = time_min
        if page_token:
            params["pageToken"] = page_token
        r = await self._call(
            "GET", f"/calendars/{urllib.parse.quote(calendar_id)}/events", params=params
        )
        return r.json()  # type: ignore[no-any-return]

    async def get_event(self, calendar_id: str, event_id: str) -> dict[str, Any] | None:
        try:
            r = await self._call(
                "GET", f"/calendars/{urllib.parse.quote(calendar_id)}/events/{event_id}"
            )
        except GoogleError as exc:
            if exc.status in (404, 410):
                return None
            raise
        return r.json()  # type: ignore[no-any-return]

    async def insert_event(self, calendar_id: str, body: dict[str, Any]) -> dict[str, Any]:
        r = await self._call(
            "POST", f"/calendars/{urllib.parse.quote(calendar_id)}/events", json=body
        )
        return r.json()  # type: ignore[no-any-return]

    async def patch_event(
        self, calendar_id: str, event_id: str, body: dict[str, Any], etag: str | None
    ) -> dict[str, Any]:
        r = await self._call(
            "PATCH",
            f"/calendars/{urllib.parse.quote(calendar_id)}/events/{event_id}",
            json=body,
            headers={"If-Match": etag} if etag else None,
        )
        return r.json()  # type: ignore[no-any-return]

    async def delete_event(self, calendar_id: str, event_id: str) -> None:
        await self._call(
            "DELETE", f"/calendars/{urllib.parse.quote(calendar_id)}/events/{event_id}"
        )


# Test seams: a fake calendar API and OAuth replace these.
_api_factory: (
    Callable[[Callable[[], Awaitable[str]], Callable[[], Awaitable[str]]], CalendarApi] | None
) = None
_oauth: OAuth | None = None


def set_fakes(api_factory: Any = None, oauth: OAuth | None = None) -> None:
    global _api_factory, _oauth
    _api_factory, _oauth = api_factory, oauth


def calendar_api(
    token: Callable[[], Awaitable[str]], refresh: Callable[[], Awaitable[str]]
) -> CalendarApi:
    return _api_factory(token, refresh) if _api_factory else HttpCalendar(token, refresh)


def oauth() -> OAuth:
    return _oauth or HttpOAuth()
