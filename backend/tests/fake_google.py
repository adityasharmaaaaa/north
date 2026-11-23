"""An in-memory Google Calendar for tests: etags, `updated`, If-Match (412), incremental
sync tokens (410 when expired), recurring instances addressed as `{series}_{start}`, and
cancelled items kept for sync, as the real API does."""

import itertools
import re
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from app.modules.integrations.google.api import (
    GoogleError,
    PreconditionFailed,
    Revoked,
    SyncTokenExpired,
    Tokens,
)


class FakeGoogle:
    def __init__(self) -> None:
        self.calendars: dict[str, dict[str, Any]] = {}
        self.log: list[tuple[int, str, str]] = []  # (seq, calendar, event id)
        self.seq = itertools.count(1)
        self.ids = itertools.count(1)
        self.now = datetime.now(UTC)
        self.expire_tokens = False
        self.force_401 = False
        self.calls: list[str] = []
        self.add_calendar("me@example.com", "Me", primary=True)
        self.add_calendar("team@example.com", "Team")

    # --- setup and remote edits (what the user does in Google) ----------------------------

    def add_calendar(self, cal_id: str, summary: str, primary: bool = False) -> None:
        self.calendars[cal_id] = {
            "id": cal_id,
            "summary": summary,
            "primary": primary,
            "events": {},
        }

    def tick(self, minutes: int = 1) -> str:
        self.now += timedelta(minutes=minutes)
        return self.now.isoformat().replace("+00:00", "Z")

    def _touch(
        self, cal_id: str, item: dict[str, Any], updated: datetime | None = None
    ) -> dict[str, Any]:
        n = next(self.seq)
        item["etag"] = f'"{n}"'
        item["updated"] = (
            (updated or (self.now + timedelta(seconds=n))).isoformat().replace("+00:00", "Z")
        )
        self.log.append((n, cal_id, item["id"]))
        return item

    def put(
        self, cal_id: str, item: dict[str, Any], updated: datetime | None = None
    ) -> dict[str, Any]:
        item.setdefault("id", f"g{next(self.ids)}")
        item.setdefault("status", "confirmed")
        self.calendars[cal_id]["events"][item["id"]] = item
        return self._touch(cal_id, item, updated)

    def edit(
        self, cal_id: str, event_id: str, updated: datetime | None = None, **fields: Any
    ) -> dict[str, Any]:
        item = self.calendars[cal_id]["events"][event_id]
        item.update(fields)
        return self._touch(cal_id, item, updated)

    def purge(self, cal_id: str, event_id: str) -> None:
        """Gone without a trace (only a full resync notices)."""
        del self.calendars[cal_id]["events"][event_id]

    def events(self, cal_id: str) -> dict[str, dict[str, Any]]:
        return self.calendars[cal_id]["events"]  # type: ignore[no-any-return]

    def by_summary(self, cal_id: str, summary: str) -> dict[str, Any]:
        return next(e for e in self.events(cal_id).values() if e.get("summary") == summary)

    # --- the CalendarApi surface ----------------------------------------------------------

    def bind(
        self, token: Callable[[], Awaitable[str]], refresh: Callable[[], Awaitable[str]]
    ) -> "BoundFake":
        return BoundFake(self, token, refresh)


