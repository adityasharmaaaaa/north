"""Spaced repetition and active recall (P3.3): review cards scheduled by FSRS, and the topic
revision ladder.

- Completing a topic opens revision 1 (`revision_intervals[0]` days later). Rating a revision's
  recall closes it and opens the next one from the ladder (`srs.next_step`). Reopening a topic
  drops its open revision; at most one is open per topic (DB-enforced).
- Revisions due within `LOOKAHEAD_DAYS` become "Revise: <topic>" tasks (actor `system`), so
  the planner schedules them like any task. `ensure_revision_tasks` is idempotent; it runs
  when a revision opens, when the review summary is read and from the Celery beat.
- Completing a Revise task without a rating (kanban, task list) counts as recall 3, which
  keeps the topic on the same rung (`tasks.completed_listeners`)."""

import uuid
from collections.abc import Sequence
from datetime import date, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import NotFound, Unprocessable
from app.core.time import day_bounds, local_midnight, local_today, utcnow
from app.modules.activity import service as activity
from app.modules.learning import srs
from app.modules.learning.lookups import get_topic, topic_refs
from app.modules.learning.models import (
    CardReview,
    CardSource,
    ReviewCard,
    Topic,
    TopicRevision,
    TopicStatus,
)
from app.modules.learning.schemas import (
    CardCreate,
    CardOut,
    CardPatch,
    NextDue,
    QueueCard,
    ReviewQueue,
    ReviewSummary,
    RevisionOut,
    TopicRef,
    WeakTopic,
)
from app.modules.tasks import service as tasks
from app.modules.tasks.schemas import TaskCreate, TaskPatch
from app.modules.users import service as users
from app.shared.enums import ActivityAction, Actor, TaskStatus

LOOKAHEAD_DAYS = 3
REVISE_PREFIX = "Revise: "
REVISE_MINUTES = 30
DEFAULT_RECALL = 3  # completing a Revise task without rating it: stay on the same rung
QUEUE_LIMIT = 200
WEAK_MIN_REVIEWS = 4
WEAK_FORGOT_SHARE = 0.3
WEAK_WINDOW_DAYS = 60
WEAK_MAX_RECALL = 2

CARD_FIELDS = ["topic_id", "prompt", "source"]

# --- cards -----------------------------------------------------------------------------


async def get_card(db: AsyncSession, user_id: uuid.UUID, card_id: uuid.UUID) -> ReviewCard:
    c = await db.get(ReviewCard, card_id)
    if c is None or c.user_id != user_id:
        raise NotFound("Card not found.", code="card_not_found")
    return c


def _memory(c: ReviewCard) -> srs.CardMemory:
    return srs.CardMemory(
        state=c.state,
        step=c.step,
        stability=c.stability,
        difficulty=c.difficulty,
        due=c.due,
        last_review_at=c.last_review_at,
        reps=c.reps,
        lapses=c.lapses,
    )


def _apply(c: ReviewCard, m: srs.CardMemory) -> None:
    c.state, c.step, c.stability, c.difficulty = m.state, m.step, m.stability, m.difficulty
    c.due, c.last_review_at, c.reps, c.lapses = m.due, m.last_review_at, m.reps, m.lapses


async def _retention(db: AsyncSession, user_id: uuid.UUID) -> float:
    return (await users.get_settings(db, user_id)).desired_retention


async def create_cards(
    db: AsyncSession,
    user: users.User,
    topic_id: uuid.UUID,
    items: Sequence[CardCreate],
    source: CardSource = CardSource.user,
    ai_run_id: uuid.UUID | None = None,
    actor: Actor = Actor.user,
) -> list[ReviewCard]:
    topic = await get_topic(db, user.id, topic_id)
    now = utcnow()
    cards = []
    for item in items:
        c = ReviewCard(
            user_id=user.id,
            topic_id=topic.id,
            prompt=item.prompt.strip(),
            answer=item.answer.strip(),
            source=source,
        )
        _apply(c, srs.new_card(now))
        db.add(c)
        cards.append(c)
    await db.flush()
    for c in cards:
        changes = activity.snapshot(c, CARD_FIELDS)
        if ai_run_id:
            changes["ai_run_id"] = [None, str(ai_run_id)]
        await activity.record(
            db,
            user_id=user.id,
            entity_type="review_card",
            entity_id=c.id,
            action=ActivityAction.created,
            actor=actor,
            changes=changes,
        )
    return cards


