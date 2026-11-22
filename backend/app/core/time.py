"""Timezone helpers. Everything is stored in UTC; anything with a "day" in it is computed
in the user's IANA timezone."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones


def utcnow() -> datetime:
    return datetime.now(UTC)


def is_valid_timezone(name: str) -> bool:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return name in available_timezones() or name == "UTC"


def tz(name: str) -> ZoneInfo:
    return ZoneInfo(name)


def local_today(tz_name: str, now: datetime | None = None) -> date:
    return (now or utcnow()).astimezone(ZoneInfo(tz_name)).date()


def local_midnight(d: date, tz_name: str) -> datetime:
    """The UTC instant at which local day `d` starts."""
    return datetime.combine(d, time.min, tzinfo=ZoneInfo(tz_name)).astimezone(UTC)


def day_bounds(d: date, tz_name: str) -> tuple[datetime, datetime]:
    """[start, end) of local day `d`, as UTC instants. DST-safe (days may be 23/25h)."""
    return local_midnight(d, tz_name), local_midnight(d + timedelta(days=1), tz_name)


def localize(naive_local: datetime, tz_name: str) -> datetime:
    """Interpret a naive wall-clock time in tz and return the UTC instant."""
    return naive_local.replace(tzinfo=ZoneInfo(tz_name)).astimezone(UTC)


def to_local_naive(instant: datetime, tz_name: str) -> datetime:
    return instant.astimezone(ZoneInfo(tz_name)).replace(tzinfo=None)


def ensure_aware(dt: datetime) -> datetime:
    """Treat naive datetimes from clients as UTC."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def minutes_between(start: datetime, end: datetime) -> int:
    return int((end - start).total_seconds() // 60)
