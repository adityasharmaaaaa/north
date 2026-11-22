"""Pure recurrence expansion and free-time arithmetic. No database access here, so the
Phase 2 scheduler can reuse these functions directly."""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from app.modules.calendar.models import CalendarEvent
from app.shared import recurrence
from app.shared.enums import AvailabilityPurpose

# --- time spans ------------------------------------------------------------------------


def all_day_span(start: date, end: date, tz_name: str) -> tuple[datetime, datetime]:
    zone = ZoneInfo(tz_name)
    return (
        datetime.combine(start, time.min, tzinfo=zone).astimezone(UTC),
        datetime.combine(end, time.min, tzinfo=zone).astimezone(UTC),
    )


def event_span(ev: CalendarEvent) -> tuple[datetime, datetime]:
    if ev.all_day:
        assert ev.start_date is not None and ev.end_date is not None
        return all_day_span(ev.start_date, ev.end_date, ev.timezone)
    assert ev.start_at is not None and ev.end_at is not None
    return ev.start_at, ev.end_at


def series_dtstart(ev: CalendarEvent) -> datetime:
    """The series anchor as an aware datetime in the event's zone (keeps wall-clock time)."""
    zone = ZoneInfo(ev.timezone)
    if ev.all_day:
        assert ev.start_date is not None
        return datetime.combine(ev.start_date, time.min, tzinfo=zone)
    assert ev.start_at is not None
    return ev.start_at.astimezone(zone)


def series_duration(ev: CalendarEvent) -> timedelta:
    if ev.all_day:
        assert ev.start_date is not None and ev.end_date is not None
        return timedelta(days=(ev.end_date - ev.start_date).days)
    assert ev.start_at is not None and ev.end_at is not None
    return ev.end_at - ev.start_at


def compute_until(ev: CalendarEvent) -> datetime | None:
    """End of the last occurrence for a bounded series, else None."""
    if not ev.recurrence_rule:
        return None
    last = recurrence.last_occurrence(ev.recurrence_rule, series_dtstart(ev))
    if last is None:
        return None
    if ev.all_day:
        days = series_duration(ev).days
        return all_day_span(last.date(), last.date() + timedelta(days=days), ev.timezone)[1]
    return last.astimezone(UTC) + series_duration(ev)


# --- occurrences -----------------------------------------------------------------------


@dataclass
class Occurrence:
    row: CalendarEvent  # the row whose fields describe this occurrence
    series_id: uuid.UUID | None  # set when the occurrence belongs to a recurring series
    original_start: datetime | None  # its slot in the series (UTC)
    start_at: datetime | None = None
    end_at: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None

    @property
    def occurrence_id(self) -> str:
        if self.series_id is None or self.original_start is None:
            return str(self.row.id)
        return f"{self.series_id}:{self.original_start.astimezone(UTC).isoformat()}"

    @property
    def span(self) -> tuple[datetime, datetime]:
        if self.row.all_day:
            assert self.start_date is not None and self.end_date is not None
            return all_day_span(self.start_date, self.end_date, self.row.timezone)
        assert self.start_at is not None and self.end_at is not None
        return self.start_at, self.end_at


def single(ev: CalendarEvent) -> Occurrence:
    return Occurrence(
        row=ev,
        series_id=ev.recurrence_parent_id,
        original_start=ev.original_start_at,
        start_at=ev.start_at,
        end_at=ev.end_at,
        start_date=ev.start_date,
        end_date=ev.end_date,
    )


def expand_series(
    ev: CalendarEvent,
    window_start: datetime,
    window_end: datetime,
    skip: set[datetime] | None = None,
) -> list[Occurrence]:
    """Occurrences of series `ev` overlapping [window_start, window_end), minus `skip`
    (original starts that have an exception row)."""
    assert ev.recurrence_rule
    skip = skip or set()
    dtstart = series_dtstart(ev)
    duration = series_duration(ev)
    out: list[Occurrence] = []
    for local_start in recurrence.occurrences(
        ev.recurrence_rule, dtstart, window_start - duration, window_end
    ):
        key = local_start.astimezone(UTC)
        if key in skip:
            continue
        if ev.all_day:
            occ = Occurrence(
                row=ev,
                series_id=ev.id,
                original_start=key,
                start_date=local_start.date(),
                end_date=local_start.date() + timedelta(days=duration.days),
            )
        else:
            occ = Occurrence(
                row=ev, series_id=ev.id, original_start=key, start_at=key, end_at=key + duration
            )
        if occ.span[1] > window_start:
            out.append(occ)
    return out


def is_occurrence(ev: CalendarEvent, original_start: datetime) -> bool:
    assert ev.recurrence_rule
    hits = recurrence.occurrences(
        ev.recurrence_rule,
        series_dtstart(ev),
        original_start,
        original_start + timedelta(microseconds=1),
    )
    return bool(hits) and hits[0].astimezone(UTC) == original_start.astimezone(UTC)


# --- free time -------------------------------------------------------------------------


class WindowLike(Protocol):
    weekday: int  # 0 = Monday
    start_time: time
    end_time: time
    purpose: AvailabilityPurpose


@dataclass
class Slot:
    start: datetime
    end: datetime
    purpose: AvailabilityPurpose

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


Interval = tuple[datetime, datetime]


def merge(intervals: Iterable[Interval]) -> list[Interval]:
    out: list[Interval] = []
    for start, end in sorted(i for i in intervals if i[1] > i[0]):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out


def subtract(base: Interval, busy: Sequence[Interval]) -> list[Interval]:
    """`base` minus merged, sorted `busy` intervals."""
    pieces: list[Interval] = []
    cursor = base[0]
    for b_start, b_end in busy:
        if b_end <= cursor:
            continue
        if b_start >= base[1]:
            break
        if b_start > cursor:
            pieces.append((cursor, min(b_start, base[1])))
        cursor = max(cursor, b_end)
        if cursor >= base[1]:
            break
    if cursor < base[1]:
        pieces.append((cursor, base[1]))
    return pieces


def availability(
    windows: Sequence[WindowLike], tz_name: str, start: datetime, end: datetime
) -> list[Slot]:
    """Weekly availability windows as concrete UTC intervals clipped to [start, end)."""
    zone = ZoneInfo(tz_name)
    day = start.astimezone(zone).date() - timedelta(days=1)
    last = end.astimezone(zone).date()
    out: list[Slot] = []
    while day <= last:
        for w in windows:
            if w.weekday != day.weekday():
                continue
            w_start = datetime.combine(day, w.start_time, tzinfo=zone).astimezone(UTC)
            w_end = datetime.combine(day, w.end_time, tzinfo=zone).astimezone(UTC)
            lo, hi = max(w_start, start), min(w_end, end)
            if hi > lo:
                out.append(Slot(lo, hi, w.purpose))
        day += timedelta(days=1)
    return sorted(out, key=lambda s: s.start)


def free_slots(
    windows: Sequence[WindowLike],
    busy: Iterable[Interval],
    tz_name: str,
    start: datetime,
    end: datetime,
    min_minutes: int = 5,
) -> list[Slot]:
    """Availability windows minus busy time. Slots shorter than `min_minutes` are dropped."""
    merged = merge(busy)
    out: list[Slot] = []
    for slot in availability(windows, tz_name, start, end):
        for lo, hi in subtract((slot.start, slot.end), merged):
            piece = Slot(lo, hi, slot.purpose)
            if piece.minutes >= min_minutes:
                out.append(piece)
    return out