async def update_card(
    db: AsyncSession, user: users.User, card_id: uuid.UUID, patch: CardPatch
) -> ReviewCard:
    c = await get_card(db, user.id, card_id)
    data = {k: v.strip() for k, v in patch.model_dump(exclude_unset=True).items() if v is not None}
    changes = activity.diff(c, data)
    for key, value in data.items():
        setattr(c, key, value)
    await db.flush()
    if changes:
        await activity.record(
            db,
            user_id=user.id,
            entity_type="review_card",
            entity_id=c.id,
            action=ActivityAction.updated,
            actor=Actor.user,
            changes=changes,
        )
    return c


async def delete_card(db: AsyncSession, user: users.User, card_id: uuid.UUID) -> None:
    c = await get_card(db, user.id, card_id)
    await activity.record(
        db,
        user_id=user.id,
        entity_type="review_card",
        entity_id=c.id,
        action=ActivityAction.deleted,
        actor=Actor.user,
        changes={"prompt": [c.prompt, None]},
    )
    await db.delete(c)
    await db.flush()


def _next_due(m: srs.CardMemory, now: datetime, retention: float) -> NextDue:
    p = srs.preview(m, now, retention)
    return NextDue(again=p[1], hard=p[2], good=p[3], easy=p[4])


async def _queue_cards(
    db: AsyncSession, user_id: uuid.UUID, cards: Sequence[ReviewCard], now: datetime
) -> list[QueueCard]:
    retention = await _retention(db, user_id)
    refs = {r.id: r for r in await topic_refs(db, user_id, {c.topic_id for c in cards})}
    return [
        QueueCard.model_validate(
            {
                **CardOut.model_validate(c).model_dump(),
                "topic": refs[c.topic_id],
                "next_due": _next_due(_memory(c), now, retention),
            }
        )
        for c in cards
    ]


async def queue(
    db: AsyncSession, user: users.User, topic_id: uuid.UUID | None = None
) -> ReviewQueue:
    """Cards due by the end of today (user's timezone), most overdue first."""
    now = utcnow()
    _, until = day_bounds(local_today(user.timezone, now), user.timezone)
    stmt = sa.select(ReviewCard).where(ReviewCard.user_id == user.id, ReviewCard.due < until)
    if topic_id is not None:
        await get_topic(db, user.id, topic_id)
        stmt = stmt.where(ReviewCard.topic_id == topic_id)
    rows = await db.scalars(stmt.order_by(ReviewCard.due, ReviewCard.id).limit(QUEUE_LIMIT))
    return ReviewQueue(cards=await _queue_cards(db, user.id, list(rows.all()), now), until=until)


async def review_card(
    db: AsyncSession, user: users.User, card_id: uuid.UUID, rating: int
) -> QueueCard:
    """Rate a card (1 Again … 4 Easy); returns it with its new due date and the next
    preview, so the client can put it back in today's queue if it is due again today."""
    c = await get_card(db, user.id, card_id)
    now = utcnow()
    before = _memory(c)
    after = srs.review(before, rating, now, await _retention(db, user.id))
    _apply(c, after)
    db.add(
        CardReview(
            user_id=user.id,
            card_id=c.id,
            rating=rating,
            reviewed_at=now,
            elapsed_days=(now - before.last_review_at).total_seconds() / 86400
            if before.last_review_at
            else None,
            state_before=before.state,
            next_due=after.due,
        )
    )
    await db.flush()
    await activity.record(
        db,
        user_id=user.id,
        entity_type="review_card",
        entity_id=c.id,
        action=ActivityAction.updated,
        actor=Actor.user,
        changes={"rating": [None, rating], "due": [before.due.isoformat(), after.due.isoformat()]},
    )
    return (await _queue_cards(db, user.id, [c], now))[0]


async def topic_cards(db: AsyncSession, user_id: uuid.UUID, topic_id: uuid.UUID) -> list[CardOut]:
    rows = await db.scalars(
        sa.select(ReviewCard)
        .where(ReviewCard.user_id == user_id, ReviewCard.topic_id == topic_id)
        .order_by(ReviewCard.created_at, ReviewCard.id)
    )
    return [CardOut.model_validate(c) for c in rows]


