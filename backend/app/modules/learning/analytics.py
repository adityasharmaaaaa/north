"""Learning analytics (P3.5): read models in the user's timezone over the same whole-week
window as focus analytics. Nothing is stored.

The point is real progress, not time spent (SPEC §7), so hours per subject sit next to
topics completed, confidence, card retention and review adherence:
- **Study time:** finished sessions whose topic (the task's, or the session's own for ad-hoc
  study) belongs to a subject, per week and subject, and per day for consistency.
- **Retention:** recall attempts on cards already in the review state that were rated Hard or
  better. Learning-step reviews are excluded; they measure first exposure, not memory.
- **Adherence:** a card review is on time when it happens on or before the local day its
  previous review said it was due (a card's first review has no due day and is skipped). A
  topic revision is on time when it is done on or before `due_on`. Anything overdue right
  now is reported separately, because it hasn't been done yet."""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds, local_today, utcnow
from app.modules.calendar import service as calendar
from app.modules.learning.models import (
    CardReview,
    CardState,
    ReviewCard,
    Subject,
    Topic,
    TopicRevision,
    TopicStatus,
)
from app.modules.learning.schemas import (
    Adherence,
    ConfidenceBucket,
    LearningAnalytics,
    LearningWeek,
    StudyDay,
    SubjectMinutes,
    SubjectRef,
)
from app.modules.sessions.analytics import started_at, week_start, window
from app.modules.sessions.models import WorkSession
from app.modules.sessions.service import DONE
from app.modules.tasks import service as tasks
from app.modules.users import service as users


def streaks(days: Iterable[StudyDay], today: date) -> tuple[int, int]:
    """(current, longest) runs of consecutive study days. Today without study yet doesn't
    break the current streak; it just isn't counted."""
    studied = {d.day for d in days if d.minutes > 0}
    current = 0
    cursor = today if today in studied else today - timedelta(days=1)
    while cursor in studied:
        current += 1
        cursor -= timedelta(days=1)
    longest = run = 0
    prev: date | None = None
    for d in sorted(studied):
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        longest = max(longest, run)
        prev = d
    return current, longest


