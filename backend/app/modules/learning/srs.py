"""Pure scheduling for spaced repetition (P3.3). No database, no clock: callers pass `now`.

- Cards use FSRS (`fsrs` package) with fuzzing off, so the same history always gives the
  same due date. New cards start in FSRS's learning steps (1 and 10 minutes), so a card
  rated Again comes back within the same review session.
- Topic revisions use a fixed ladder of intervals in days (`user_settings.revision_intervals`).
  Recall 1-2 steps back one rung, 3 repeats the rung, 4 moves up one and 5 skips one."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from fsrs import Card, Rating, Scheduler, State

from app.modules.learning.models import CardState

_TO_FSRS = {
    CardState.learning: State.Learning,
    CardState.review: State.Review,
    CardState.relearning: State.Relearning,
}
_FROM_FSRS = {v: k for k, v in _TO_FSRS.items()}

RATINGS = (1, 2, 3, 4)  # Again, Hard, Good, Easy


@dataclass(frozen=True)
class CardMemory:
    """The FSRS fields stored on `review_cards`, plus our own counters."""

    state: CardState
    step: int | None
    stability: float | None
    difficulty: float | None
    due: datetime
    last_review_at: datetime | None
    reps: int = 0
    lapses: int = 0


def new_card(now: datetime) -> CardMemory:
    return CardMemory(
        state=CardState.learning,
        step=0,
        stability=None,
        difficulty=None,
        due=now,
        last_review_at=None,
    )


def _scheduler(desired_retention: float) -> Scheduler:
    return Scheduler(desired_retention=desired_retention, enable_fuzzing=False)


def _card(m: CardMemory) -> Card:
    return Card(
        card_id=0,
        state=_TO_FSRS[m.state],
        step=m.step,
        stability=m.stability,
        difficulty=m.difficulty,
        due=m.due,
        last_review=m.last_review_at,
    )


def review(m: CardMemory, rating: int, now: datetime, desired_retention: float) -> CardMemory:
    """The card's memory after rating it at `now`. A lapse is forgetting a card that had
    graduated to review."""
    if rating not in RATINGS:
        raise ValueError("rating must be 1-4")
    c, _ = _scheduler(desired_retention).review_card(_card(m), Rating(rating), now)
    return CardMemory(
        state=_FROM_FSRS[c.state],
        step=c.step,
        stability=c.stability,
        difficulty=c.difficulty,
        due=c.due,
        last_review_at=now,
        reps=m.reps + 1,
        lapses=m.lapses + (1 if rating == 1 and m.state == CardState.review else 0),
    )


def preview(m: CardMemory, now: datetime, desired_retention: float) -> dict[int, datetime]:
    """When the card would next be due for each rating, for the rating buttons."""
    s, card = _scheduler(desired_retention), _card(m)
    return {r: s.review_card(card, Rating(r), now)[0].due for r in RATINGS}


# --- topic revision ladder -------------------------------------------------------------

_RECALL_MOVE = {1: -1, 2: -1, 3: 0, 4: 1, 5: 2}


def next_step(step: int, recall: int, rungs: int) -> int:
    """The ladder rung after a revision at `step` rated `recall` (1-5); stays on the top
    rung once there."""
    if recall not in _RECALL_MOVE:
        raise ValueError("recall must be 1-5")
    return max(0, min(rungs - 1, step + _RECALL_MOVE[recall]))


def rung(intervals: list[int], step: int) -> tuple[int, int]:
    """(step, interval_days), with the step clamped to the ladder (it may have shrunk)."""
    step = max(0, min(len(intervals) - 1, step))
    return step, intervals[step]


def due_on(base: date, interval_days: int) -> date:
    return base + timedelta(days=interval_days)
