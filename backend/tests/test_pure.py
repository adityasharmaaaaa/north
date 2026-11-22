"""Pure functions: fractional ordering, RRULE handling, recurrence expansion across DST,
free-time arithmetic, progress and health formulas."""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.modules.calendar.expand import expand_series, free_slots, merge, subtract
from app.modules.calendar.models import CalendarEvent
from app.modules.goals.progress import (
    Weights,
    compute_health,
    compute_progress,
    forecast_completion,
    metric_progress,
)
from app.shared import recurrence
from app.shared.enums import AvailabilityPurpose, GoalStatus, ProgressMode
from app.shared.ordering import DIGITS, key_between

# --- ordering ----------------------------------------------------------------------------


def test_key_between_basics() -> None:
    a = key_between(None, None)
    b = key_between(a, None)
    c = key_between(None, a)
    assert c < a < b
    m = key_between(a, b)
    assert a < m < b


def test_key_between_rejects_bad_bounds() -> None:
    with pytest.raises(ValueError):
        key_between("b", "a")
    with pytest.raises(ValueError):
        key_between("a0", None)


keys = st.text(alphabet=DIGITS, min_size=1, max_size=6).filter(lambda k: not k.endswith("0"))


@given(keys, keys)
def test_key_between_property(x: str, y: str) -> None:
    if x == y:
        return
    lo, hi = sorted([x, y])
    k = key_between(lo, hi)
    assert lo < k < hi
    assert not k.endswith("0")


@given(st.lists(st.booleans(), min_size=1, max_size=60))
def test_repeated_inserts_stay_ordered(sides: list[bool]) -> None:
    """Inserting repeatedly at one edge or between neighbours never breaks the order."""
    ordered = [key_between(None, None)]
    for left in sides:
        if left:
            ordered.insert(0, key_between(None, ordered[0]))
        else:
            ordered.insert(1, key_between(ordered[0], ordered[1] if len(ordered) > 1 else None))
    assert ordered == sorted(ordered)
    assert len(set(ordered)) == len(ordered)


# --- recurrence ---------------------------------------------------------------------------

IST = ZoneInfo("Asia/Kolkata")
NY = ZoneInfo("America/New_York")


def test_normalize_and_validate() -> None:
    assert recurrence.normalize("rrule:freq=weekly;byday=mo") == "FREQ=WEEKLY;BYDAY=MO"
    with pytest.raises(recurrence.RuleError):
        recurrence.normalize("FREQ=HOURLY")
    with pytest.raises(recurrence.RuleError):
        recurrence.normalize("DTSTART:20260101T000000\nFREQ=DAILY")
    with pytest.raises(recurrence.RuleError):
        recurrence.validate("FREQ=DAILY;UNTIL=20200101", datetime(2026, 1, 1, tzinfo=IST))


def test_wall_clock_survives_dst() -> None:
    start = datetime(2026, 3, 2, 9, 0, tzinfo=NY)  # before the March DST switch
    occ = recurrence.occurrences(
        "FREQ=WEEKLY;BYDAY=MO",
        start,
        datetime(2026, 3, 1, tzinfo=UTC),
        datetime(2026, 3, 20, tzinfo=UTC),
    )
    assert [o.astimezone(NY).hour for o in occ] == [9, 9, 9]
    utc_hours = [o.astimezone(UTC).hour for o in occ]
    assert utc_hours[0] == 14 and utc_hours[-1] == 13  # the UTC instant shifts, not 09:00


def test_naive_until_is_local() -> None:
    start = datetime(2026, 1, 1, 22, 0, tzinfo=IST)
    last = recurrence.last_occurrence("FREQ=DAILY;UNTIL=20260103", start)
    assert last == datetime(2026, 1, 3, 22, 0, tzinfo=IST)


def test_truncate_and_remaining_rule() -> None:
    start = datetime(2026, 1, 1, 9, 0, tzinfo=IST)
    split = datetime(2026, 1, 4, 9, 0, tzinfo=IST)
    head = recurrence.truncate_before("FREQ=DAILY;COUNT=10", start, split)
    assert head is not None and "COUNT" not in head
    assert recurrence.last_occurrence(head, start) == datetime(2026, 1, 3, 9, 0, tzinfo=IST)
    assert recurrence.remaining_rule("FREQ=DAILY;COUNT=10", start, split) == "FREQ=DAILY;COUNT=7"
    assert recurrence.truncate_before("FREQ=DAILY", start, start) is None


