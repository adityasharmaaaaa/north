"""RRULE parsing shared by recurring tasks and calendar series.

Rules are stored without DTSTART (e.g. ``FREQ=WEEKLY;BYDAY=MO,WE``). They are always expanded
against a timezone-aware DTSTART in the owner's IANA zone, so wall-clock times survive DST
changes (a 09:00 class stays at 09:00). A naive ``UNTIL`` is read as wall-clock time in that
zone and rewritten to UTC, as RFC 5545 requires when DTSTART carries a zone.
"""

import re
from datetime import UTC, datetime, tzinfo

from dateutil.rrule import rrule, rrulestr

ALLOWED_FREQS = {"DAILY", "WEEKLY", "MONTHLY", "YEARLY"}
_UNTIL = re.compile(r"UNTIL=(\d{8})(T(\d{6})(Z?))?", re.IGNORECASE)
_FREQ = re.compile(r"(?:^|;)FREQ=([A-Z]+)")


class RuleError(ValueError):
    pass


def normalize(rule: str) -> str:
    text = rule.strip()
    if text.upper().startswith("RRULE:"):
        text = text[6:]
    text = text.upper()
    if not text or "\n" in text or "DTSTART" in text:
        raise RuleError("Recurrence must be a single RRULE without DTSTART.")
    freq = _FREQ.search(text)
    if not freq or freq.group(1) not in ALLOWED_FREQS:
        raise RuleError("FREQ must be DAILY, WEEKLY, MONTHLY or YEARLY.")
    return text


def _utc_until(rule: str, zone: tzinfo) -> str:
    def repl(m: re.Match[str]) -> str:
        day, _, clock, z = m.group(1), m.group(2), m.group(3), m.group(4)
        if z:
            return m.group(0)
        local = datetime.strptime(day + (clock or "235959"), "%Y%m%d%H%M%S").replace(tzinfo=zone)
        return "UNTIL=" + local.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")

    return _UNTIL.sub(repl, rule)


def parse(rule: str, dtstart: datetime) -> rrule:
    """Build an rrule anchored at a timezone-aware dtstart."""
    if dtstart.tzinfo is None:
        raise RuleError("dtstart must be timezone-aware")
    text = _utc_until(normalize(rule), dtstart.tzinfo)
    try:
        parsed = rrulestr(text, dtstart=dtstart)
    except (ValueError, TypeError) as exc:
        raise RuleError(f"Invalid recurrence rule: {exc}") from exc
    if not isinstance(parsed, rrule):
        raise RuleError("Invalid recurrence rule.")
    return parsed


def validate(rule: str, dtstart: datetime) -> str:
    """Normalized rule text; raises RuleError when invalid or when it yields no occurrence."""
    parsed = parse(rule, dtstart)
    if parsed.after(dtstart, inc=True) is None:
        raise RuleError("Recurrence rule produces no occurrences.")
    return normalize(rule)


def last_occurrence(rule: str, dtstart: datetime) -> datetime | None:
    """The final occurrence for a bounded rule (UNTIL or COUNT), else None."""
    parsed = parse(rule, dtstart)
    text = normalize(rule)
    if "UNTIL=" not in text and "COUNT=" not in text:
        return None
    last = None
    for last in parsed:  # noqa: B007 - bounded by UNTIL/COUNT
        pass
    return last


def occurrences(
    rule: str, dtstart: datetime, window_start: datetime, window_end: datetime, limit: int = 2000
) -> list[datetime]:
    """Occurrence starts in [window_start, window_end), in dtstart's zone."""
    parsed = parse(rule, dtstart)
    out: list[datetime] = []
    for occ in parsed.xafter(window_start, inc=True):
        if occ >= window_end or len(out) >= limit:
            break
        out.append(occ)
    return out


def truncate_before(rule: str, dtstart: datetime, before: datetime) -> str | None:
    """Rule ending just before `before` (for "this and following" edits).

    Returns None when no occurrence would remain. COUNT is converted to UNTIL.
    """
    parsed = parse(rule, dtstart)
    prev = parsed.before(before, inc=False)
    if prev is None:
        return None
    parts = [
        p
        for p in normalize(rule).split(";")
        if p and not p.startswith("UNTIL=") and not p.startswith("COUNT=")
    ]
    parts.append("UNTIL=" + prev.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ"))
    return ";".join(parts)


def remaining_rule(rule: str, dtstart: datetime, from_start: datetime) -> str:
    """Rule for a new series starting at `from_start` that continues the original series.

    With COUNT, the count is reduced by the occurrences already used up.
    """
    text = normalize(rule)
    m = re.search(r"COUNT=(\d+)", text)
    if not m:
        return text
    parsed = parse(rule, dtstart)
    used = 0
    for occ in parsed:  # bounded by COUNT
        if occ >= from_start:
            break
        used += 1
    remaining = max(1, int(m.group(1)) - used)
    return text.replace(m.group(0), f"COUNT={remaining}")
