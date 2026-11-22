"""Money rules: due dates, yearly cost, months, savings forecasts and the purchase check.
Pure functions (no clock, no DB). Amounts are integer paise."""

import calendar
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from app.modules.finance.models import Cadence

Verdict = Literal["go", "think", "wait"]
Priority = Literal["low", "medium", "high"]

# Periods per year, for a recurring payment's yearly cost.
PER_YEAR: dict[Cadence, int] = {Cadence.weekly: 52, Cadence.monthly: 12, Cadence.yearly: 1}
# A purchase above this share of free cash is a stretch.
STRETCH_SHARE = 0.5
# A purchase that takes more than this many months of saving is a stretch.
STRETCH_MONTHS = 3.0


def month_start(d: date) -> date:
    return d.replace(day=1)


def month_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def add_months(d: date, months: int, anchor_day: int | None = None) -> date:
    """`d` moved by whole months, keeping `anchor_day` (default d.day), clamped to the
    month's length, so a payment due on the 31st falls on the 30th or 28th, then back."""
    idx = d.year * 12 + d.month - 1 + months
    year, month = divmod(idx, 12)
    day = min(anchor_day or d.day, calendar.monthrange(year, month + 1)[1])
    return date(year, month + 1, day)


def next_due(due: date, cadence: Cadence, anchor: date) -> date:
    if cadence == Cadence.weekly:
        return due + timedelta(days=7)
    return add_months(due, 1 if cadence == Cadence.monthly else 12, anchor.day)


def dues_between(due: date, cadence: Cadence, anchor: date, last: date) -> list[date]:
    """Every due day from `due` up to and including `last`."""
    out: list[date] = []
    while due <= last and len(out) < 400:
        out.append(due)
        due = next_due(due, cadence, anchor)
    return out


def yearly_cost(amount_paise: int, cadence: Cadence) -> int:
    return amount_paise * PER_YEAR[cadence]


def valued_balance(
    ledger_flows: Sequence[tuple[date, int]], valuation: tuple[date, int] | None
) -> int | None:
    """An investment account's value: its latest valuation plus money moved in or out after
    that day. None without a valuation (the ledger balance is used instead)."""
    if valuation is None:
        return None
    as_of, value = valuation
    return value + sum(amount for day, amount in ledger_flows if day > as_of)


def months_until(today: date, target: date) -> float:
    return max((target - today).days, 0) / (365.25 / 12)


@dataclass(frozen=True)
class SavingsForecast:
    progress: float
    remaining_paise: int
    # Saving needed per month to hit the target date (None without one, or when done).
    monthly_needed_paise: int | None
    # When the target is reached at the current saving rate (None without a rate).
    eta: date | None


def savings_forecast(
    balance: int,
    target: int,
    target_date: date | None,
    today: date,
    monthly_rate: int,
) -> SavingsForecast:
    remaining = max(target - balance, 0)
    progress = max(0.0, min(1.0, balance / target)) if target > 0 else 0.0
    needed = None
    if target_date is not None and remaining > 0:
        months = months_until(today, target_date)
        needed = remaining if months < 1 else round(remaining / months)
    eta: date | None = today if remaining == 0 else None
    if remaining > 0 and monthly_rate > 0:
        eta = today + timedelta(days=round(remaining / monthly_rate * 365.25 / 12))
    return SavingsForecast(progress, remaining, needed, eta)


def saving_rate(months: Sequence[tuple[int, int]]) -> int:
    """Average net saving (income - expense) per month over full past months."""
    if not months:
        return 0
    return round(sum(i - e for i, e in months) / len(months))


@dataclass(frozen=True)
class GoalImpact:
    name: str
    affected: bool
    progress_before: float
    progress_after: float
    delay_days: int | None  # None when there is no saving rate to measure it by


@dataclass
class PurchaseResult:
    verdict: Verdict
    free_cash_paise: int
    free_after_paise: int
    budget_room_paise: int | None
    months_of_saving: float | None
    reasons: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class GoalState:
    name: str
    balance: int
    target: int
    affected: bool


def purchase_check(
    price: int,
    *,
    liquid: int,
    commitments: int,
    budget_room: int | None,
    monthly_rate: int,
    usefulness: int,
    priority: Priority,
) -> PurchaseResult:
    """Money decides first (can it be paid without touching commitments, does it fit the
    month, how long to save it back); usefulness and priority then move the verdict one
    step either way. Every reason that counted is listed."""
    free = liquid - commitments
    after = free - price
    months = round(price / monthly_rate, 1) if monthly_rate > 0 else None
    reasons: list[str] = []

    if price > free:
        verdict: Verdict = "wait"
        reasons.append("It costs more than your free cash after upcoming commitments.")
    else:
        stretch = False
        if price > free * STRETCH_SHARE:
            stretch = True
            reasons.append("It takes more than half of your free cash.")
        if budget_room is not None and price > budget_room:
            stretch = True
            reasons.append("It goes over this month's budget for the category.")
        if months is None:
            stretch = True
            reasons.append("You haven't been saving lately, so nothing refills it.")
        elif months > STRETCH_MONTHS:
            stretch = True
            reasons.append(f"It takes about {months:g} months of saving to earn back.")
        verdict = "think" if stretch else "go"
        if not stretch:
            reasons.append("It fits your free cash and this month's budget.")

    valued = usefulness >= 4 and priority == "high"
    low_value = usefulness <= 2 and priority == "low"
    if verdict == "think" and valued:
        verdict = "go"
        reasons.append("You rate it very useful and high priority, so it's worth stretching.")
    elif verdict == "go" and low_value:
        verdict = "think"
        reasons.append("It's affordable, but you rate it low on usefulness and priority.")
    elif verdict == "wait" and valued:
        reasons.append("It matters to you: save for it as a savings goal.")
    return PurchaseResult(verdict, free, after, budget_room, months, reasons)


def goal_impacts(price: int, goals: Sequence[GoalState], monthly_rate: int) -> list[GoalImpact]:
    """How a purchase moves each savings goal. A goal is affected when the purchase is paid
    from its account (or from no account in particular); it loses the price from its
    balance and is pushed back by the time it takes to save the price again."""
    out: list[GoalImpact] = []
    for g in goals:
        before = max(0.0, min(1.0, g.balance / g.target)) if g.target else 0.0
        if not g.affected:
            out.append(GoalImpact(g.name, False, before, before, 0))
            continue
        after = max(0.0, min(1.0, (g.balance - price) / g.target)) if g.target else 0.0
        delay = round(price / monthly_rate * 365.25 / 12) if monthly_rate > 0 else None
        out.append(GoalImpact(g.name, True, before, after, delay))
    return out
