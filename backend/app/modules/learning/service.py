"""Learning OS core (P3.2). Owns subjects, the topic tree, topic prerequisites (a DAG that may
cross subjects) and learning resources.

Study work is ordinary tasks (`tasks.topic_id`) and focus sessions, so the planner, calendar
and dashboard need nothing new. Study time is computed from finished sessions: a session's
topic is its task's topic, or its own `topic_id` for ad-hoc study. Nothing here is stored
twice. The tasks module validates and labels topic references through `tasks.ref_hooks`,
registered at startup (ADR 0001)."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import utcnow
from app.modules.activity import service as activity
from app.modules.goals import service as goals
from app.modules.goals.schemas import GoalRef
from app.modules.learning import review
from app.modules.learning.lookups import get_subject, get_topic
from app.modules.learning.lookups import topic_refs as _topic_refs
from app.modules.learning.models import (
    LearningResource,
    Subject,
    Topic,
    TopicPrerequisite,
    TopicStatus,
)
from app.modules.learning.schemas import (
    Move,
    NextTopic,
    ResourceCreate,
    ResourceOut,
    ResourcePatch,
    SubjectCreate,
    SubjectDetail,
    SubjectOut,
    SubjectPatch,
    SubjectRef,
    TopicCounts,
    TopicCreate,
    TopicDetail,
    TopicMove,
    TopicOut,
    TopicPatch,
    TopicRef,
    TopicState,
)
from app.modules.sessions.models import WorkSession
from app.modules.sessions.service import DONE
from app.modules.tasks import service as tasks
from app.modules.tasks.schemas import TaskRef, TopicLink
from app.modules.users import service as users
from app.shared import quickfind as qf
from app.shared.enums import ActivityAction, Actor
from app.shared.graph import reaches
from app.shared.ordering import key_between
from app.shared.quickfind import Found

__all__ = ["get_subject", "get_topic", "register_hooks"]

SUBJECT_FIELDS = ["name", "color", "area_id", "goal_id"]
TOPIC_FIELDS = ["title", "subject_id", "parent_topic_id", "status", "confidence"]
RESOURCE_FIELDS = ["kind", "title", "url", "topic_id", "status", "progress"]


@dataclass
class Study:
    minutes: int = 0
    last_at: datetime | None = None


# --- lookups ---------------------------------------------------------------------------


async def get_resource(
    db: AsyncSession, user_id: uuid.UUID, resource_id: uuid.UUID
) -> LearningResource:
    r = await db.get(LearningResource, resource_id)
    if r is None or r.user_id != user_id:
        raise NotFound("Resource not found.", code="resource_not_found")
    return r


async def _subjects(db: AsyncSession, user_id: uuid.UUID) -> list[Subject]:
    rows = await db.scalars(
        sa.select(Subject).where(Subject.user_id == user_id).order_by(Subject.position, Subject.id)
    )
    return list(rows.all())


async def _topics(
    db: AsyncSession, user_id: uuid.UUID, subject_id: uuid.UUID | None = None
) -> list[Topic]:
    stmt = sa.select(Topic).where(Topic.user_id == user_id)
    if subject_id is not None:
        stmt = stmt.where(Topic.subject_id == subject_id)
    return list((await db.scalars(stmt.order_by(Topic.position, Topic.id))).all())


async def _edges(
    db: AsyncSession, topic_ids: Iterable[uuid.UUID]
) -> list[tuple[uuid.UUID, uuid.UUID]]:
    """(topic_id, prerequisite_id) for edges touching any of the topics, in either direction."""
    ids = list(topic_ids)
    if not ids:
        return []
    rows = await db.execute(
        sa.select(TopicPrerequisite.topic_id, TopicPrerequisite.prerequisite_id).where(
            sa.or_(TopicPrerequisite.topic_id.in_(ids), TopicPrerequisite.prerequisite_id.in_(ids))
        )
    )
    return [(r.topic_id, r.prerequisite_id) for r in rows]


def tree_order(topics: list[Topic]) -> list[Topic]:
    """Parents before children, siblings by position (depth-first)."""
    children: dict[uuid.UUID | None, list[Topic]] = {}
    ids = {t.id for t in topics}
    for t in topics:  # already sorted by position
        parent = t.parent_topic_id if t.parent_topic_id in ids else None
        children.setdefault(parent, []).append(t)
    out: list[Topic] = []

    def walk(parent: uuid.UUID | None) -> None:
        for t in children.get(parent, []):
            out.append(t)
            walk(t.id)

    walk(None)
    return out


def topic_states(
    topics: dict[uuid.UUID, Topic],
    prereqs: dict[uuid.UUID, list[uuid.UUID]],
    status_of: dict[uuid.UUID, TopicStatus],
) -> dict[uuid.UUID, TopicState]:
    """A topic is locked while any prerequisite of it, or of one of its ancestors, is not
    completed: a subtopic can't be ready if its parent isn't."""
    out: dict[uuid.UUID, TopicState] = {}

    def blocked(tid: uuid.UUID, seen: set[uuid.UUID]) -> bool:
        if tid in seen:
            return False
        seen.add(tid)
        if any(status_of.get(p) != TopicStatus.completed for p in prereqs.get(tid, [])):
            return True
        parent = topics[tid].parent_topic_id if tid in topics else None
        return parent is not None and parent in topics and blocked(parent, seen)

    for tid, t in topics.items():
        if t.status == TopicStatus.completed:
            out[tid] = "done"
        else:
            out[tid] = "locked" if blocked(tid, set()) else "ready"
    return out


# --- study time (from sessions) --------------------------------------------------------


def _session_topic() -> sa.ColumnElement[uuid.UUID]:
    return sa.func.coalesce(tasks.Task.topic_id, WorkSession.topic_id)


async def study_by_topic(
    db: AsyncSession, user_id: uuid.UUID, subject_id: uuid.UUID | None = None
) -> dict[uuid.UUID, Study]:
    topic_col = _session_topic().label("topic_id")
    stmt = (
        sa.select(
            topic_col,
            sa.func.coalesce(sa.func.sum(WorkSession.actual_minutes), 0),
            sa.func.max(WorkSession.actual_start_at),
        )
        .select_from(WorkSession)
        .outerjoin(tasks.Task, tasks.Task.id == WorkSession.task_id)
        .where(WorkSession.user_id == user_id, WorkSession.status.in_(DONE))
        .group_by(topic_col)
    )
    if subject_id is not None:
        stmt = stmt.join(Topic, Topic.id == _session_topic()).where(Topic.subject_id == subject_id)
    else:
        stmt = stmt.where(_session_topic().is_not(None))
    return {r[0]: Study(int(r[1] or 0), r[2]) for r in await db.execute(stmt) if r[0] is not None}


# --- read models -----------------------------------------------------------------------


def _subject_out(
    s: Subject,
    topics: list[Topic],
    study: dict[uuid.UUID, Study],
    goal_refs: dict[uuid.UUID, GoalRef],
) -> SubjectOut:
    item = SubjectOut.model_validate(s)
    counts = TopicCounts(total=len(topics))
    for t in topics:
        setattr(counts, t.status.value, getattr(counts, t.status.value) + 1)
    item.topics = counts
    item.progress = round(counts.completed / counts.total, 4) if counts.total else 0.0
    rated = [t.confidence for t in topics if t.confidence is not None]
    item.avg_confidence = round(sum(rated) / len(rated), 1) if rated else None
    mine = [study[t.id] for t in topics if t.id in study]
    item.study_minutes = sum(x.minutes for x in mine)
    item.last_studied_at = max((x.last_at for x in mine if x.last_at), default=None)
    item.goal = goal_refs.get(s.goal_id) if s.goal_id else None
    return item


async def list_subjects(
    db: AsyncSession, user: users.User, *, include_archived: bool = False
) -> list[SubjectOut]:
    subjects = [s for s in await _subjects(db, user.id) if include_archived or not s.archived_at]
    topics = await _topics(db, user.id)
    study = await study_by_topic(db, user.id)
    goal_refs = await goals.refs(db, user.id, {s.goal_id for s in subjects if s.goal_id})
    by_subject: dict[uuid.UUID, list[Topic]] = {}
    for t in topics:
        by_subject.setdefault(t.subject_id, []).append(t)
    return [_subject_out(s, by_subject.get(s.id, []), study, goal_refs) for s in subjects]


async def _decorate_topics(
    db: AsyncSession, user_id: uuid.UUID, topics: list[Topic], study: dict[uuid.UUID, Study]
) -> tuple[list[TopicOut], dict[uuid.UUID, list[uuid.UUID]], set[uuid.UUID]]:
    """TopicOut for each topic, plus the prerequisite map and the ids of prerequisites that
    live outside `topics` (other subjects)."""
    by_id = {t.id: t for t in topics}
    prereqs: dict[uuid.UUID, list[uuid.UUID]] = {}
    for topic_id, prereq_id in await _edges(db, by_id):
        if topic_id in by_id:
            prereqs.setdefault(topic_id, []).append(prereq_id)
    outside = {p for ps in prereqs.values() for p in ps if p not in by_id}
    status_of = {t.id: t.status for t in topics}
    if outside:
        rows = await db.execute(sa.select(Topic.id, Topic.status).where(Topic.id.in_(outside)))
        status_of.update({r.id: r.status for r in rows})
    states = topic_states(by_id, prereqs, status_of)

    res_rows = await db.execute(
        sa.select(LearningResource.topic_id, sa.func.count())
        .where(LearningResource.topic_id.in_(list(by_id)))
        .group_by(LearningResource.topic_id)
    )
    res_counts = {r[0]: int(r[1]) for r in res_rows}
    out = []
    for t in topics:
        item = TopicOut.model_validate(t)
        item.state = states[t.id]
        item.prerequisite_ids = sorted(prereqs.get(t.id, []))
        s = study.get(t.id)
        if s:
            item.study_minutes, item.last_studied_at = s.minutes, s.last_at
        item.resource_count = res_counts.get(t.id, 0)
        item.has_notes = bool(t.notes and t.notes.strip())
        out.append(item)
    return out, prereqs, outside


async def subject_detail(
    db: AsyncSession, user: users.User, subject_id: uuid.UUID
) -> SubjectDetail:
    s = await get_subject(db, user.id, subject_id)
    topics = tree_order(await _topics(db, user.id, s.id))
    study = await study_by_topic(db, user.id, s.id)
    goal_refs = await goals.refs(db, user.id, {s.goal_id} if s.goal_id else set())
    detail = SubjectDetail.model_validate(_subject_out(s, topics, study, goal_refs).model_dump())
    detail.topic_list, _, outside = await _decorate_topics(db, user.id, topics, study)
    detail.external_prerequisites = await _topic_refs(db, user.id, outside)
    resources = await db.scalars(
        sa.select(LearningResource)
        .where(LearningResource.subject_id == s.id)
        .order_by(LearningResource.created_at, LearningResource.id)
    )
    detail.resources = [ResourceOut.model_validate(r) for r in resources]
    return detail


async def topic_detail(db: AsyncSession, user: users.User, topic_id: uuid.UUID) -> TopicDetail:
    t = await get_topic(db, user.id, topic_id)
    subject = await get_subject(db, user.id, t.subject_id)
    study = await study_by_topic(db, user.id, subject.id)
    # States depend on ancestors, so decorate the whole subject and pick this topic.
    decorated, prereqs, _ = await _decorate_topics(
        db, user.id, await _topics(db, user.id, subject.id), study
    )
    item = next(d for d in decorated if d.id == t.id)
    detail = TopicDetail.model_validate(
        {**item.model_dump(), "notes": t.notes, "subject": SubjectRef.model_validate(subject)}
    )
    dependents = {tid for tid, pid in await _edges(db, [t.id]) if pid == t.id}
    detail.prerequisites = await _topic_refs(db, user.id, set(prereqs.get(t.id, [])))
    detail.dependents = await _topic_refs(db, user.id, dependents)
    if t.parent_topic_id:
        parents = await _topic_refs(db, user.id, {t.parent_topic_id})
        detail.parent = parents[0] if parents else None
    resources = await db.scalars(
        sa.select(LearningResource)
        .where(LearningResource.topic_id == t.id)
        .order_by(LearningResource.created_at, LearningResource.id)
    )
    detail.resources = [ResourceOut.model_validate(r) for r in resources]
    task_rows = await db.scalars(
        sa.select(tasks.Task)
        .where(tasks.Task.topic_id == t.id, tasks.Task.deleted_at.is_(None))
        .order_by(tasks.Task.created_at.desc())
        .limit(50)
    )
    detail.tasks = [TaskRef.model_validate(x) for x in task_rows]
    detail.cards = await review.topic_cards(db, user.id, t.id)
    detail.revisions = await review.topic_revisions(db, user.id, t.id)
    return detail


async def search_topics(
    db: AsyncSession,
    user: users.User,
    *,
    subject_id: uuid.UUID | None = None,
    q: str | None = None,
    include_completed: bool = True,
    limit: int = 50,
) -> list[TopicRef]:
    """For pickers (task form, focus timer)."""
    stmt = (
        sa.select(Topic, Subject.name)
        .join(Subject, Subject.id == Topic.subject_id)
        .where(Topic.user_id == user.id, Subject.archived_at.is_(None))
    )
    if subject_id:
        stmt = stmt.where(Topic.subject_id == subject_id)
    if q:
        pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(sa.or_(Topic.title.ilike(pattern), Subject.name.ilike(pattern)))
    if not include_completed:
        stmt = stmt.where(Topic.status != TopicStatus.completed)
    rows = await db.execute(stmt.order_by(Subject.position, Topic.position, Topic.id).limit(limit))
    out = []
    for topic, subject_name in rows:
        ref = TopicRef.model_validate(topic)
        ref.subject_name = subject_name
        out.append(ref)
    return out


def _days_ago(when: datetime | None, now: datetime) -> int | None:
    return None if when is None else max(0, (now - when).days)


async def next_up(
    db: AsyncSession, user: users.User, *, limit: int = 6, per_subject: int = 3
) -> list[NextTopic]:
    """Topics you can study now: not completed, every prerequisite (of the topic and its
    ancestors) completed, and no unfinished subtopics (suggest the leaves). Ordered by
    subject position, then confidence (low first), then staleness (longest since studied,
    never studied first). At most `per_subject` from one subject, so one long subject
    doesn't crowd out the rest."""
    subjects = {s.id: s for s in await _subjects(db, user.id) if s.archived_at is None}
    topics = [t for t in await _topics(db, user.id) if t.subject_id in subjects]
    by_id = {t.id: t for t in topics}
    study = await study_by_topic(db, user.id)
    decorated, _, _ = await _decorate_topics(db, user.id, topics, study)
    open_children = {
        t.parent_topic_id for t in topics if t.parent_topic_id and t.status != TopicStatus.completed
    }
    ready = [d for d in decorated if d.state == "ready" and d.id not in open_children]
    epoch = datetime.min.replace(tzinfo=UTC)
    ready.sort(
        key=lambda d: (
            subjects[d.subject_id].position,
            d.confidence or 0,
            d.last_studied_at or epoch,
            by_id[d.id].position,
            d.id,
        )
    )
    now = utcnow()
    out: list[NextTopic] = []
    taken: dict[uuid.UUID, int] = {}
    for d in ready:
        if taken.get(d.subject_id, 0) >= per_subject:
            continue
        taken[d.subject_id] = taken.get(d.subject_id, 0) + 1
        parts = ["prerequisites done" if d.prerequisite_ids else "no prerequisites"]
        if d.status == TopicStatus.learning:
            parts.insert(0, "in progress")
        if d.confidence is not None:
            parts.append(f"confidence {d.confidence}/5")
        days = _days_ago(d.last_studied_at, now)
        parts.append("not studied yet" if days is None else f"last studied {days}d ago")
        out.append(
            NextTopic(
                topic=d,
                subject=SubjectRef.model_validate(subjects[d.subject_id]),
                reason=" · ".join(parts).capitalize(),
            )
        )
        if len(out) >= limit:
            break
    return out


