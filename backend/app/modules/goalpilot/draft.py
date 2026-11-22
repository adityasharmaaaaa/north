"""Turns whatever the model returned into a valid, editable `DraftPlan`.

The model proposes; this code decides. It is pure and deterministic: clamps estimates, drops
dates in the past, re-keys tasks, and removes dependency edges that are unknown or would
form a cycle, so a slightly-off answer still becomes a usable draft instead of an error."""

import re
import uuid
from datetime import date

from app.modules.goalpilot.schemas import (
    DraftMilestone,
    DraftPlan,
    DraftTask,
    LlmPlan,
    has_cycle,
)

MIN_TASK, MAX_TASK = 15, 8 * 60
MAX_MILESTONES, MAX_TASKS_PER_MILESTONE, MAX_TASKS = 20, 60, 200


class EmptyPlan(ValueError):
    pass


def _text(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    value = " ".join(value.split())
    return value[:limit] or None


def _minutes(value: int) -> int:
    value = max(MIN_TASK, min(MAX_TASK, value))
    return int(5 * round(value / 5))


def _future(d: date | None, today: date, cap: date | None = None) -> date | None:
    if d is None or d < today:
        return None
    return min(d, cap) if cap else d


def _key(raw: str, used: set[str]) -> str:
    base = re.sub(r"[^A-Za-z0-9_-]", "", raw)[:16] or "t"
    key, n = base, 2
    while key in used:
        key, n = f"{base}-{n}", n + 1
    used.add(key)
    return key


def normalize(
    raw: LlmPlan,
    today: date,
    topics: dict[str, uuid.UUID] | None = None,
    subject_id: uuid.UUID | None = None,
) -> DraftPlan:
    """`topics` maps the topic keys shown to the model to topic ids; unknown keys are
    dropped."""
    topics = topics or {}
    target = _future(raw.target_date, today)
    used: set[str] = set()
    renamed: dict[str, str] = {}
    milestones: list[DraftMilestone] = []
    pending_deps: list[tuple[DraftTask, list[str]]] = []
    count = 0

    for m in raw.milestones[:MAX_MILESTONES]:
        title = _text(m.title, 300)
        if not title:
            continue
        tasks: list[DraftTask] = []
        for t in m.tasks[:MAX_TASKS_PER_MILESTONE]:
            t_title = _text(t.title, 500)
            if not t_title or count >= MAX_TASKS:
                continue
            key = _key(t.key, used)
            renamed.setdefault(t.key, key)
            task = DraftTask(
                key=key,
                title=t_title,
                description=_text(t.description, 4000),
                estimated_minutes=_minutes(t.estimated_minutes),
                priority=t.priority,
                difficulty=max(1, min(5, t.difficulty)) if t.difficulty else None,
                energy=t.energy,
                topic_id=topics.get(t.topic) if t.topic else None,
            )
            tasks.append(task)
            pending_deps.append((task, t.depends_on))
            count += 1
        milestones.append(
            DraftMilestone(
                title=title,
                description=_text(m.description, 4000),
                target_date=_future(m.target_date, today, target),
                tasks=tasks,
            )
        )
    if not milestones or count == 0:
        raise EmptyPlan("The AI returned a plan without any tasks.")

    # Add dependency edges one by one, keeping only those that point at a known task and
    # don't close a cycle.
    graph: dict[str, list[str]] = {t.key: [] for t, _ in pending_deps}
    for task, deps in pending_deps:
        for d in deps[:20]:
            dep = renamed.get(d)
            if dep is None or dep == task.key or dep in graph[task.key]:
                continue
            graph[task.key].append(dep)
            if has_cycle(graph):
                graph[task.key].pop()
        task.depends_on = graph[task.key]

    return DraftPlan(
        title=_text(raw.title, 300) or "Untitled goal",
        description=_text(raw.description, 4000),
        completion_criteria=_text(raw.completion_criteria, 4000),
        horizon=raw.horizon,
        priority=raw.priority,
        target_date=target,
        milestones=milestones,
        assumptions=[a for a in (_text(x, 500) for x in raw.assumptions[:20]) if a],
        questions=[q for q in (_text(x, 500) for x in raw.questions[:10]) if q],
        subject_id=subject_id,
    )
