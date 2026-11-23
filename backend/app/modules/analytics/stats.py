"""The numbers behind /analytics (P6.5). Pure.

Relationships between daily series use Spearman's rank correlation (robust to outliers
and to scales like 1-5 moods), on days where both series have a value. One is reported only
with at least MIN_DAYS paired days and |rho| >= SHOW_AT, and is worded as an association,
never a cause (ADR 0028)."""

import math
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Literal

MIN_DAYS = 14
SHOW_AT = 0.3


def ranks(values: Sequence[float]) -> list[float]:
    """1-based ranks; ties share their average rank."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            out[order[k]] = avg
        i = j + 1
    return out


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    n = len(xs)
    if n < 2:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def spearman(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    return pearson(ranks(xs), ranks(ys))


def strength(rho: float) -> Literal["weak", "moderate", "strong"]:
    a = abs(rho)
    return "strong" if a >= 0.6 else "moderate" if a >= 0.4 else "weak"


def paired(
    x: dict[date, float], y: dict[date, float], lag_days: int = 0
) -> tuple[list[float], list[float]]:
    """Values of x on day d and y on day d + lag, for days where both exist."""
    xs, ys = [], []
    for d in sorted(x):
        other = d + timedelta(days=lag_days)
        if other in y:
            xs.append(x[d])
            ys.append(y[other])
    return xs, ys


def week_start(d: date, starts_on: int) -> date:
    """The first day of d's week; `starts_on` is 0 (Monday) to 6 (Sunday)."""
    return d - timedelta(days=(d.weekday() - starts_on) % 7)


def mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None
