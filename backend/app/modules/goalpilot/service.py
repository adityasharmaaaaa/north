"""GoalPilot decomposition: natural-language goal → editable draft → (on approval) real goal,
milestones and tasks, optionally followed by a schedule proposal from the planner.

The AI only ever writes a *draft*. Goals and tasks are created by the normal goals/tasks
services, in one transaction, when the user approves; the planner's proposal still needs its
own approval before anything reaches the calendar."""

import json
import uuid
from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.core.time import local_midnight, local_today, utcnow
from app.modules.activity import service as activity
from app.modules.goalpilot import provider
from app.modules.goalpilot.draft import EmptyPlan, normalize
from app.modules.goalpilot.models import AiRun, DraftStatus, GoalDraft
from app.modules.goalpilot.schemas import (
    AiStatus,
    ApproveDraft,
    DecomposeRequest,
    DraftOut,
    DraftPlan,
    DraftSummary,
)
from app.modules.goals import service as goals
from app.modules.goals.schemas import GoalCreate, MilestoneCreate
from app.modules.learning import service as learning
from app.modules.learning.schemas import SubjectPatch
from app.modules.planner import service as planner
from app.modules.planner.schemas import PlanRequest
from app.modules.tasks import service as tasks
from app.modules.tasks.schemas import TaskCreate
from app.modules.users import service as users
from app.shared.enums import ActivityAction, Actor, GoalStatus, Source

KIND = "goal_decomposition"


def status() -> AiStatus:
    return AiStatus(configured=provider.configured(), model=get_settings().goalpilot_model)


# --- context for the model ---------------------------------------------------------------


async def _context(db: AsyncSession, user: users.User) -> dict[str, object]:
    """What the model needs to size the plan realistically. No ids, no personal details."""
    today = local_today(user.timezone)
    settings = await users.get_settings(db, user.id)
    windows = await users.get_availability(db, user.id)
    weekly = sum(
        (datetime.combine(today, w.end_time) - datetime.combine(today, w.start_time)).seconds // 60
        for w in windows
    )
    open_goals = await goals.list_goals(db, user, status=[GoalStatus.active])
    return {
        "today": today.isoformat(),
        "weekday": today.strftime("%A"),
        "timezone": user.timezone,
        "available_minutes_per_week": weekly or None,
        "daily_work_limit_minutes": settings.daily_work_limit_minutes,
        "weekly_work_limit_minutes": settings.weekly_work_limit_minutes,
        "other_active_goals": [
            {
                "title": g.title,
                "target_date": g.target_date.isoformat() if g.target_date else None,
                "priority": g.priority.value,
                "progress_percent": round(g.progress * 100),
            }
            for g in open_goals[:15]
        ],
    }


MAX_CONTEXT_TOPICS = 150


async def _subject_context(
    db: AsyncSession, user: users.User, subject_id: uuid.UUID
) -> tuple[dict[str, object], dict[str, uuid.UUID]]:
    """The subject's topic tree for the model, keyed p1, p2 … (no ids), and the key → id
    map used to link the drafted tasks back to topics."""
    detail = await learning.subject_detail(db, user, subject_id)
    shown = detail.topic_list[:MAX_CONTEXT_TOPICS]
    keys = {t.id: f"p{i + 1}" for i, t in enumerate(shown)}
    elsewhere = {r.id: f"{r.title} ({r.subject_name})" for r in detail.external_prerequisites}
    topics = [
        {
            "key": keys[t.id],
            "title": t.title,
            "parent": keys.get(t.parent_topic_id) if t.parent_topic_id else None,
            "status": t.status.value,
            "confidence_1_to_5": t.confidence,
            "prerequisites": [keys[p] for p in t.prerequisite_ids if p in keys],
            "prerequisites_in_other_subjects": [
                elsewhere[p] for p in t.prerequisite_ids if p in elsewhere
            ],
            "studied_minutes": t.study_minutes,
        }
        for t in shown
    ]
    context: dict[str, object] = {
        "name": detail.name,
        "description": detail.description,
        "topics": topics,
    }
    return context, {k: tid for tid, k in keys.items()}


def _user_message(req: DecomposeRequest, context: dict[str, object]) -> str:
    parts = [
        "<context>",
        json.dumps(context, indent=2),
        "</context>",
        "",
        "<goal>",
        req.prompt.strip(),
        "</goal>",
    ]
    if req.details and req.details.strip():
        parts += ["", "<details>", req.details.strip(), "</details>"]
    return "\n".join(parts)