class BoundFake:
    def __init__(
        self,
        g: FakeGoogle,
        token: Callable[[], Awaitable[str]],
        refresh: Callable[[], Awaitable[str]],
    ) -> None:
        self.g, self.token, self.refresh = g, token, refresh

    async def _auth(self, what: str) -> None:
        self.g.calls.append(what)
        await self.token()
        if self.g.force_401:
            await self.refresh()

    async def list_calendars(self) -> list[dict[str, Any]]:
        await self._auth("list_calendars")
        return [{k: v for k, v in c.items() if k != "events"} for c in self.g.calendars.values()]

    async def create_calendar(self, summary: str, timezone: str) -> dict[str, Any]:
        await self._auth("create_calendar")
        cal_id = f"cal{next(self.g.ids)}@group.calendar.google.com"
        self.g.add_calendar(cal_id, summary)
        return {"id": cal_id, "summary": summary, "timeZone": timezone}

    async def list_events(
        self,
        calendar_id: str,
        *,
        sync_token: str | None,
        time_min: str | None,
        page_token: str | None,
    ) -> dict[str, Any]:
        await self._auth("list_events")
        if sync_token and self.g.expire_tokens:
            self.g.expire_tokens = False
            raise SyncTokenExpired(410, "gone")
        events = self.g.events(calendar_id)
        if sync_token:
            since = int(sync_token[3:])
            ids = {eid for seq, cal, eid in self.g.log if cal == calendar_id and seq > since}
            items = [events[i] for i in ids if i in events]
        else:
            items = [
                e
                for e in events.values()
                if e.get("status") != "cancelled" or e.get("recurringEventId")
            ]
        last = max((seq for seq, cal, _ in self.g.log if cal == calendar_id), default=0)
        # Two pages when there are many items, to exercise paging.
        if page_token is None and len(items) > 3:
            return {"items": items[:3], "nextPageToken": "p2"}
        if page_token == "p2":
            items = items[3:]
        return {"items": [dict(i) for i in items], "nextSyncToken": f"tok{last}"}

    async def get_event(self, calendar_id: str, event_id: str) -> dict[str, Any] | None:
        await self._auth("get_event")
        item = self.g.events(calendar_id).get(event_id)
        return dict(item) if item else None

    async def insert_event(self, calendar_id: str, body: dict[str, Any]) -> dict[str, Any]:
        await self._auth("insert_event")
        return dict(self.g.put(calendar_id, {k: v for k, v in body.items() if v is not None}))

    def _instance(self, calendar_id: str, event_id: str) -> dict[str, Any] | None:
        m = re.match(r"^(.+)_(\d{8}(T\d{6}Z)?)$", event_id)
        if not m or m.group(1) not in self.g.events(calendar_id):
            return None
        stamp = m.group(2)
        series = self.g.events(calendar_id)[m.group(1)]
        if "T" in stamp:
            when = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
            original = {"dateTime": when.isoformat(), "timeZone": series["start"].get("timeZone")}
        else:
            original = {"date": datetime.strptime(stamp, "%Y%m%d").date().isoformat()}
        return {
            "id": event_id,
            "recurringEventId": m.group(1),
            "originalStartTime": original,
            "summary": series.get("summary"),
            "status": "confirmed",
        }

    async def patch_event(
        self, calendar_id: str, event_id: str, body: dict[str, Any], etag: str | None
    ) -> dict[str, Any]:
        await self._auth("patch_event")
        events = self.g.events(calendar_id)
        item = events.get(event_id) or self._instance(calendar_id, event_id)
        if item is None:
            raise GoogleError(404, "not found")
        if etag and item.get("etag") and etag != item["etag"]:
            raise PreconditionFailed(412, "etag mismatch")
        item.update({k: v for k, v in body.items() if v is not None})
        item["status"] = "confirmed"
        events[event_id] = item
        return dict(self.g._touch(calendar_id, item))

    async def delete_event(self, calendar_id: str, event_id: str) -> None:
        await self._auth("delete_event")
        events = self.g.events(calendar_id)
        item = events.get(event_id) or self._instance(calendar_id, event_id)
        if item is None:
            return
        item["status"] = "cancelled"
        events[event_id] = item
        self.g._touch(calendar_id, item)


class FakeOAuth:
    def __init__(self) -> None:
        self.revoked: list[str] = []
        self.refreshes = 0
        self.refuse = False

    async def exchange(self, code: str) -> Tokens:
        return Tokens(f"access-{code}", "refresh-1", time.time() + 3600)

    async def refresh(self, refresh_token: str) -> Tokens:
        if self.refuse:
            raise Revoked(400, "invalid_grant")
        self.refreshes += 1
        return Tokens(f"access-r{self.refreshes}", refresh_token, time.time() + 3600)

    async def revoke(self, token: str) -> None:
        self.revoked.append(token)
