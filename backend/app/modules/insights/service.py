"""Daily briefing and weekly/monthly reviews (P5.1, SPEC §3 and §16).

The facts are recomputed from each module's own tables on every read, so they are never
stale and never stored twice. The narrative is the only AI part: written on request (or by
the morning job), audited in `ai_runs`, and kept per period in `briefings` so reopening a
review costs nothing. Without an API key everything but the narrative works."""

import uuid
from datetime import date, datetime, timedelta

import sqlalchemy as sa
import structlog
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import Unprocessable
from app.core.time import day_bounds, local_today, to_local_naive, utcnow
from app.modules.activity import service as activity
from app.modules.dashboard import service as dashboard
from app.modules.finance import service as finance
from app.modules.fitness import service as fitness
from app.modules.goalpilot import provider
from app.modules.goalpilot.models import AiRun
from app.modules.goals import service as goals
from app.modules.habits import service as habits
from app.modules.insights import facts as F
from app.modules.insights import narrative
from app.modules.insights.models import Briefing, BriefingKind
from app.modules.insights.schemas import (
    DailyBriefing,
    DailyFacts,
    HabitFact,
    NameAmount,
    NameMinutes,
    Narrative,
    PeriodFacts,
    Review,
    ReviewListItem,
)
from app.modules.journal import service as journal
from app.modules.learning import analytics as learning
from app.modules.sessions import service as sessions
from app.modules.tasks import service as tasks
from app.modules.users import service as users
from app.shared.enums import ActivityAction, Actor, GoalStatus, Priority

log = structlog.get_logger()

_PRIORITY_RANK = {p: i for i, p in enumerate(Priority)}
MAX_HIGHLIGHTS = 12
MAX_CHALLENGES = 7
# The morning briefing is prepared from this local hour, the weekly review from this hour
# on the last day of the week.
MORNING_HOUR = 6
REVIEW_HOUR = 18


# --- stored narratives -------------------------------------------------------------------


async def _row(
    db: AsyncSession, user_id: uuid.UUID, kind: BriefingKind, start: date
) -> Briefing | None:
    return await db.scalar(
        sa.select(Briefing).where(
            Briefing.user_id == user_id, Briefing.kind == kind, Briefing.period_start == start
        )
    )


def _narrative(row: Briefing | None) -> Narrative | None:
    return Narrative.model_validate(row.narrative) if row else None


async def _write(
    db: AsyncSession,
    user: users.User,
    kind: BriefingKind,
    first: date,
    last: date,
    system: str,
    context: dict[str, object],
    goal_ids: dict[str, uuid.UUID],
) -> Narrative:
    writer = provider.get_brief_writer()
    result = await writer.write_brief(system, narrative.user_message(context))
    run = AiRun(
        user_id=user.id,
        kind=f"{kind.value}_briefing",
        provider=result.provider,
        model=result.model,
        input={"context": context},
        output=result.brief.model_dump(mode="json"),
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        duration_ms=result.duration_ms,
        request_id=result.request_id,
    )
    db.add(run)
    await db.flush()
    text = narrative.normalize(result.brief, goal_ids, generated_at=utcnow(), ai_run_id=run.id)
    existed = await _row(db, user.id, kind, first) is not None
    # An upsert: two tabs opening the same review at once must not both insert.
    stmt = insert(Briefing).values(
        user_id=user.id,
        kind=kind,
        period_start=first,
        period_end=last,
        facts=context,
        narrative=text.model_dump(mode="json"),
        ai_run_id=run.id,
    )
    briefing_id = await db.scalar(
        stmt.on_conflict_do_update(
            constraint="uq_briefings_period",
            set_={
                "period_end": stmt.excluded.period_end,
                "facts": stmt.excluded.facts,
                "narrative": stmt.excluded.narrative,
                "ai_run_id": stmt.excluded.ai_run_id,
                "updated_at": sa.func.now(),
            },
        ).returning(Briefing.id)
    )
    assert briefing_id is not None
    await activity.record(
        db,
        user_id=user.id,
        entity_type="briefing",
        entity_id=briefing_id,
        action=ActivityAction.updated if existed else ActivityAction.created,
        actor=Actor.ai,
        changes={"kind": [None, kind.value], "period_start": [None, first.isoformat()]},
    )
    return text


# --- daily briefing ----------------------------------------------------------------------


async def daily_facts(db: AsyncSession, user: users.User) -> DailyFacts:
    return F.daily_facts(await dashboard.today(db, user))


