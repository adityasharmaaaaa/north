"""The deterministic scheduler. Pure code: no database, no clock, no LLM.

Given free time (availability minus busy calendar time) and the work to place, it returns
concrete work blocks. It uses OR-Tools CP-SAT with one search worker and a deterministic time
budget, so the same input always gives the same plan.

Model, in minutes from `origin` (a 15-minute grid):
- each task is split into chunks of at most `max_block` minutes; each chunk is an optional
  interval whose start must fit entirely inside one free slot;
- intervals are padded by `break_minutes` and may not overlap (so blocks get breaks);
- chunks of one task run in order, and a chunk is only placed if the previous one is;
- a task starts after every task it depends on has finished;
- per-day and per-week minute caps include work already planned on the calendar;
- at most `max_chunks_per_task_day` chunks of one task on one day (spreads big tasks);
- deadlines are soft: lateness is penalised heavily and reported as a warning;
- a task may be limited to its own `windows` (e.g. "mornings this week") and placed as one
  `single` block (an existing session being moved), near a `preferred` start;
- `group_caps` limit the minutes a set of tasks may take on given days.

Objective: place as many priority-weighted minutes as possible, earlier rather than later
(or, for tasks with a `preferred` start, as close to it as possible).
`validate` re-checks a set of blocks against fresh free time; approval relies on it."""

import math
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from itertools import pairwise
from zoneinfo import ZoneInfo

from ortools.sat.python import cp_model

from app.shared.enums import Priority

GRID = 15
PRIORITY_WEIGHT = {Priority.critical: 8, Priority.high: 4, Priority.medium: 2, Priority.low: 1}
Interval = tuple[datetime, datetime]


@dataclass(frozen=True)
class PlanTask:
    id: uuid.UUID
    minutes: int
    priority: Priority = Priority.medium
    due_at: datetime | None = None
    depends_on: tuple[uuid.UUID, ...] = ()
    # Only place this task inside these intervals (None = anywhere free).
    windows: tuple[Interval, ...] | None = None
    # One block of exactly `minutes` (an existing session being moved), never split.
    single: bool = False
    # Keep the block close to this start instead of as early as possible.
    preferred: datetime | None = None
    # Largest chunk for this task (overrides the global `max_block`).
    max_block: int | None = None


@dataclass(frozen=True)
class GroupCap:
    """At most `minutes` of work from `task_ids` on each local day in `days` (all days when
    None). Used for "no more than an hour of project work a day next week"."""

    task_ids: frozenset[uuid.UUID]
    minutes: int
    days: frozenset[date] | None = None


@dataclass(frozen=True)
class PlanSettings:
    timezone: str
    daily_limit: int | None = None
    weekly_limit: int | None = None
    break_minutes: int = 10
    max_block: int = 90
    min_block: int = 30
    week_starts_on: int = 0  # 0 = Monday
    max_chunks_per_task_day: int = 2
    # Minutes already planned per local day (existing work blocks), counted against the caps.
    planned_by_day: dict[date, int] = field(default_factory=dict)
    group_caps: tuple[GroupCap, ...] = ()


@dataclass(frozen=True)
class Block:
    task_id: uuid.UUID
    start: datetime
    end: datetime

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


@dataclass
class PlanResult:
    blocks: list[Block]
    # task id → minutes that could not be placed
    unplaced: dict[uuid.UUID, int]
    # task id → minutes its last block ends after its deadline
    late: dict[uuid.UUID, int]
    optimal: bool


def chunk_sizes(minutes: int, max_block: int, min_block: int) -> list[int]:
    """Split work into roughly equal grid-aligned chunks of at most `max_block` minutes."""
    if minutes <= 0:
        return []
    total = max(GRID, math.ceil(minutes / GRID) * GRID)
    k = math.ceil(total / max_block)
    size = math.ceil(total / k / GRID) * GRID
    sizes = [size] * (k - 1)
    last = total - size * (k - 1)
    if last > 0:
        sizes.append(last)
    # Fold a stub chunk into its neighbour rather than schedule a 15-minute fragment.
    if len(sizes) > 1 and sizes[-1] < min_block:
        sizes[-2] += sizes.pop()
    return sizes


def _intersect(a: Sequence[Interval], b: Sequence[Interval]) -> list[Interval]:
    out = []
    for lo, hi in a:
        for lo2, hi2 in b:
            s, e = max(lo, lo2), min(hi, hi2)
            if s < e:
                out.append((s, e))
    return sorted(out)