# --- topic revisions -------------------------------------------------------------------


async def _revisions_out(
    db: AsyncSession, user_id: uuid.UUID, revs: Sequence[TopicRevision]
) -> list[RevisionOut]:
    refs = {r.id: r for r in await topic_refs(db, user_id, {r.topic_id for r in revs})}
    return [
        RevisionOut(
            id=r.id,
            topic=refs[r.topic_id],
            step=r.step,
            interval_days=r.interval_days,
            due_on=r.due_on,
            done_at=r.done_at,
            recall=r.recall,
            task_id=r.task_id,
        )
        for r in revs
        if r.topic_id in refs
    ]


async def topic_revisions(
    db: AsyncSession, user_id: uuid.UUID, topic_id: uuid.UUID
) -> list[RevisionOut]:
    rows = await db.scalars(
        sa.select(TopicRevision)
        .where(TopicRevision.user_id == user_id, TopicRevision.topic_id == topic_id)
        .order_by(TopicRevision.done_at.desc().nulls_first(), TopicRevision.created_at.desc())
    )
    return await _revisions_out(db, user_id, list(rows.all()))


async def get_revision(
    db: AsyncSession, user_id: uuid.UUID, revision_id: uuid.UUID
) -> TopicRevision:
    r = await db.get(TopicRevision, revision_id)
    if r is None or r.user_id != user_id:
        raise NotFound("Revision not found.", code="revision_not_found")
    return r


async def _open_revision(db: AsyncSession, topic_id: uuid.UUID) -> TopicRevision | None:
    return await db.scalar(
        sa.select(TopicRevision).where(
            TopicRevision.topic_id == topic_id, TopicRevision.done_at.is_(None)
        )
    )


async def _record_revision(
    db: AsyncSession,
    user_id: uuid.UUID,
    rev: TopicRevision,
    action: ActivityAction,
    changes: dict[str, list[object]],
    actor: Actor,
) -> None:
    await activity.record(
        db,
        user_id=user_id,
        entity_type="topic_revision",
        entity_id=rev.id,
        action=action,
        actor=actor,
        changes=changes,
    )


async def _open(
    db: AsyncSession,
    user: users.User,
    topic_id: uuid.UUID,
    step: int,
    base: date,
    actor: Actor,
) -> TopicRevision:
    intervals = (await users.get_settings(db, user.id)).revision_intervals
    step, interval = srs.rung(intervals, step)
    rev = TopicRevision(
        user_id=user.id,
        topic_id=topic_id,
        step=step,
        interval_days=interval,
        due_on=srs.due_on(base, interval),
    )
    db.add(rev)
    await db.flush()
    await _record_revision(
        db,
        user.id,
        rev,
        ActivityAction.created,
        {"topic_id": [None, str(topic_id)], "due_on": [None, rev.due_on.isoformat()]},
        actor,
    )
    return rev


async def _drop_open(db: AsyncSession, user: users.User, topic_id: uuid.UUID, actor: Actor) -> None:
    """Remove the topic's open revision and its Revise task, if still open."""
    rev = await _open_revision(db, topic_id)
    if rev is None:
        return
    task = await db.get(tasks.Task, rev.task_id) if rev.task_id else None
    await _record_revision(
        db, user.id, rev, ActivityAction.deleted, {"due_on": [rev.due_on.isoformat(), None]}, actor
    )
    await db.delete(rev)
    await db.flush()
    if task is not None and task.deleted_at is None and task.status != TaskStatus.completed:
        await tasks.delete_task(db, user, task.id, actor)


async def on_topic_status(
    db: AsyncSession,
    user: users.User,
    topic: Topic,
    old_status: TopicStatus | None,
    actor: Actor,
) -> None:
    """Completing a topic opens revision 1; reopening it drops the open revision."""
    if topic.status == old_status:
        return
    if topic.status == TopicStatus.completed:
        if await _open_revision(db, topic.id) is None:
            done_day = local_today(user.timezone, topic.completed_at or utcnow())
            await _open(db, user, topic.id, 0, done_day, actor)
            await ensure_revision_tasks(db, user)
    elif old_status == TopicStatus.completed:
        await _drop_open(db, user, topic.id, actor)