async def daily(db: AsyncSession, user: users.User) -> DailyBriefing:
    facts = await daily_facts(db, user)
    row = await _row(db, user.id, BriefingKind.daily, facts.date)
    return DailyBriefing(facts=facts, narrative=_narrative(row), ai_available=provider.configured())


async def write_daily(db: AsyncSession, user: users.User) -> DailyBriefing:
    facts = await daily_facts(db, user)
    context, goal_ids = narrative.daily_context(facts, user.timezone)
    text = await _write(
        db,
        user,
        BriefingKind.daily,
        facts.date,
        facts.date,
        narrative.DAILY_PROMPT,
        context,
        goal_ids,
    )
    return DailyBriefing(facts=facts, narrative=text, ai_available=True)


# --- weekly and monthly reviews ----------------------------------------------------------


async def _period(
    db: AsyncSession, user: users.User, kind: BriefingKind, day: date | None
) -> tuple[date, date, date]:
    """(first, last, today) of the requested period, refusing one that hasn't started."""
    week_starts_on = (await users.get_settings(db, user.id)).week_starts_on
    today = local_today(user.timezone)
    if day is None:
        first, last = F.default_period(kind, today, week_starts_on)
    else:
        first, last = F.period_bounds(kind, day, week_starts_on)
    if first > today:
        raise Unprocessable("That period hasn't started yet.", code="period_in_future")
    return first, last, today


async def period_facts(
    db: AsyncSession, user: users.User, kind: BriefingKind, first: date, last: date
) -> PeriodFacts:
    tz_name = user.timezone
    now = utcnow()
    today = local_today(tz_name, now)
    start, _ = day_bounds(first, tz_name)
    _, end = day_bounds(last, tz_name)
    upto = min(end, now)
    week_starts_on = (await users.get_settings(db, user.id)).week_starts_on

    done = await tasks.completed_between(db, user.id, start, upto)
    done.sort(key=lambda t: (_PRIORITY_RANK[t.priority], t.completed_at or start))
    goals_done, milestones_done = await goals.completed_between(db, user.id, start, upto)

    period_sessions = await sessions.list_sessions(db, user, start=start, end=upto, limit=2000)
    planned, kept, missed, missed_titles = F.block_stats(period_sessions)
    # The previous period, over the same elapsed span so "so far" compares fairly.
    prev_first = F.previous_start(kind, first, week_starts_on)
    prev_start, _ = day_bounds(prev_first, tz_name)
    prev_end = min(prev_start + (upto - start), start)

    studied = await learning.period(db, user.id, start, upto)
    targets = await fitness.get_targets(db, user)
    weeks = ((last - first).days + 1) / 7
    runs = await fitness.list_runs(db, user, date_from=first, date_to=last)
    income, expense, by_category = await finance.period_totals(db, user, first, last)
    mood = await journal.period(db, user.id, first, last)

    overdue = await tasks.decorate(db, user, await tasks.overdue_tasks(db, user, limit=50))
    active = await goals.list_goals(db, user, status=[GoalStatus.active])
    active.sort(key=lambda g: (F.HEALTH_RANK.get(g.health or "", 2), g.target_date or date.max))

    return PeriodFacts(
        kind=kind,
        start=first,
        end=last,
        in_progress=last >= today,
        tasks_completed=len(done),
        completed_highlights=[t.title for t in done[:MAX_HIGHLIGHTS]],
        goals_completed=goals_done,
        milestones_completed=milestones_done,
        focus_minutes=await sessions.focused_minutes(db, user.id, start, upto),
        focus_minutes_previous=await sessions.focused_minutes(db, user.id, prev_start, prev_end),
        focus_sessions=sum(
            1 for s in period_sessions if s.status in F.KEPT and (s.actual_minutes or 0) > 0
        ),
        avg_focus_rating=F.avg_rating(period_sessions),
        planned_minutes=planned,
        blocks_kept=kept,
        blocks_missed=missed,
        missed=missed_titles,
        learning_minutes=studied.minutes,
        learning_by_subject=[NameMinutes(name=n, minutes=m) for n, m in studied.by_subject],
        topics_completed=studied.topics_completed,
        card_reviews=studied.card_reviews,
        habits=[
            HabitFact(name=n, adherence=a)
            for n, a in await habits.period_adherence(db, user, first, last)
        ],
        workouts=len(
            await fitness.list_workouts(db, user, date_from=first, date_to=last, limit=500)
        ),
        workout_target=(
            round(targets.weekly_workout_target * weeks) if targets.weekly_workout_target else None
        ),
        run_km=round(sum(r.distance_m for r in runs) / 1000, 1),
        run_km_target=(
            round(targets.weekly_run_km_target * weeks, 1) if targets.weekly_run_km_target else None
        ),
        income_paise=income,
        expense_paise=expense,
        top_spending=[NameAmount(name=c.name, paise=c.spent_paise) for c in by_category[:5]],
        journal_entries=mood.entries,
        avg_mood=mood.avg_mood,
        avg_energy=mood.avg_energy,
        challenges=mood.challenges[-MAX_CHALLENGES:],
        overdue=[F.fact_task(t, "overdue", tz_name) for t in overdue[: F.MAX_LIST]],
        overdue_count=len(overdue),
        goals=[F.fact_goal(g) for g in active],
    )