# --- decompose ---------------------------------------------------------------------------


async def decompose(db: AsyncSession, user: users.User, req: DecomposeRequest) -> GoalDraft:
    decomposer = provider.get_decomposer()
    context = await _context(db, user)
    topic_keys: dict[str, uuid.UUID] = {}
    if req.subject_id is not None:
        context["subject"], topic_keys = await _subject_context(db, user, req.subject_id)
    message = _user_message(req, context)
    result = await decomposer.decompose(provider.SYSTEM_PROMPT, message)
    run = AiRun(
        user_id=user.id,
        kind=KIND,
        provider=result.provider,
        model=result.model,
        input={"prompt": req.prompt, "details": req.details, "context": context},
        output=result.plan.model_dump(mode="json"),
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        duration_ms=result.duration_ms,
        request_id=result.request_id,
    )
    db.add(run)
    await db.flush()
    try:
        plan = normalize(
            result.plan,
            date.fromisoformat(str(context["today"])),
            topic_keys,
            req.subject_id,
        )
    except EmptyPlan as exc:
        raise provider.AiUnavailable(str(exc), code="ai_invalid_output") from exc
    draft = GoalDraft(
        user_id=user.id,
        prompt=req.prompt.strip(),
        plan=plan.model_dump(mode="json"),
        ai_run_id=run.id,
    )
    db.add(draft)
    await db.flush()
    await _record(
        db, user.id, draft, ActivityAction.created, Actor.ai, {"title": [None, plan.title]}
    )
    return draft


async def _record(
    db: AsyncSession,
    user_id: uuid.UUID,
    draft: GoalDraft,
    action: ActivityAction,
    actor: Actor,
    changes: dict[str, list[object]] | None,
) -> None:
    await activity.record(
        db,
        user_id=user_id,
        entity_type="goal_draft",
        entity_id=draft.id,
        action=action,
        actor=actor,
        changes=changes,
    )


# --- reading ------------------------------------------------------------------------------


async def get_draft(db: AsyncSession, user_id: uuid.UUID, draft_id: uuid.UUID) -> GoalDraft:
    d = await db.get(GoalDraft, draft_id)
    if d is None or d.user_id != user_id:
        raise NotFound("Draft not found.", code="draft_not_found")
    return d


async def draft_out(db: AsyncSession, user: users.User, draft_id: uuid.UUID) -> DraftOut:
    d = await get_draft(db, user.id, draft_id)
    plan = DraftPlan.model_validate(d.plan)
    model = (
        await db.scalar(sa.select(AiRun.model).where(AiRun.id == d.ai_run_id))
        if d.ai_run_id
        else None
    )
    return DraftOut(
        id=d.id,
        status=d.status,
        prompt=d.prompt,
        plan=plan,
        total_minutes=plan.total_minutes(),
        goal_id=d.goal_id,
        proposal_id=d.proposal_id,
        schedule_error=d.schedule_error,
        model=model,
        created_at=d.created_at,
        updated_at=d.updated_at,
        decided_at=d.decided_at,
    )


async def list_drafts(db: AsyncSession, user: users.User, limit: int = 20) -> list[DraftSummary]:
    rows = (
        await db.scalars(
            sa.select(GoalDraft)
            .where(GoalDraft.user_id == user.id, GoalDraft.status != DraftStatus.discarded)
            .order_by(GoalDraft.created_at.desc(), GoalDraft.id.desc())
            .limit(limit)
        )
    ).all()
    out = []
    for d in rows:
        plan = DraftPlan.model_validate(d.plan)
        out.append(
            DraftSummary(
                id=d.id,
                status=d.status,
                title=plan.title,
                prompt=d.prompt,
                task_count=sum(len(m.tasks) for m in plan.milestones),
                total_minutes=plan.total_minutes(),
                goal_id=d.goal_id,
                created_at=d.created_at,
            )
        )
    return out


# --- editing and deciding -----------------------------------------------------------------


def _require_pending(d: GoalDraft) -> None:
    if d.status != DraftStatus.pending:
        raise Conflict(f"This draft is already {d.status.value}.", code="draft_not_pending")


