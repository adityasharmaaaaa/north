"""What the model sees and what we keep of its answer. Pure.

The model gets the facts with every id replaced: goals become keys `g1…`, tasks keep only
their title. It sees no names, emails or ids. Its answer is normalised before it is stored:
text is trimmed to size, at most three suggestions are kept, and a suggestion that points at
an unknown goal key loses the goal (and its `goal` action becomes `none`)."""

import json
import uuid
from datetime import datetime
from typing import Any

from app.modules.goalpilot.schemas import LlmBrief
from app.modules.insights.schemas import (
    DailyFacts,
    FactGoal,
    Narrative,
    PeriodFacts,
    Suggestion,
)

MAX_HEADLINE = 240
MAX_BODY = 2400
MAX_SUGGESTION = 300
MAX_SUGGESTIONS = 3
MAX_CHALLENGE = 280

DAILY_PROMPT = """\
You write the morning briefing inside a personal productivity app. You get today's facts, \
computed by the app from the user's own tasks, calendar, goals, reviews, habits and money. \
Write for the user, in the second person, like a sharp chief of staff: calm, specific, brief.

- `headline`: one sentence on what deserves attention first today.
- `body`: 2 to 4 short markdown bullets. Name real tasks and goals from the facts. Say how to \
spend the free time left (minutes are in the facts) across the priorities, and mention \
overdue work, deadlines this week, goals that are behind, and reviews due only when they \
matter today. Never invent a task, event, number or deadline that is not in the facts.
- `suggestions`: up to 3 concrete adjustments the user could make, each a single sentence \
with the place to act: `plan` (the planner), `what_if`, `review_cards`, `goal` (with that \
goal's key) or `journal`. Leave it empty when the day already looks right.
- If there is little data, say so in one line and suggest the single most useful next step."""

REVIEW_PROMPT = """\
You write the {kind} review inside a personal productivity app. You get the period's facts, \
computed by the app from the user's tasks, focus sessions, learning, habits, fitness, money \
and journal, plus the current state of goals and overdue work. Write for the user, in the \
second person: honest, specific and encouraging without flattery.

- `headline`: one sentence that sums up the {period}.
- `body`: 3 to 5 short markdown bullets: the main achievements (name them), where time \
actually went (deep work against the previous {period}, planned against kept), what slipped \
(missed sessions, unfinished and overdue work), and recurring patterns you can see in the \
facts (including the journal's challenges). Compare with the targets where the facts give \
them. When `in_progress` is true, the {period} is not over: say "so far".
- `suggestions`: up to 3 realistic adjustments for next {period}, each a single sentence \
with the place to act: `plan`, `what_if`, `review_cards`, `goal` (with that goal's key) or \
`journal`. Prefer small changes the user can keep over big resolutions.
- Never invent numbers, tasks or events that are not in the facts. If the facts are thin, \
say so briefly."""


def review_prompt(kind: str) -> str:
    period = "week" if kind == "weekly" else "month"
    return REVIEW_PROMPT.format(kind=kind, period=period)


def _goal_keys(goals: list[FactGoal]) -> dict[uuid.UUID, str]:
    keys: dict[uuid.UUID, str] = {}
    for g in goals:
        if g.id not in keys:
            keys[g.id] = f"g{len(keys) + 1}"
    return keys


def _keyed_goal(g: FactGoal, keys: dict[uuid.UUID, str]) -> dict[str, Any]:
    out = g.model_dump(mode="json", exclude={"id"})
    return {"key": keys[g.id], **out}


def _task(t: Any) -> dict[str, Any]:
    return t.model_dump(mode="json", exclude={"id", "goal_id"}, exclude_none=True)  # type: ignore[no-any-return]


def daily_context(facts: DailyFacts, timezone: str) -> tuple[dict[str, Any], dict[str, uuid.UUID]]:
    keys = _goal_keys(facts.goals_attention)
    data = facts.model_dump(mode="json", exclude={"priorities", "deadlines", "overdue"})
    data["goals_attention"] = [_keyed_goal(g, keys) for g in facts.goals_attention]
    data["priorities"] = [_task(t) for t in facts.priorities]
    data["deadlines"] = [_task(t) for t in facts.deadlines]
    data["overdue"] = [_task(t) for t in facts.overdue]
    data["timezone"] = timezone
    return data, {v: k for k, v in keys.items()}


def period_context(
    facts: PeriodFacts, timezone: str
) -> tuple[dict[str, Any], dict[str, uuid.UUID]]:
    keys = _goal_keys(facts.goals)
    data = facts.model_dump(mode="json", exclude={"goals", "overdue", "challenges"})
    data["goals"] = [_keyed_goal(g, keys) for g in facts.goals]
    data["overdue"] = [_task(t) for t in facts.overdue]
    data["challenges"] = [c[:MAX_CHALLENGE] for c in facts.challenges]
    data["timezone"] = timezone
    return data, {v: k for k, v in keys.items()}


def user_message(context: dict[str, Any]) -> str:
    return "Facts (JSON):\n" + json.dumps(context, ensure_ascii=False, indent=1)


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def normalize(
    brief: LlmBrief,
    goal_ids: dict[str, uuid.UUID],
    *,
    generated_at: datetime,
    ai_run_id: uuid.UUID | None,
) -> Narrative:
    suggestions: list[Suggestion] = []
    for s in brief.suggestions:
        text = _clip(s.text, MAX_SUGGESTION)
        if not text:
            continue
        goal_id = goal_ids.get((s.goal or "").strip().lower())
        action = s.action
        if action == "goal" and goal_id is None:
            action = "none"
        suggestions.append(Suggestion(text=text, action=action, goal_id=goal_id))
        if len(suggestions) == MAX_SUGGESTIONS:
            break
    return Narrative(
        headline=_clip(brief.headline, MAX_HEADLINE),
        body=_clip(brief.body, MAX_BODY),
        suggestions=suggestions,
        generated_at=generated_at,
        ai_run_id=ai_run_id,
    )
