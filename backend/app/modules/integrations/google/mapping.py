"""Google event JSON ↔ our calendar rows. Pure.

Google represents a recurring series as one event with `recurrence` lines, and a changed or
cancelled occurrence as an event with `recurringEventId` + `originalStartTime`. That is our
model exactly (a series row, and exception rows keyed by `original_start_at`), so the two
map one to one. An occurrence's id is `{series id}_{original start}`."""

import re
from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from app.modules.calendar.service import CalendarEvent, ExternalEvent

PROVIDER = "google"
_EXDATE = re.compile(r"^EXDATE(?P<params>(;[^:]*)?):(?P<values>.+)$", re.I)


def _parse_instant(v: str) -> datetime:
    return datetime.fromisoformat(v.replace("Z", "+00:00"))


def _start(obj: dict[str, Any] | None, tz: str) -> tuple[datetime | None, date | None]:
    if not obj:
        return None, None
    if "dateTime" in obj:
        return _parse_instant(obj["dateTime"]), None
    if "date" in obj:
        return None, date.fromisoformat(obj["date"])
    return None, None


def _exdates(lines: list[str], tz: str) -> list[datetime]:
    out: list[datetime] = []
    for line in lines:
        m = _EXDATE.match(line.strip())
        if not m:
            continue
        params = m.group("params") or ""
        zone_m = re.search(r"TZID=([^;:]+)", params, re.I)
        zone = ZoneInfo(zone_m.group(1)) if zone_m else ZoneInfo(tz)
        for raw in m.group("values").split(","):
            raw = raw.strip()
            if "VALUE=DATE" in params.upper() or len(raw) == 8:
                d = datetime.strptime(raw[:8], "%Y%m%d").date()
                out.append(datetime.combine(d, time.min, zone).astimezone(UTC))
            elif raw.endswith("Z"):
                out.append(datetime.strptime(raw, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC))
            else:
                out.append(
                    datetime.strptime(raw, "%Y%m%dT%H%M%S").replace(tzinfo=zone).astimezone(UTC)
                )
    return out


def to_external(item: dict[str, Any], calendar_id: str, calendar_tz: str) -> ExternalEvent:
    tz = (item.get("start") or {}).get("timeZone") or calendar_tz
    start_at, start_date = _start(item.get("start"), tz)
    end_at, end_date = _start(item.get("end"), tz)
    lines = item.get("recurrence") or []
    rrule = next((line[6:] for line in lines if line.upper().startswith("RRULE:")), None)
    original = None
    if item.get("originalStartTime"):
        o_at, o_date = _start(item["originalStartTime"], tz)
        original = (
            o_at if o_at else datetime.combine(o_date, time.min, ZoneInfo(tz)) if o_date else None
        )
    return ExternalEvent(
        provider=PROVIDER,
        calendar_id=calendar_id,
        external_id=item["id"],
        etag=item.get("etag"),
        updated=_parse_instant(item["updated"]) if item.get("updated") else None,
        cancelled=item.get("status") == "cancelled",
        title=item.get("summary"),
        description=item.get("description"),
        location=item.get("location"),
        busy=item.get("transparency") != "transparent",
        all_day=start_date is not None,
        start_at=start_at,
        end_at=end_at,
        start_date=start_date,
        end_date=end_date,
        timezone=tz,
        recurrence_rule=rrule,
        exdates=_exdates(lines, tz),
        series_external_id=item.get("recurringEventId"),
        original_start=original,
    )


def instance_id(series_id: str, original: datetime, all_day: bool) -> str:
    stamp = original.astimezone(UTC).strftime("%Y%m%d" if all_day else "%Y%m%dT%H%M%SZ")
    return f"{series_id}_{stamp}"


def to_google(ev: CalendarEvent, title: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "summary": title or ev.title or "Busy",
        "description": ev.description,
        "location": ev.location,
        "transparency": "opaque" if ev.busy else "transparent",
        "extendedProperties": {"private": {"command_center_id": str(ev.id)}},
    }
    if ev.all_day:
        assert ev.start_date and ev.end_date
        body["start"] = {"date": ev.start_date.isoformat()}
        body["end"] = {"date": ev.end_date.isoformat()}
    else:
        assert ev.start_at and ev.end_at
        body["start"] = {"dateTime": ev.start_at.isoformat(), "timeZone": ev.timezone}
        body["end"] = {"dateTime": ev.end_at.isoformat(), "timeZone": ev.timezone}
    if ev.recurrence_rule:
        body["recurrence"] = [f"RRULE:{ev.recurrence_rule}"]
    return body


def updated_of(item: dict[str, Any]) -> datetime | None:
    return _parse_instant(item["updated"]) if item.get("updated") else None