@given(
    st.datetimes(min_value=datetime(2025, 1, 1), max_value=datetime(2027, 12, 31)),
    st.sampled_from(["Asia/Kolkata", "America/New_York", "Europe/London", "UTC"]),
    st.sampled_from(["FREQ=DAILY", "FREQ=WEEKLY;BYDAY=MO,TH", "FREQ=MONTHLY;BYMONTHDAY=15"]),
    st.integers(min_value=1, max_value=40),
)
def test_expansion_is_ordered_unique_and_in_window(
    naive: datetime, zone: str, rule: str, days: int
) -> None:
    dtstart = naive.replace(tzinfo=ZoneInfo(zone), microsecond=0)
    lo = dtstart.astimezone(UTC) + timedelta(days=days // 3)
    hi = lo + timedelta(days=days)
    occ = recurrence.occurrences(rule, dtstart, lo, hi)
    assert occ == sorted(occ)
    assert len(set(occ)) == len(occ)
    assert all(lo <= o < hi for o in occ)
    # Wall-clock time is preserved in the series' zone (except where DST skips that hour).
    wall = dtstart.time()
    assert all(
        o.astimezone(ZoneInfo(zone)).time() == wall
        or ZoneInfo(zone).utcoffset(o.replace(tzinfo=None)) != dtstart.utcoffset()
        for o in occ
    )


def _series(**kw: object) -> CalendarEvent:
    values: dict[str, object] = dict(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        kind="event",
        title="Class",
        all_day=False,
        timezone="Asia/Kolkata",
        recurrence_rule="FREQ=DAILY",
        busy=True,
    )
    values.update(kw)
    return CalendarEvent(**values)


def test_expand_series_skips_exceptions_and_overlaps_window() -> None:
    start = datetime(2026, 1, 5, 9, 0, tzinfo=IST).astimezone(UTC)
    ev = _series(start_at=start, end_at=start + timedelta(hours=1))
    lo = start + timedelta(minutes=30)  # mid-way through the first occurrence
    occ = expand_series(ev, lo, lo + timedelta(days=3), skip={start + timedelta(days=1)})
    starts = [o.start_at for o in occ]
    assert starts == [start, start + timedelta(days=2), start + timedelta(days=3)]
    assert occ[0].occurrence_id == f"{ev.id}:{start.isoformat()}"


def test_expand_all_day_series() -> None:
    ev = _series(
        all_day=True,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 2),
        recurrence_rule="FREQ=WEEKLY",
    )
    lo = datetime(2025, 12, 31, tzinfo=UTC)
    occ = expand_series(ev, lo, lo + timedelta(days=15))
    assert [o.start_date for o in occ] == [date(2026, 1, 1), date(2026, 1, 8), date(2026, 1, 15)]


# --- free time ----------------------------------------------------------------------------


@dataclass
class W:
    weekday: int
    start_time: time
    end_time: time
    purpose: AvailabilityPurpose = AvailabilityPurpose.general


def test_merge_and_subtract() -> None:
    t = datetime(2026, 1, 1, tzinfo=UTC)
    h = timedelta(hours=1)
    assert merge([(t, t + h), (t + h / 2, t + 2 * h), (t + 3 * h, t + 4 * h)]) == [
        (t, t + 2 * h),
        (t + 3 * h, t + 4 * h),
    ]
    assert subtract((t, t + 4 * h), [(t + h, t + 2 * h)]) == [(t, t + h), (t + 2 * h, t + 4 * h)]
    assert subtract((t, t + h), [(t - h, t + 2 * h)]) == []


def test_free_slots_in_user_timezone() -> None:
    # Monday 2026-01-05, availability 09:00-12:00 IST, busy 10:00-10:30 IST.
    day = date(2026, 1, 5)
    windows = [W(0, time(9), time(12))]
    busy_start = datetime.combine(day, time(10), tzinfo=IST).astimezone(UTC)
    lo = datetime.combine(day, time(0), tzinfo=IST).astimezone(UTC)
    slots = free_slots(
        windows,
        [(busy_start, busy_start + timedelta(minutes=30))],
        "Asia/Kolkata",
        lo,
        lo + timedelta(days=1),
    )
    assert [(s.start.astimezone(IST).time(), s.minutes) for s in slots] == [
        (time(9), 60),
        (time(10, 30), 90),
    ]