# --- ordering helper -------------------------------------------------------------------


async def _place(
    db: AsyncSession,
    siblings: sa.Select[Any],
    key_col: Any,
    after_key: str | None,
    before_key: str | None,
) -> str:
    """A position key directly after `after_key` / before `before_key` among `siblings`
    (a select of their keys, excluding the item being moved); at the end if neither."""
    lower, upper = after_key, before_key
    if lower is not None and upper is None:
        upper = await db.scalar(siblings.where(key_col > lower).order_by(key_col).limit(1))
    elif upper is not None and lower is None:
        lower = await db.scalar(siblings.where(key_col < upper).order_by(key_col.desc()).limit(1))
    elif lower is None and upper is None:
        lower = await db.scalar(siblings.order_by(key_col.desc()).limit(1))
    if lower is not None and upper is not None and lower >= upper:
        raise Unprocessable("after_id must sort before before_id.", code="invalid_move")
    return key_between(lower, upper)


# --- subject writes --------------------------------------------------------------------


async def _record(
    db: AsyncSession,
    user_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    action: ActivityAction,
    changes: dict[str, list[object]] | None,
    actor: Actor,
) -> None:
    await activity.record(
        db,
        user_id=user_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor=actor,
        changes=changes,
    )


async def _unique_name(
    db: AsyncSession, user_id: uuid.UUID, name: str, exclude: uuid.UUID | None = None
) -> None:
    stmt = sa.select(Subject.id).where(
        Subject.user_id == user_id, sa.func.lower(Subject.name) == name.lower()
    )
    if exclude:
        stmt = stmt.where(Subject.id != exclude)
    if await db.scalar(stmt) is not None:
        raise Conflict(f"You already have a subject called “{name}”.", code="subject_exists")