async def on_topic_deleted(db: AsyncSession, user: users.User, topic_id: uuid.UUID) -> None:
    await _drop_open(db, user, topic_id, Actor.user)


async def _finish(
    db: AsyncSession, user: users.User, rev: TopicRevision, recall: int, actor: Actor
) -> TopicRevision:
    """Close `rev` with `recall` and open the next rung, counted from today."""
    now = utcnow()
    rev.done_at, rev.recall = now, recall
    await db.flush()
    await _record_revision(
        db,
        user.id,
        rev,
        ActivityAction.status_changed,
        {"recall": [None, recall], "step": [rev.step, rev.step]},
        actor,
    )
    intervals = (await users.get_settings(db, user.id)).revision_intervals
    step = srs.next_step(min(rev.step, len(intervals) - 1), recall, len(intervals))
    return await _open(db, user, rev.topic_id, step, local_today(user.timezone, now), actor)


async def complete_revision(
    db: AsyncSession, user: users.User, revision_id: uuid.UUID, recall: int
) -> RevisionOut:
    """Rate an open revision's recall; completes its Revise task and returns the next
    revision."""
    rev = await get_revision(db, user.id, revision_id)
    if rev.done_at is not None:
        raise Unprocessable("This revision is already done.", code="revision_done")
    nxt = await _finish(db, user, rev, recall, Actor.user)
    task = await db.get(tasks.Task, rev.task_id) if rev.task_id else None
    if task is not None and task.deleted_at is None and task.status != TaskStatus.completed:
        # The revision is closed first, so the completion listener finds nothing to do.
        await tasks.update_task(db, user, task.id, TaskPatch(status=TaskStatus.completed))
    await ensure_revision_tasks(db, user)
    return (await _revisions_out(db, user.id, [nxt]))[0]


async def _on_task_completed(
    db: AsyncSession, user: users.User, task: tasks.Task, actor: Actor
) -> None:
    if task.topic_id is None:
        return
    rev = await db.scalar(
        sa.select(TopicRevision).where(
            TopicRevision.task_id == task.id, TopicRevision.done_at.is_(None)
        )
    )
    if rev is not None:
        await _finish(db, user, rev, DEFAULT_RECALL, actor)
        await ensure_revision_tasks(db, user)


async def _open_revisions_for_tasks(
    db: AsyncSession, user_id: uuid.UUID, task_ids: list[uuid.UUID]
) -> dict[uuid.UUID, uuid.UUID]:
    rows = await db.execute(
        sa.select(TopicRevision.task_id, TopicRevision.id).where(
            TopicRevision.user_id == user_id,
            TopicRevision.task_id.in_(task_ids),
            TopicRevision.done_at.is_(None),
        )
    )
    return {r[0]: r[1] for r in rows if r[0] is not None}


async def ensure_revision_tasks(
    db: AsyncSession, user: users.User, today: date | None = None
) -> int:
    """Create a Revise task for each open revision due within the lookahead that has none
    (or whose task was deleted). Idempotent. Returns how many tasks were created."""
    today = today or local_today(user.timezone)
    horizon = today + timedelta(days=LOOKAHEAD_DAYS)
    rows = await db.execute(
        sa.select(TopicRevision, Topic.title)
        .join(Topic, Topic.id == TopicRevision.topic_id)
        .outerjoin(tasks.Task, tasks.Task.id == TopicRevision.task_id)
        .where(
            TopicRevision.user_id == user.id,
            TopicRevision.done_at.is_(None),
            TopicRevision.due_on <= horizon,
            sa.or_(TopicRevision.task_id.is_(None), tasks.Task.deleted_at.is_not(None)),
        )
        .order_by(TopicRevision.due_on, TopicRevision.id)
    )
    created = 0
    for rev, title in rows:
        task = await tasks.create_task(
            db,
            user,
            TaskCreate(
                title=f"{REVISE_PREFIX}{title}"[:500],
                topic_id=rev.topic_id,
                due_at=local_midnight(rev.due_on, user.timezone),
                due_all_day=True,
                estimated_minutes=REVISE_MINUTES,
            ),
            actor=Actor.system,
        )
        rev.task_id = task.id
        created += 1
    await db.flush()
    return created