async def update_plan(
    db: AsyncSession, user: users.User, draft_id: uuid.UUID, plan: DraftPlan
) -> None:
    d = await get_draft(db, user.id, draft_id)
    _require_pending(d)
    d.plan = plan.model_dump(mode="json")
    await db.flush()
    await _record(db, user.id, d, ActivityAction.updated, Actor.user, {"plan": [None, "edited"]})


async def discard(db: AsyncSession, user: users.User, draft_id: uuid.UUID) -> None:
    d = await get_draft(db, user.id, draft_id)
    _require_pending(d)
    d.status, d.decided_at = DraftStatus.discarded, utcnow()
    await db.flush()
    await _record(
        db,
        user.id,
        d,
        ActivityAction.status_changed,
        Actor.user,
        {"status": ["pending", "discarded"]},
    )


async def _link_subject(
    db: AsyncSession, user: users.User, subject_id: uuid.UUID, goal_id: uuid.UUID
) -> None:
    """Link the subject to the new goal, unless it already serves another one."""
    try:
        subject = await learning.get_subject(db, user.id, subject_id)
    except NotFound:
        return
    if subject.goal_id is None:
        await learning.update_subject(
            db, user, subject_id, SubjectPatch(goal_id=goal_id), actor=Actor.ai
        )


async def approve(
    db: AsyncSession, user: users.User, draft_id: uuid.UUID, opts: ApproveDraft
) -> None:
    """Create the goal, its milestones, tasks and dependencies in this transaction. The
    rows are written by the AI on the user's approval, so they carry `actor = ai` and
    `source = ai`."""
    d = await get_draft(db, user.id, draft_id)
    _require_pending(d)
    plan = DraftPlan.model_validate(d.plan)
    tz_name = user.timezone

    goal = await goals.create_goal(
        db,
        user,
        GoalCreate(
            title=plan.title,
            description=plan.description,
            completion_criteria=plan.completion_criteria,
            horizon=plan.horizon,
            priority=plan.priority,
            target_date=plan.target_date,
            source=Source.ai,
        ),
        actor=Actor.ai,
    )
    # A topic may have been deleted since the draft was made; such tasks lose the link.
    live_topics = await tasks.topic_links(
        db, user.id, {t.topic_id for m in plan.milestones for t in m.tasks if t.topic_id}
    )
    ids: dict[str, uuid.UUID] = {}
    for m in plan.milestones:
        ms = await goals.create_milestone(
            db,
            user,
            goal.id,
            MilestoneCreate(
                title=m.title,
                description=m.description,
                target_date=m.target_date,
                source=Source.ai,
            ),
            actor=Actor.ai,
        )
        # A milestone's date becomes its tasks' (all-day) due date, so the planner can
        # schedule toward it.
        due = local_midnight(m.target_date, tz_name) if m.target_date else None
        for t in m.tasks:
            task = await tasks.create_task(
                db,
                user,
                TaskCreate(
                    title=t.title,
                    description=t.description,
                    priority=t.priority,
                    goal_id=goal.id,
                    milestone_id=ms.id,
                    due_at=due,
                    due_all_day=due is not None,
                    estimated_minutes=t.estimated_minutes,
                    difficulty=t.difficulty,
                    energy=t.energy,
                    topic_id=t.topic_id if t.topic_id in live_topics else None,
                    source=Source.ai,
                ),
                actor=Actor.ai,
            )
            ids[t.key] = task.id
    for m in plan.milestones:
        for t in m.tasks:
            for dep in t.depends_on:
                await tasks.add_dependency(db, user, ids[t.key], ids[dep], actor=Actor.ai)

    if plan.subject_id is not None:
        await _link_subject(db, user, plan.subject_id, goal.id)

    d.status, d.decided_at, d.goal_id = DraftStatus.approved, utcnow(), goal.id
    if opts.schedule:
        # The goal stands on its own; failing to schedule it (no availability, say) is
        # reported on the draft rather than undoing the approval.
        try:
            async with db.begin_nested():
                proposal = await planner.propose(
                    db, user, PlanRequest(goal_id=goal.id, days=opts.days)
                )
            d.proposal_id = proposal.id
        except AppError as exc:
            d.schedule_error = exc.detail
    await db.flush()
    await _record(
        db,
        user.id,
        d,
        ActivityAction.status_changed,
        Actor.user,
        {"status": ["pending", "approved"], "goal_id": [None, str(goal.id)]},
    )