async def create_subject(
    db: AsyncSession, user: users.User, data: SubjectCreate, actor: Actor = Actor.user
) -> Subject:
    name = data.name.strip()
    await _unique_name(db, user.id, name)
    await users.ensure_area(db, user.id, data.area_id)
    if data.goal_id:
        await goals.get_goal(db, user.id, data.goal_id)
    last = await db.scalar(
        sa.select(Subject.position)
        .where(Subject.user_id == user.id)
        .order_by(Subject.position.desc())
        .limit(1)
    )
    s = Subject(
        user_id=user.id,
        **{**data.model_dump(), "name": name},
        position=key_between(last, None),
    )
    db.add(s)
    await db.flush()
    await _record(
        db,
        user.id,
        "subject",
        s.id,
        ActivityAction.created,
        activity.snapshot(s, SUBJECT_FIELDS),
        actor,
    )
    return s


async def update_subject(
    db: AsyncSession,
    user: users.User,
    subject_id: uuid.UUID,
    patch: SubjectPatch,
    actor: Actor = Actor.user,
) -> Subject:
    s = await get_subject(db, user.id, subject_id)
    data = patch.model_dump(exclude_unset=True)
    for required in ("name", "color", "archived"):
        if required in data and data[required] is None:
            raise Unprocessable(f"{required} cannot be null.", code="null_not_allowed")
    if "name" in data:
        data["name"] = data["name"].strip()
        await _unique_name(db, user.id, data["name"], exclude=s.id)
    if "area_id" in data:
        await users.ensure_area(db, user.id, data["area_id"])
    if data.get("goal_id"):
        await goals.get_goal(db, user.id, data["goal_id"])
    archived = data.pop("archived", None)
    changes = activity.diff(s, data)
    for key, value in data.items():
        setattr(s, key, value)
    if archived is not None and archived != (s.archived_at is not None):
        s.archived_at = utcnow() if archived else None
        changes["archived"] = [not archived, archived]
    await db.flush()
    if changes:
        await _record(db, user.id, "subject", s.id, ActivityAction.updated, changes, actor)
    return s