async def ensure_all(sessionmaker: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    """Beat job: Revise tasks for every user with a revision coming due."""
    async with sessionmaker() as db:
        user_ids = list(
            (
                await db.scalars(
                    sa.select(TopicRevision.user_id)
                    .where(TopicRevision.done_at.is_(None))
                    .distinct()
                )
            ).all()
        )
    created = 0
    for uid in user_ids:
        async with sessionmaker() as db, db.begin():
            user = await db.get(users.User, uid)
            if user is not None:
                created += await ensure_revision_tasks(db, user)
    return {"users": len(user_ids), "tasks_created": created}


# --- due today and weak concepts -------------------------------------------------------


async def _weak_topics(db: AsyncSession, user: users.User, now: datetime) -> list[WeakTopic]:
    since = now - timedelta(days=WEAK_WINDOW_DAYS)
    forgot = sa.func.count().filter(CardReview.rating == 1)
    card_rows = await db.execute(
        sa.select(ReviewCard.topic_id, sa.func.count(), forgot)
        .join(CardReview, CardReview.card_id == ReviewCard.id)
        .where(ReviewCard.user_id == user.id, CardReview.reviewed_at >= since)
        .group_by(ReviewCard.topic_id)
        .having(sa.func.count() >= WEAK_MIN_REVIEWS)
    )
    reasons: dict[uuid.UUID, tuple[float, str]] = {}
    for topic_id, total, lost in card_rows:
        if lost / total >= WEAK_FORGOT_SHARE:
            reasons[topic_id] = (lost / total, f"{lost} of {total} recent card reviews forgotten")

    # The latest rated revision per topic, for topics still completed.
    latest = (
        sa.select(TopicRevision.topic_id, TopicRevision.recall)
        .where(TopicRevision.user_id == user.id, TopicRevision.done_at.is_not(None))
        .order_by(TopicRevision.topic_id, TopicRevision.done_at.desc())
        .ext(distinct_on(TopicRevision.topic_id))
        .subquery()
    )
    recall_rows = await db.execute(
        sa.select(latest.c.topic_id, latest.c.recall)
        .join(Topic, Topic.id == latest.c.topic_id)
        .where(Topic.status == TopicStatus.completed, latest.c.recall <= WEAK_MAX_RECALL)
    )
    for topic_id, recall in recall_rows:
        score = 1.0 + (WEAK_MAX_RECALL - recall)  # outranks any card share
        text = f"last revision recall {recall}/5"
        if topic_id in reasons:
            text = f"{text} · {reasons[topic_id][1]}"
        reasons[topic_id] = (score, text)

    refs: dict[uuid.UUID, TopicRef] = {r.id: r for r in await topic_refs(db, user.id, set(reasons))}
    ranked = sorted(reasons.items(), key=lambda kv: (-kv[1][0], refs[kv[0]].title))
    return [WeakTopic(topic=refs[tid], reason=why) for tid, (_, why) in ranked[:8]]


async def summary(db: AsyncSession, user: users.User) -> ReviewSummary:
    now = utcnow()
    today = local_today(user.timezone, now)
    await ensure_revision_tasks(db, user, today)
    _, until = day_bounds(today, user.timezone)
    cards_due = await db.scalar(
        sa.select(sa.func.count())
        .select_from(ReviewCard)
        .where(ReviewCard.user_id == user.id, ReviewCard.due < until)
    )
    rows = await db.scalars(
        sa.select(TopicRevision)
        .where(
            TopicRevision.user_id == user.id,
            TopicRevision.done_at.is_(None),
            TopicRevision.due_on <= today + timedelta(days=7),
        )
        .order_by(TopicRevision.due_on, TopicRevision.id)
    )
    revs = await _revisions_out(db, user.id, list(rows.all()))
    return ReviewSummary(
        today=today,
        cards_due=cards_due or 0,
        revisions_due=[r for r in revs if r.due_on <= today],
        revisions_upcoming=[r for r in revs if r.due_on > today],
        weak_topics=await _weak_topics(db, user, now),
    )


def register_hooks() -> None:
    tasks.ref_hooks.open_revisions = _open_revisions_for_tasks
    tasks.add_completed_listener(_on_task_completed)


__all__ = [
    "complete_revision",
    "create_cards",
    "ensure_all",
    "ensure_revision_tasks",
    "on_topic_deleted",
    "on_topic_status",
    "queue",
    "register_hooks",
    "review_card",
    "summary",
]