async def review(
    db: AsyncSession, user: users.User, kind: BriefingKind, day: date | None = None
) -> Review:
    first, last, today = await _period(db, user, kind, day)
    facts = await period_facts(db, user, kind, first, last)
    week_starts_on = (await users.get_settings(db, user.id)).week_starts_on
    return Review(
        facts=facts,
        narrative=_narrative(await _row(db, user.id, kind, first)),
        ai_available=provider.configured(),
        previous_start=F.previous_start(kind, first, week_starts_on),
        next_start=None if last >= today else last + timedelta(days=1),
    )


async def write_review(
    db: AsyncSession, user: users.User, kind: BriefingKind, day: date | None = None
) -> Review:
    out = await review(db, user, kind, day)
    context, goal_ids = narrative.period_context(out.facts, user.timezone)
    out.narrative = await _write(
        db,
        user,
        kind,
        out.facts.start,
        out.facts.end,
        narrative.review_prompt(kind.value),
        context,
        goal_ids,
    )
    out.ai_available = True
    return out


async def list_reviews(
    db: AsyncSession, user_id: uuid.UUID, kind: BriefingKind | None, limit: int = 52
) -> list[ReviewListItem]:
    stmt = sa.select(Briefing).where(
        Briefing.user_id == user_id, Briefing.kind != BriefingKind.daily
    )
    if kind is not None:
        stmt = stmt.where(Briefing.kind == kind)
    rows = await db.scalars(stmt.order_by(Briefing.period_start.desc()).limit(limit))
    out = []
    for r in rows.all():
        text = Narrative.model_validate(r.narrative)
        out.append(
            ReviewListItem(
                kind=r.kind,
                start=r.period_start,
                end=r.period_end,
                headline=text.headline,
                generated_at=text.generated_at,
            )
        )
    return out


# --- background job ----------------------------------------------------------------------


async def prepare_user(db: AsyncSession, user: users.User, now: datetime) -> list[str]:
    """Write today's briefing from the morning on, and the weekly review on the evening of
    the week's last day, unless they already exist. Idempotent: safe to run every hour."""
    local = to_local_naive(now, user.timezone)
    today = local.date()
    written: list[str] = []
    if local.hour >= MORNING_HOUR and await _row(db, user.id, BriefingKind.daily, today) is None:
        await write_daily(db, user)
        written.append("daily")
    week_starts_on = (await users.get_settings(db, user.id)).week_starts_on
    first, last = F.period_bounds(BriefingKind.weekly, today, week_starts_on)
    if (
        today == last
        and local.hour >= REVIEW_HOUR
        and await _row(db, user.id, BriefingKind.weekly, first) is None
    ):
        await write_review(db, user, BriefingKind.weekly, today)
        written.append("weekly")
    return written


async def prepare_all(sessionmaker: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    """The hourly job. Does nothing without an API key; each user in its own transaction."""
    stats = {"users": 0, "written": 0, "errors": 0}
    if not provider.configured():
        return stats
    async with sessionmaker() as db:
        user_ids = await users.list_user_ids(db)
    stats["users"] = len(user_ids)
    for user_id in user_ids:
        try:
            async with sessionmaker() as db, db.begin():
                user = await users.get_user(db, user_id)
                if user is None:
                    continue
                stats["written"] += len(await prepare_user(db, user, utcnow()))
        except Exception:
            stats["errors"] += 1
            log.exception("insights.prepare_failed", user_id=str(user_id))
    return stats