async def move_subject(
    db: AsyncSession, user: users.User, subject_id: uuid.UUID, body: Move
) -> Subject:
    s = await get_subject(db, user.id, subject_id)
    if s.id in (body.after_id, body.before_id):
        raise Unprocessable("A subject cannot be placed relative to itself.", code="invalid_move")
    after = (await get_subject(db, user.id, body.after_id)).position if body.after_id else None
    before = (await get_subject(db, user.id, body.before_id)).position if body.before_id else None
    siblings = sa.select(Subject.position).where(Subject.user_id == user.id, Subject.id != s.id)
    s.position = await _place(db, siblings, Subject.position, after, before)
    await db.flush()
    return s


async def delete_subject(
    db: AsyncSession, user: users.User, subject_id: uuid.UUID, actor: Actor = Actor.user
) -> None:
    """Deletes the subject with its topics and resources. Tasks and sessions stay (they
    are history) and lose their topic link."""
    s = await get_subject(db, user.id, subject_id)
    await _record(
        db, user.id, "subject", s.id, ActivityAction.deleted, {"name": [s.name, None]}, actor
    )
    await db.delete(s)
    await db.flush()


# --- topic writes ----------------------------------------------------------------------


def _apply_status(t: Topic, status: TopicStatus) -> None:
    t.status = status
    if status == TopicStatus.completed:
        t.completed_at = t.completed_at or datetime.now(UTC)
    else:
        t.completed_at = None