@given(st.lists(st.tuples(st.integers(0, 600), st.integers(1, 120)), max_size=8))
def test_free_never_overlaps_busy(raw: list[tuple[int, int]]) -> None:
    base = datetime(2026, 1, 5, tzinfo=IST).astimezone(UTC)  # Monday
    busy = [(base + timedelta(minutes=s), base + timedelta(minutes=s + d)) for s, d in raw]
    slots = free_slots(
        [W(0, time(0), time(10))],
        busy,
        "Asia/Kolkata",
        base,
        base + timedelta(days=1),
        min_minutes=1,
    )
    for s in slots:
        for b0, b1 in busy:
            assert s.end <= b0 or s.start >= b1
    free = sum(s.minutes for s in slots)
    busy_minutes = sum(
        int((min(b1, base + timedelta(hours=10)) - max(b0, base)).total_seconds() // 60)
        for b0, b1 in merge(busy)
        if b0 < base + timedelta(hours=10)
    )
    assert free <= 600 - busy_minutes


# --- progress and health ------------------------------------------------------------------


@dataclass
class G:
    id: uuid.UUID
    parent_goal_id: uuid.UUID | None = None
    status: GoalStatus = GoalStatus.active
    progress_mode: ProgressMode = ProgressMode.tasks
    manual_progress: Decimal | None = None
    metric_start: Decimal | None = None
    metric_target: Decimal | None = None
    metric_current: Decimal | None = None


def test_progress_modes_and_children() -> None:
    parent, child, manual, metric, done = (G(uuid.uuid4()) for _ in range(5))
    child.parent_goal_id = parent.id
    manual.progress_mode, manual.manual_progress = ProgressMode.manual, Decimal("0.4")
    metric.progress_mode = ProgressMode.metric
    metric.metric_start, metric.metric_target, metric.metric_current = (
        Decimal(0),
        Decimal(100000),
        Decimal(25000),
    )
    done.status = GoalStatus.completed
    weights = {parent.id: Weights(total=100, done=50), child.id: Weights(total=60, done=60)}
    p = compute_progress([parent, child, manual, metric, done], weights)  # type: ignore[list-item]
    assert p[child.id] == 1.0
    assert p[parent.id] == pytest.approx(0.75)  # mean of own 0.5 and children 1.0
    assert p[manual.id] == pytest.approx(0.4)
    assert p[metric.id] == pytest.approx(0.25)
    assert p[done.id] == 1.0


def test_metric_progress_clamps_and_handles_decreasing_targets() -> None:
    assert metric_progress(Decimal(80), Decimal(70), Decimal(75)) == pytest.approx(0.5)
    assert metric_progress(Decimal(0), Decimal(10), Decimal(20)) == 1.0
    assert metric_progress(Decimal(0), Decimal(10), None) == 0.0


@pytest.mark.parametrize(
    ("progress", "today_offset", "expected"),
    [
        (0.5, 50, "on_track"),
        (0.41, 50, "on_track"),  # 9pp behind
        (0.30, 50, "at_risk"),  # 20pp behind
        (0.20, 50, "off_track"),  # 30pp behind
        (0.99, 101, "off_track"),  # past the target date
    ],
)
def test_health_thresholds(progress: float, today_offset: int, expected: str) -> None:
    start = date(2026, 1, 1)
    health = compute_health(
        progress,
        start,
        start + timedelta(days=100),
        start + timedelta(days=today_offset),
        GoalStatus.active,
    )
    assert health is not None and health.status == expected


def test_health_absent_without_target_or_when_done() -> None:
    d = date(2026, 1, 1)
    assert compute_health(0.1, d, None, d, GoalStatus.active) is None
    assert compute_health(0.1, d, d, d, GoalStatus.completed) is None


def test_forecast() -> None:
    start = date(2026, 1, 1)
    assert forecast_completion(0.5, start, start + timedelta(days=10)) == start + timedelta(days=20)
    assert forecast_completion(0, start, start + timedelta(days=10)) is None
