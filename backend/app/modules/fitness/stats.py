"""Personal records, pace, volume and weekly targets. Pure functions (no clock, no DB).

Records only count once there is history: the first set of an exercise (or the first run
long enough for a distance) sets the bar quietly, and later ones beat it with a badge."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

# Run distances with a "fastest pace" record, by label.
RUN_DISTANCES: dict[str, int] = {"1k": 1000, "5k": 5000, "10k": 10000}


@dataclass(frozen=True)
class SetLike:
    reps: int | None
    weight_kg: float | None


@dataclass(frozen=True)
class Records:
    max_weight_kg: float | None = None
    best_e1rm_kg: float | None = None
    max_reps: int | None = None


def epley(weight_kg: float, reps: int) -> float:
    """Estimated one-rep max (Epley). A single is its own 1RM; 0 reps estimate nothing."""
    if reps <= 0 or weight_kg <= 0:
        return 0.0
    if reps == 1:
        return weight_kg
    return weight_kg * (1 + reps / 30)


def volume(sets: Iterable[SetLike]) -> float:
    """Sum of reps x weight. Sets without weight (bodyweight, timed) add nothing."""
    return sum((s.reps or 0) * (s.weight_kg or 0) for s in sets)


def records(sets: Iterable[SetLike]) -> Records:
    max_w: float | None = None
    best: float | None = None
    max_r: int | None = None
    for s in sets:
        if s.weight_kg and s.weight_kg > 0 and s.reps:
            max_w = s.weight_kg if max_w is None else max(max_w, s.weight_kg)
            e = epley(s.weight_kg, s.reps)
            best = e if best is None else max(best, e)
        if s.reps:
            max_r = s.reps if max_r is None else max(max_r, s.reps)
    return Records(
        max_weight_kg=max_w,
        best_e1rm_kg=round(best, 2) if best is not None else None,
        max_reps=max_r,
    )


def _breaks(new: SetLike, before: Records) -> list[str]:
    out: list[str] = []
    w, r = new.weight_kg or 0, new.reps or 0
    if w > 0 and r > 0:
        if before.max_weight_kg is None or w > before.max_weight_kg:
            out.append("weight")
        if before.best_e1rm_kg is None or round(epley(w, r), 2) > before.best_e1rm_kg:
            out.append("e1rm")
    if r > 0 and before.max_reps is not None and r > before.max_reps:
        out.append("reps")
    return out


def set_records(new: SetLike, previous: Sequence[SetLike]) -> list[str]:
    """Which records `new` breaks against every earlier set of the exercise:
    "weight", "e1rm" and/or "reps". Nothing while there is no history."""
    return _breaks(new, records(previous)) if previous else []


def annotate_sets(sets: Sequence[SetLike]) -> list[list[str]]:
    """`set_records` for every set of one exercise, given oldest first."""
    out: list[list[str]] = []
    best: Records | None = None
    for s in sets:
        out.append(_breaks(s, best) if best is not None else [])
        best = records([s]) if best is None else _merge(best, s)
    return out


def _merge(r: Records, s: SetLike) -> Records:
    one = records([s])
    return Records(
        max_weight_kg=_max(r.max_weight_kg, one.max_weight_kg),
        best_e1rm_kg=_max(r.best_e1rm_kg, one.best_e1rm_kg),
        max_reps=_max(r.max_reps, one.max_reps),
    )


def _max[T: (int, float)](a: T | None, b: T | None) -> T | None:
    if a is None:
        return b
    return a if b is None else max(a, b)


def pace_s_per_km(distance_m: int, duration_s: int) -> float:
    return duration_s / (distance_m / 1000)


@dataclass(frozen=True)
class RunLike:
    distance_m: int
    duration_s: int


def best_efforts(runs: Iterable[RunLike]) -> dict[str, float]:
    """Fastest pace (s/km) over each record distance, from runs at least that long."""
    best: dict[str, float] = {}
    for r in runs:
        p = pace_s_per_km(r.distance_m, r.duration_s)
        for label, d in RUN_DISTANCES.items():
            if r.distance_m >= d and (label not in best or p < best[label]):
                best[label] = p
    return best


def run_records(new: RunLike, previous: Iterable[RunLike]) -> list[str]:
    """Record distances where `new` is faster than every earlier qualifying run."""
    before = best_efforts(previous)
    p = pace_s_per_km(new.distance_m, new.duration_s)
    return [
        label
        for label, d in RUN_DISTANCES.items()
        if new.distance_m >= d and label in before and p < before[label]
    ]


def annotate_runs(runs: Sequence[RunLike]) -> list[list[str]]:
    """`run_records` for every run, given oldest first."""
    return [run_records(r, runs[:i]) for i, r in enumerate(runs)]


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def workout_adherence(
    per_day: Mapping[date, int], target: int, start: date, today: date, days: int = 30
) -> float | None:
    """Share of the weekly workout target met over the last `days` days, in whole Mon-Sun
    weeks (the habits rule): a past week asks for `target` (fewer when cut short by
    `start`), the current week only counts what's done so far. None with nothing due."""
    if target <= 0:
        return None
    lo = max(start, week_start(max(start, today - timedelta(days=days - 1))))
    if lo > today:
        return None
    done = due = 0
    ws = week_start(lo)
    while ws <= today:
        first, last = max(ws, lo), min(ws + timedelta(days=6), today)
        hit = sum(n for d, n in per_day.items() if first <= d <= last)
        open_week = ws == week_start(today)
        need = min(target, hit if open_week else (last - first).days + 1)
        done += min(hit, need)
        due += need
        ws += timedelta(days=7)
    return done / due if due else None


def rolling_mean(points: Sequence[tuple[date, float]], window: int = 7) -> list[float]:
    """For each (day, value), the mean of values within the `window` days ending that day."""
    out = []
    for d, _ in points:
        lo = d - timedelta(days=window - 1)
        vals = [v for x, v in points if lo <= x <= d]
        out.append(round(sum(vals) / len(vals), 2))
    return out