async def _check_parent(
    db: AsyncSession,
    user_id: uuid.UUID,
    subject_id: uuid.UUID,
    topic_id: uuid.UUID | None,
    parent_id: uuid.UUID | None,
) -> None:
    if parent_id is None:
        return
    parent = await get_topic(db, user_id, parent_id)
    if parent.subject_id != subject_id:
        raise Unprocessable(
            "A subtopic must be in the same subject as its parent.", code="topic_subject_mismatch"
        )
    if topic_id is not None and (
        parent_id == topic_id
        or await reaches(
            db,
            table="topics",
            from_col="id",
            to_col="parent_topic_id",
            start=parent_id,
            target=topic_id,
        )
    ):
        raise Unprocessable(
            "A topic cannot be nested under itself or one of its subtopics.", code="topic_cycle"
        )


def _siblings(
    subject_id: uuid.UUID, parent_id: uuid.UUID | None, exclude: uuid.UUID | None
) -> sa.Select[Any]:
    stmt = sa.select(Topic.position).where(
        Topic.subject_id == subject_id,
        Topic.parent_topic_id.is_(None)
        if parent_id is None
        else Topic.parent_topic_id == parent_id,
    )
    return stmt.where(Topic.id != exclude) if exclude else stmt


async def create_topic(
    db: AsyncSession,
    user: users.User,
    subject_id: uuid.UUID,
    data: TopicCreate,
    actor: Actor = Actor.user,
) -> Topic:
    s = await get_subject(db, user.id, subject_id)
    await _check_parent(db, user.id, s.id, None, data.parent_topic_id)
    siblings = _siblings(s.id, data.parent_topic_id, None)
    t = Topic(
        user_id=user.id,
        subject_id=s.id,
        parent_topic_id=data.parent_topic_id,
        title=data.title.strip(),
        confidence=data.confidence,
        notes=data.notes,
        position=await _place(db, siblings, Topic.position, None, None),
    )
    _apply_status(t, data.status)
    db.add(t)
    await db.flush()
    await _record(
        db,
        user.id,
        "topic",
        t.id,
        ActivityAction.created,
        activity.snapshot(t, TOPIC_FIELDS),
        actor,
    )
    await review.on_topic_status(db, user, t, None, actor)
    return t