def _ceil_grid(dt: datetime) -> datetime:
    base = dt.replace(second=0, microsecond=0)
    if base < dt:
        base += timedelta(minutes=1)
    extra = (-base.minute) % GRID
    return base + timedelta(minutes=extra)


def plan(
    tasks: Sequence[PlanTask],
    free: Sequence[Interval],
    start: datetime,
    end: datetime,
    settings: PlanSettings,
) -> PlanResult:
    origin = _ceil_grid(start)
    horizon = int((end - origin).total_seconds() // 60)
    zone = ZoneInfo(settings.timezone)

    def off(dt: datetime) -> int:
        return int((dt - origin).total_seconds() // 60)

    def at(minutes: int) -> datetime:
        return origin + timedelta(minutes=minutes)

    slots = [
        (max(0, off(lo)), min(horizon, off(hi)))
        for lo, hi in sorted(free)
        if off(hi) > 0 and off(lo) < horizon
    ]

    # Local days (and weeks) of the horizon, as [lo, hi) offsets.
    days: list[tuple[date, int, int]] = []
    d = origin.astimezone(zone).date()
    while True:
        lo = off(datetime.combine(d, datetime.min.time(), tzinfo=zone))
        hi = off(datetime.combine(d + timedelta(days=1), datetime.min.time(), tzinfo=zone))
        if lo >= horizon:
            break
        days.append((d, max(0, lo), min(horizon, hi)))
        d += timedelta(days=1)

    m = cp_model.CpModel()
    by_id = {t.id: t for t in tasks}
    chunks: dict[uuid.UUID, list[tuple[cp_model.IntVar, cp_model.IntVar, int]]] = {}
    intervals = []
    objective = []
    lateness: dict[uuid.UUID, cp_model.IntVar] = {}
    day_load: dict[int, list[cp_model.LinearExprT]] = defaultdict(list)
    task_day: dict[tuple[uuid.UUID, int], list[cp_model.IntVar]] = defaultdict(list)
    task_load: dict[tuple[uuid.UUID, int], list[cp_model.LinearExprT]] = defaultdict(list)

    def task_slots(t: PlanTask) -> list[tuple[int, int]]:
        if t.windows is None:
            return slots
        allowed = _intersect([(at(lo), at(hi)) for lo, hi in slots], t.windows)
        return [(max(0, off(lo)), min(horizon, off(hi))) for lo, hi in allowed]

    for t in tasks:
        w = PRIORITY_WEIGHT[t.priority]
        chunks[t.id] = []
        sizes = (
            [t.minutes]
            if t.single
            else chunk_sizes(t.minutes, t.max_block or settings.max_block, settings.min_block)
        )
        own_slots = task_slots(t)
        for i, size in enumerate(sizes):
            starts: list[list[int]] = []
            for lo, hi in own_slots:
                first = math.ceil(lo / GRID) * GRID
                if hi - size >= first:
                    starts.append([first, hi - size])
            present = m.new_bool_var(f"p_{t.id}_{i}")
            if not starts:
                m.add(present == 0)
                s = m.new_int_var(0, 0, f"s_{t.id}_{i}")
            else:
                dom = cp_model.Domain.from_intervals(starts)
                # Keep starts on the grid.
                grid = cp_model.Domain.from_values(range(0, horizon + 1, GRID))
                s = m.new_int_var_from_domain(dom.intersection_with(grid), f"s_{t.id}_{i}")
            iv = m.new_optional_fixed_size_interval_var(
                s, size + settings.break_minutes, present, f"i_{t.id}_{i}"
            )
            intervals.append(iv)
            chunks[t.id].append((s, present, size))
            objective.append(present * size * w * 10_000)
            if t.preferred is not None and starts:
                # Stay near the original time: penalise the distance from it.
                dev = m.new_int_var(0, 2 * (horizon + abs(off(t.preferred))), f"dev_{t.id}_{i}")
                m.add_abs_equality(dev, s - off(t.preferred))
                objective.append(-dev * w)
            else:
                objective.append(-s * w)

            in_days = []
            for di, (_, lo, hi) in enumerate(days):
                if not starts or hi <= lo:
                    continue
                b = m.new_bool_var(f"d_{t.id}_{i}_{di}")
                m.add(s >= lo).only_enforce_if(b)
                m.add(s < hi).only_enforce_if(b)
                in_days.append(b)
                day_load[di].append(b * size)
                task_day[(t.id, di)].append(b)
                task_load[(t.id, di)].append(b * size)
            if in_days:
                m.add(sum(in_days) == present)
            else:
                m.add(present == 0)

        # Order the chunks of one task; a later chunk needs the earlier one.
        cs = chunks[t.id]
        for (s0, p0, z0), (s1, p1, _) in pairwise(cs):
            m.add_implication(p1, p0)
            m.add(s1 >= s0 + z0 + settings.break_minutes).only_enforce_if(p1)

        if t.due_at is not None and cs:
            late = m.new_int_var(0, horizon + settings.max_block, f"late_{t.id}")
            # Every present chunk counts: the last present one ends latest.
            for s_c, p_c, z_c in cs:
                m.add(late >= s_c + z_c - off(t.due_at)).only_enforce_if(p_c)
            lateness[t.id] = late
            objective.append(-late * w * 50)

    m.add_no_overlap(intervals)

    for bs in task_day.values():
        if len(bs) > settings.max_chunks_per_task_day:
            m.add(sum(bs) <= settings.max_chunks_per_task_day)

    for group in settings.group_caps:
        for di, (dd, _, _) in enumerate(days):
            if group.days is not None and dd not in group.days:
                continue
            loads = [x for tid in group.task_ids for x in task_load.get((tid, di), [])]
            if loads:
                m.add(sum(loads) <= max(0, group.minutes))

    if settings.daily_limit is not None:
        for di, loads in day_load.items():
            cap = settings.daily_limit - settings.planned_by_day.get(days[di][0], 0)
            m.add(sum(loads) <= max(0, cap))

    if settings.weekly_limit is not None:
        weeks: dict[date, list[int]] = defaultdict(list)
        for di, (dd, _, _) in enumerate(days):
            week = dd - timedelta(days=(dd.weekday() - settings.week_starts_on) % 7)
            weeks[week].append(di)
        for week, dis in weeks.items():
            already = sum(
                v
                for k, v in settings.planned_by_day.items()
                if timedelta(0) <= k - week < timedelta(days=7)
            )
            loads = [x for di in dis for x in day_load.get(di, [])]
            if loads:
                m.add(sum(loads) <= max(0, settings.weekly_limit - already))

    # Dependencies: a task starts after every prerequisite in the plan has finished.
    for t in tasks:
        for dep in t.depends_on:
            if dep not in by_id or not chunks[t.id] or not chunks[dep]:
                continue
            s_dep, p_dep, z_dep = chunks[dep][-1]
            for s_c, p_c, _ in chunks[t.id]:
                m.add_implication(p_c, p_dep)
                m.add(s_c >= s_dep + z_dep + settings.break_minutes).only_enforce_if(p_c)

    m.maximize(sum(objective))
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_deterministic_time = 10.0
    status = solver.solve(m)

    blocks: list[Block] = []
    unplaced: dict[uuid.UUID, int] = {}
    late_out: dict[uuid.UUID, int] = {}
    solved = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    for t in tasks:
        placed = 0
        for s, p, size in chunks[t.id]:
            if solved and solver.value(p):
                start_off = solver.value(s)
                blocks.append(Block(t.id, at(start_off), at(start_off + size)))
                placed += size
        if placed < t.minutes:
            unplaced[t.id] = t.minutes - placed
        if solved and t.id in lateness and solver.value(lateness[t.id]) > 0 and placed:
            late_out[t.id] = solver.value(lateness[t.id])
    blocks.sort(key=lambda b: (b.start, str(b.task_id)))
    return PlanResult(blocks, unplaced, late_out, status == cp_model.OPTIMAL)


def validate(blocks: Sequence[Block], free: Sequence[Interval]) -> list[str]:
    """Problems that make a set of blocks unsafe to write: outside free time, or overlapping
    each other. An empty list means the blocks are valid."""
    problems = []
    for b in blocks:
        if b.end <= b.start:
            problems.append(f"Block at {b.start.isoformat()} has no duration.")
        elif not any(lo <= b.start and b.end <= hi for lo, hi in free):
            problems.append(f"Block at {b.start.isoformat()} is no longer free.")
    ordered = sorted(blocks, key=lambda b: b.start)
    for a, b in pairwise(ordered):
        if b.start < a.end:
            problems.append(f"Blocks at {a.start.isoformat()} and {b.start.isoformat()} overlap.")
    return problems