def _ratio(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


async def _study_rows(
    db: AsyncSession, user_id: uuid.UUID, start: datetime, end: datetime
) -> list[tuple[datetime, int, uuid.UUID]]:
    """(start, minutes, subject) of finished study sessions starting in [start, end)."""
    topic_id = sa.func.coalesce(tasks.Task.topic_id, WorkSession.topic_id)
    at = started_at()
    rows = await db.execute(
        sa.select(at, WorkSession.actual_minutes, Topic.subject_id)
        .select_from(WorkSession)
        .outerjoin(tasks.Task, tasks.Task.id == WorkSession.task_id)
        .outerjoin(
            calendar.CalendarEvent, calendar.CalendarEvent.id == WorkSession.calendar_event_id
        )
        .join(Topic, Topic.id == topic_id)
        .where(
            WorkSession.user_id == user_id,
            WorkSession.status.in_(DONE),
            at >= start,
            at < end,
        )
    )
    return [(r[0], r[1] or 0, r[2]) for r in rows if r[0] is not None]


async def week_minutes(db: AsyncSession, user: users.User) -> int:
    """Study minutes so far this week (the dashboard's "Learning hours" stat)."""
    settings = await users.get_settings(db, user.id)
    today = local_today(user.timezone)
    start, _ = day_bounds(week_start(today, settings.week_starts_on), user.timezone)
    _, end = day_bounds(today, user.timezone)
    return sum(m for _, m, _ in await _study_rows(db, user.id, start, end))


@dataclass(frozen=True)
class PeriodLearning:
    minutes: int
    # (subject name, minutes), most studied first.
    by_subject: list[tuple[str, int]]
    topics_completed: list[str]
    card_reviews: int


async def period(
    db: AsyncSession, user_id: uuid.UUID, start: datetime, end: datetime
) -> PeriodLearning:
    """Study time, topics completed and card reviews in [start, end) (weekly reviews)."""
    per_subject: dict[uuid.UUID, int] = defaultdict(int)
    for _, minutes, subject_id in await _study_rows(db, user_id, start, end):
        per_subject[subject_id] += minutes
    rows = await db.execute(
        sa.select(Subject.id, Subject.name).where(Subject.id.in_(list(per_subject)))
    )
    names: dict[uuid.UUID, str] = {sid: name for sid, name in rows.all()}
    done = await db.scalars(
        sa.select(Topic.title)
        .where(
            Topic.user_id == user_id,
            Topic.status == TopicStatus.completed,
            Topic.completed_at >= start,
            Topic.completed_at < end,
        )
        .order_by(Topic.completed_at)
    )
    reviews = await db.scalar(
        sa.select(sa.func.count()).where(
            CardReview.user_id == user_id,
            CardReview.reviewed_at >= start,
            CardReview.reviewed_at < end,
        )
    )
    by_subject = sorted(
        ((names.get(sid, "Subject"), m) for sid, m in per_subject.items() if m),
        key=lambda x: -x[1],
    )
    return PeriodLearning(
        minutes=sum(per_subject.values()),
        by_subject=by_subject,
        topics_completed=list(done.all()),
        card_reviews=int(reviews or 0),
    )


async def analytics(db: AsyncSession, user: users.User, weeks: int) -> LearningAnalytics:
    settings = await users.get_settings(db, user.id)
    zone = ZoneInfo(user.timezone)
    now = utcnow()
    today = local_today(user.timezone, now)
    firsts = window(today, weeks, settings.week_starts_on)
    first_day = firsts[0]
    start, _ = day_bounds(first_day, user.timezone)
    today_start, end = day_bounds(today, user.timezone)

    def local(instant: datetime) -> date:
        return instant.astimezone(zone).date()

    def week_of(instant: datetime) -> date:
        return week_start(local(instant), settings.week_starts_on)

    # Study time per week by subject and per day.
    by_week: dict[date, dict[uuid.UUID, int]] = defaultdict(lambda: defaultdict(int))
    by_day: dict[date, int] = defaultdict(int)
    studied_subjects: set[uuid.UUID] = set()
    for at, minutes, subject_id in await _study_rows(db, user.id, start, end):
        by_week[week_of(at)][subject_id] += minutes
        by_day[local(at)] += minutes
        if minutes:
            studied_subjects.add(subject_id)

    subjects = (
        await db.scalars(
            sa.select(Subject)
            .where(
                Subject.user_id == user.id,
                sa.or_(Subject.archived_at.is_(None), Subject.id.in_(studied_subjects)),
            )
            .order_by(Subject.archived_at.is_not(None), Subject.position)
        )
    ).all()
    live = {s.id for s in subjects if s.archived_at is None}

    # Topics: completions over time, and confidence across active subjects.
    topics = (
        await db.execute(
            sa.select(Topic.subject_id, Topic.status, Topic.confidence, Topic.completed_at).where(
                Topic.user_id == user.id
            )
        )
    ).all()
    completed: dict[date, int] = defaultdict(int)
    before = 0
    confidence: dict[int | None, int] = defaultdict(int)
    topics_total = 0
    for subject_id, status, conf, completed_at in topics:
        if subject_id in live:
            topics_total += 1
            confidence[conf] += 1
        if status == TopicStatus.completed and completed_at is not None:
            if completed_at < start:
                before += 1
            elif completed_at < end:
                completed[week_of(completed_at)] += 1

    # Card reviews: retention per week, and adherence against the previous due date.
    prev_due = (
        sa.func.lag(CardReview.next_due)
        .over(partition_by=CardReview.card_id, order_by=CardReview.reviewed_at)
        .label("prev_due")
    )
    history = (
        sa.select(CardReview.reviewed_at, CardReview.rating, CardReview.state_before, prev_due)
        .where(CardReview.user_id == user.id)
        .subquery()
    )
    reviews = (
        await db.execute(
            sa.select(history).where(history.c.reviewed_at >= start, history.c.reviewed_at < end)
        )
    ).all()
    reviewed: dict[date, int] = defaultdict(int)
    recalls: dict[date, int] = defaultdict(int)
    recalled: dict[date, int] = defaultdict(int)
    card_on_time = card_scored = 0
    for at, rating, state_before, due_before in reviews:
        wk = week_of(at)
        reviewed[wk] += 1
        if state_before == CardState.review:
            recalls[wk] += 1
            recalled[wk] += rating >= 2
        if due_before is not None:
            card_scored += 1
            card_on_time += local(at) <= local(due_before)

    revisions = (
        await db.execute(
            sa.select(TopicRevision.done_at, TopicRevision.due_on).where(
                TopicRevision.user_id == user.id,
                TopicRevision.done_at >= start,
                TopicRevision.done_at < end,
            )
        )
    ).all()
    overdue_cards = await db.scalar(
        sa.select(sa.func.count())
        .select_from(ReviewCard)
        .join(Topic, Topic.id == ReviewCard.topic_id)
        .where(
            ReviewCard.user_id == user.id,
            ReviewCard.due < today_start,
            Topic.subject_id.in_(live),
        )
    )
    overdue_revisions = await db.scalar(
        sa.select(sa.func.count()).where(
            TopicRevision.user_id == user.id,
            TopicRevision.done_at.is_(None),
            TopicRevision.due_on < today,
        )
    )

    days = [
        StudyDay(day=d, minutes=by_day[d])
        for d in (first_day + timedelta(days=i) for i in range((today - first_day).days + 1))
    ]
    current, longest = streaks(days, today)
    weekly = [
        LearningWeek(
            week_start=wk,
            minutes=sum(by_week[wk].values()),
            by_subject=[
                SubjectMinutes(subject_id=s.id, minutes=by_week[wk][s.id])
                for s in subjects
                if by_week[wk].get(s.id)
            ],
            topics_completed=completed[wk],
            card_reviews=reviewed[wk],
            retention=_ratio(recalled[wk], recalls[wk]),
        )
        for wk in firsts
    ]
    return LearningAnalytics(
        start=first_day,
        end=today,
        weeks=weeks,
        subjects=[SubjectRef.model_validate(s) for s in subjects],
        weekly=weekly,
        total_minutes=sum(w.minutes for w in weekly),
        week_minutes=weekly[-1].minutes,
        topics_total=topics_total,
        topics_completed=sum(completed.values()),
        topics_completed_before=before,
        confidence=[
            ConfidenceBucket(confidence=c, topics=confidence[c]) for c in [None, 1, 2, 3, 4, 5]
        ],
        card_reviews=len(reviews),
        retention=_ratio(sum(recalled.values()), sum(recalls.values())),
        card_adherence=Adherence(on_time=card_on_time, total=card_scored),
        revision_adherence=Adherence(
            on_time=sum(1 for done_at, due_on in revisions if done_at and local(done_at) <= due_on),
            total=len(revisions),
        ),
        overdue_cards=int(overdue_cards or 0),
        overdue_revisions=int(overdue_revisions or 0),
        days=days,
        study_days=sum(1 for d in days if d.minutes > 0),
        current_streak=current,
        longest_streak=longest,
    )