async def update_topic(
    db: AsyncSession,
    user: users.User,
    topic_id: uuid.UUID,
    patch: TopicPatch,
    actor: Actor = Actor.user,
) -> Topic:
    t = await get_topic(db, user.id, topic_id)
    data = patch.model_dump(exclude_unset=True)
    for required in ("title", "status"):
        if required in data and data[required] is None:
            raise Unprocessable(f"{required} cannot be null.", code="null_not_allowed")
    if "title" in data:
        data["title"] = data["title"].strip()
    changes = activity.diff(t, {k: v for k, v in data.items() if k != "notes"})
    if "notes" in data and data["notes"] != t.notes:
        changes["notes"] = ["…", "…"]  # notes can be long; record that they changed
    status = data.pop("status", None)
    old_status = t.status
    for key, value in data.items():
        setattr(t, key, value)
    if status is not None:
        _apply_status(t, status)
    await db.flush()
    if changes:
        action = (
            ActivityAction.status_changed if set(changes) == {"status"} else ActivityAction.updated
        )
        await _record(db, user.id, "topic", t.id, action, changes, actor)
    await review.on_topic_status(db, user, t, old_status, actor)
    return t


async def move_topic(
    db: AsyncSession, user: users.User, topic_id: uuid.UUID, body: TopicMove
) -> Topic:
    """Reorder within the subject's tree, possibly under a new parent."""
    t = await get_topic(db, user.id, topic_id)
    if t.id in (body.after_id, body.before_id):
        raise Unprocessable("A topic cannot be placed relative to itself.", code="invalid_move")
    await _check_parent(db, user.id, t.subject_id, t.id, body.parent_topic_id)

    async def key_of(neighbour: uuid.UUID) -> str:
        other = await get_topic(db, user.id, neighbour)
        if other.subject_id != t.subject_id or other.parent_topic_id != body.parent_topic_id:
            raise Unprocessable("Neighbour topic has a different parent.", code="invalid_move")
        return other.position

    after = await key_of(body.after_id) if body.after_id else None
    before = await key_of(body.before_id) if body.before_id else None
    siblings = _siblings(t.subject_id, body.parent_topic_id, t.id)
    old_parent = t.parent_topic_id
    t.position = await _place(db, siblings, Topic.position, after, before)
    t.parent_topic_id = body.parent_topic_id
    await db.flush()
    if old_parent != body.parent_topic_id:
        changes = {
            "parent_topic_id": [activity.jsonable(old_parent), activity.jsonable(t.parent_topic_id)]
        }
        await _record(db, user.id, "topic", t.id, ActivityAction.updated, changes, Actor.user)
    return t


async def delete_topic(
    db: AsyncSession, user: users.User, topic_id: uuid.UUID, actor: Actor = Actor.user
) -> None:
    """Deletes one topic. Its subtopics move up to its parent and its resources move to the
    subject, so nothing else is lost; tasks and sessions keep existing without the link."""
    t = await get_topic(db, user.id, topic_id)
    await review.on_topic_deleted(db, user, t.id)
    await db.execute(
        sa.update(Topic)
        .where(Topic.parent_topic_id == t.id)
        .values(parent_topic_id=t.parent_topic_id)
    )
    await db.execute(
        sa.update(LearningResource).where(LearningResource.topic_id == t.id).values(topic_id=None)
    )
    await _record(
        db, user.id, "topic", t.id, ActivityAction.deleted, {"title": [t.title, None]}, actor
    )
    await db.delete(t)
    await db.flush()


async def add_prerequisite(
    db: AsyncSession,
    user: users.User,
    topic_id: uuid.UUID,
    prerequisite_id: uuid.UUID,
    actor: Actor = Actor.user,
) -> None:
    await get_topic(db, user.id, topic_id)
    await get_topic(db, user.id, prerequisite_id)
    if topic_id == prerequisite_id:
        raise Unprocessable("A topic cannot be its own prerequisite.", code="prerequisite_cycle")
    if await db.get(TopicPrerequisite, (topic_id, prerequisite_id)):
        raise Conflict("That prerequisite is already set.", code="prerequisite_exists")
    if await reaches(
        db,
        table="topic_prerequisites",
        from_col="topic_id",
        to_col="prerequisite_id",
        start=prerequisite_id,
        target=topic_id,
    ):
        raise Unprocessable(
            "That would make a loop: the prerequisite already depends on this topic.",
            code="prerequisite_cycle",
        )
    db.add(TopicPrerequisite(topic_id=topic_id, prerequisite_id=prerequisite_id))
    await db.flush()
    await _record(
        db,
        user.id,
        "topic",
        topic_id,
        ActivityAction.updated,
        {"prerequisite_added": [None, str(prerequisite_id)]},
        actor,
    )


async def remove_prerequisite(
    db: AsyncSession,
    user: users.User,
    topic_id: uuid.UUID,
    prerequisite_id: uuid.UUID,
    actor: Actor = Actor.user,
) -> None:
    await get_topic(db, user.id, topic_id)
    edge = await db.get(TopicPrerequisite, (topic_id, prerequisite_id))
    if edge is None:
        raise NotFound("That prerequisite isn't set.", code="prerequisite_not_found")
    await db.delete(edge)
    await db.flush()
    await _record(
        db,
        user.id,
        "topic",
        topic_id,
        ActivityAction.updated,
        {"prerequisite_removed": [str(prerequisite_id), None]},
        actor,
    )


# --- resource writes -------------------------------------------------------------------


async def _check_resource_topic(
    db: AsyncSession, user_id: uuid.UUID, subject_id: uuid.UUID, topic_id: uuid.UUID | None
) -> None:
    if topic_id is not None and (await get_topic(db, user_id, topic_id)).subject_id != subject_id:
        raise Unprocessable(
            "The topic belongs to a different subject.", code="topic_subject_mismatch"
        )


async def create_resource(
    db: AsyncSession,
    user: users.User,
    subject_id: uuid.UUID,
    data: ResourceCreate,
    actor: Actor = Actor.user,
) -> LearningResource:
    s = await get_subject(db, user.id, subject_id)
    await _check_resource_topic(db, user.id, s.id, data.topic_id)
    r = LearningResource(user_id=user.id, subject_id=s.id, **data.model_dump())
    db.add(r)
    await db.flush()
    await _record(
        db,
        user.id,
        "resource",
        r.id,
        ActivityAction.created,
        activity.snapshot(r, RESOURCE_FIELDS),
        actor,
    )
    return r


async def update_resource(
    db: AsyncSession,
    user: users.User,
    resource_id: uuid.UUID,
    patch: ResourcePatch,
    actor: Actor = Actor.user,
) -> LearningResource:
    r = await get_resource(db, user.id, resource_id)
    data = patch.model_dump(exclude_unset=True)
    for required in ("kind", "title", "status", "progress", "problems_solved"):
        if required in data and data[required] is None:
            raise Unprocessable(f"{required} cannot be null.", code="null_not_allowed")
    if "topic_id" in data:
        await _check_resource_topic(db, user.id, r.subject_id, data["topic_id"])
    changes = activity.diff(r, data)
    for key, value in data.items():
        setattr(r, key, value)
    await db.flush()
    if changes:
        await _record(db, user.id, "resource", r.id, ActivityAction.updated, changes, actor)
    return r


async def delete_resource(
    db: AsyncSession, user: users.User, resource_id: uuid.UUID, actor: Actor = Actor.user
) -> None:
    r = await get_resource(db, user.id, resource_id)
    await _record(
        db, user.id, "resource", r.id, ActivityAction.deleted, {"title": [r.title, None]}, actor
    )
    await db.delete(r)
    await db.flush()


# --- hooks registered into the tasks module --------------------------------------------


async def _topic_links(
    db: AsyncSession, user_id: uuid.UUID, ids: set[uuid.UUID]
) -> dict[uuid.UUID, TopicLink]:
    rows = await db.execute(
        sa.select(Topic.id, Topic.title, Topic.subject_id, Subject.name)
        .join(Subject, Subject.id == Topic.subject_id)
        .where(Topic.user_id == user_id, Topic.id.in_(ids))
    )
    return {r[0]: TopicLink(id=r[0], title=r[1], subject_id=r[2], subject_name=r[3]) for r in rows}


def register_hooks() -> None:
    tasks.ref_hooks.topic_links = _topic_links
    review.register_hooks()


async def quick_find(db: AsyncSession, user_id: uuid.UUID, q: str, limit: int) -> list[Found]:
    """Topics, shown with their subject."""
    s = qf.score(Topic.title, q)
    stmt = (
        sa.select(Topic, Subject.name, s)
        .join(Subject, Subject.id == Topic.subject_id)
        .where(Topic.user_id == user_id, Subject.archived_at.is_(None))
    )
    if q:
        stmt = stmt.where(qf.matches(Topic.title, q))
    rows = await db.execute(stmt.order_by(s.desc(), Topic.updated_at.desc()).limit(limit))
    return [
        Found(
            "topic",
            t.id,
            t.title,
            subject,
            f"/learning/{t.subject_id}?topic={t.id}",
            int(sc),
            t.updated_at,
        )
        for t, subject, sc in rows.all()
    ]
