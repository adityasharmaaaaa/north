"""P2.2 GoalPilot decomposition: normalising model output, the draft → approve flow, and the
Claude provider's handling of refusals and API errors. The LLM is always faked here."""

from collections.abc import Iterator
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx
import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, Unprocessable
from app.core.time import local_today
from app.modules.activity.models import ActivityLog
from app.modules.goalpilot import provider
from app.modules.goalpilot.draft import EmptyPlan, normalize
from app.modules.goalpilot.models import AiRun
from app.modules.goalpilot.schemas import DraftPlan, LlmPlan

TODAY = date(2026, 11, 21)


def llm_plan(**over: Any) -> LlmPlan:
    base: dict[str, Any] = {
        "title": "Master PostgreSQL",
        "description": "Go from basics to tuning in 30 days.",
        "completion_criteria": "Can explain and tune a slow query plan.",
        "horizon": "monthly",
        "priority": "high",
        "target_date": None,
        "assumptions": ["You know basic SQL."],
        "questions": [],
        "milestones": [
            {
                "title": "Fundamentals",
                "target_date": None,
                "tasks": [
                    {
                        "key": "t1",
                        "title": "Read the architecture chapter",
                        "estimated_minutes": 60,
                        "priority": "high",
                        "depends_on": [],
                    },
                    {
                        "key": "t2",
                        "title": "Set up a local cluster",
                        "estimated_minutes": 45,
                        "priority": "medium",
                        "depends_on": ["t1"],
                    },
                ],
            },
            {
                "title": "Indexing",
                "target_date": None,
                "tasks": [
                    {
                        "key": "t3",
                        "title": "Benchmark B-tree vs GIN",
                        "estimated_minutes": 90,
                        "priority": "medium",
                        "depends_on": ["t2"],
                    },
                ],
            },
        ],
    }
    base.update(over)
    return LlmPlan.model_validate(base)


class FakeDecomposer:
    name = "fake"
    model = "fake-model"

    def __init__(self, plan: LlmPlan | None = None, error: AppError | None = None) -> None:
        self.plan, self.error = plan or llm_plan(), error
        self.calls: list[tuple[str, str]] = []

    async def decompose(self, system: str, prompt: str) -> provider.Completion:
        self.calls.append((system, prompt))
        if self.error:
            raise self.error
        return provider.Completion(self.plan, "fake", "fake-model", 1200, 800, 5, "req_1")


@pytest.fixture(autouse=True)
def _no_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    yield
    provider.set_decomposer(None)


@pytest.fixture
def fake() -> FakeDecomposer:
    f = FakeDecomposer()
    provider.set_decomposer(f)
    return f


# --- normalisation (pure) ----------------------------------------------------------------


def test_normalize_clamps_and_rekeys() -> None:
    raw = llm_plan(
        target_date=TODAY + timedelta(days=30),
        milestones=[
            {
                "title": "  A   milestone ",
                "target_date": TODAY + timedelta(days=90),  # beyond the goal: capped
                "tasks": [
                    {
                        "key": "t1",
                        "title": "Huge",
                        "estimated_minutes": 2000,
                        "priority": "high",
                        "difficulty": 9,
                        "depends_on": ["t1", "zz"],
                    },
                    {
                        "key": "t1",
                        "title": "Tiny",
                        "estimated_minutes": 3,
                        "priority": "low",
                        "depends_on": [],
                    },
                    {
                        "key": "x y!",
                        "title": "   ",
                        "estimated_minutes": 30,
                        "priority": "low",
                        "depends_on": [],
                    },
                ],
            },
            {"title": "Past", "target_date": TODAY - timedelta(days=1), "tasks": []},
        ],
    )
    plan = normalize(raw, TODAY)
    m1, m2 = plan.milestones
    assert m1.title == "A milestone"
    assert m1.target_date == TODAY + timedelta(days=30)
    assert m2.target_date is None
    huge, tiny = m1.tasks  # the blank-titled task is dropped
    assert (huge.estimated_minutes, huge.difficulty) == (480, 5)
    assert tiny.estimated_minutes == 15
    assert huge.key == "t1" and tiny.key == "t1-2"
    assert huge.depends_on == []  # self + unknown dropped


def test_normalize_breaks_cycles_and_drops_past_target() -> None:
    raw = llm_plan(
        target_date=TODAY - timedelta(days=3),
        milestones=[
            {
                "title": "M",
                "tasks": [
                    {
                        "key": "a",
                        "title": "A",
                        "estimated_minutes": 30,
                        "priority": "low",
                        "depends_on": ["b"],
                    },
                    {
                        "key": "b",
                        "title": "B",
                        "estimated_minutes": 30,
                        "priority": "low",
                        "depends_on": ["a"],
                    },
                ],
            }
        ],
    )
    plan = normalize(raw, TODAY)
    assert plan.target_date is None
    a, b = plan.milestones[0].tasks
    assert a.depends_on == ["b"] and b.depends_on == []


def test_normalize_rejects_empty_plan() -> None:
    with pytest.raises(EmptyPlan):
        normalize(llm_plan(milestones=[{"title": "M", "tasks": []}]), TODAY)


def test_draft_plan_validates_graph() -> None:
    plan = normalize(llm_plan(), TODAY).model_dump(mode="json")
    plan["milestones"][0]["tasks"][0]["depends_on"] = ["t3"]  # t3 → t2 → t1 → t3
    with pytest.raises(ValidationError, match="cycle"):
        DraftPlan.model_validate(plan)
    plan["milestones"][0]["tasks"][0]["depends_on"] = ["nope"]
    with pytest.raises(ValidationError, match="unknown task"):
        DraftPlan.model_validate(plan)
    plan["milestones"][0]["tasks"][0]["depends_on"] = []
    plan["milestones"][1]["tasks"][0]["key"] = "t1"
    with pytest.raises(ValidationError, match="unique"):
        DraftPlan.model_validate(plan)


# --- API ---------------------------------------------------------------------------------


async def test_not_configured(client: AsyncClient) -> None:
    r = await client.get("/goalpilot/status")
    assert r.json()["configured"] is False
    r = await client.post("/goalpilot/drafts", json={"prompt": "Learn Rust"})
    assert r.status_code == 503 and r.json()["code"] == "ai_not_configured"


async def test_decompose_creates_only_a_draft(
    client: AsyncClient, fake: FakeDecomposer, db: AsyncSession
) -> None:
    r = await client.post(
        "/goalpilot/drafts",
        json={"prompt": "I want to master PostgreSQL in 30 days", "details": "2h a day"},
    )
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["status"] == "pending" and d["model"] == "fake-model"
    assert d["plan"]["title"] == "Master PostgreSQL"
    assert d["total_minutes"] == 195

    # The model saw today's date in the user's timezone and the user's details.
    _, prompt = fake.calls[0]
    assert local_today("Asia/Kolkata").isoformat() in prompt and "2h a day" in prompt

    run = await db.scalar(sa.select(AiRun))
    assert run is not None and run.kind == "goal_decomposition" and run.input_tokens == 1200
    # Nothing real yet.
    assert (await client.get("/goals")).json() == []
    assert (await client.get("/tasks")).json()["items"] == []
    assert (await client.get("/goalpilot/drafts")).json()[0]["task_count"] == 3


async def test_refusal_creates_nothing(client: AsyncClient, db: AsyncSession) -> None:
    provider.set_decomposer(FakeDecomposer(error=Unprocessable("declined", code="ai_refused")))
    r = await client.post("/goalpilot/drafts", json={"prompt": "Something"})
    assert r.status_code == 422 and r.json()["code"] == "ai_refused"
    assert (await client.get("/goalpilot/drafts")).json() == []


async def test_edit_then_approve(
    client: AsyncClient, fake: FakeDecomposer, db: AsyncSession
) -> None:
    d = (await client.post("/goalpilot/drafts", json={"prompt": "Postgres"})).json()
    plan = d["plan"]
    target = (local_today("Asia/Kolkata") + timedelta(days=20)).isoformat()
    plan["title"] = "Postgres, properly"
    plan["target_date"] = target
    plan["milestones"][0]["target_date"] = target
    plan["milestones"][1]["tasks"][0]["estimated_minutes"] = 120

    bad = {**plan, "milestones": []}
    r = await client.put(f"/goalpilot/drafts/{d['id']}/plan", json=bad)
    assert r.status_code == 422

    r = await client.put(f"/goalpilot/drafts/{d['id']}/plan", json=plan)
    assert r.status_code == 200 and r.json()["total_minutes"] == 225

    r = await client.post(f"/goalpilot/drafts/{d['id']}/approve", json={"schedule": False})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "approved" and out["goal_id"] and out["proposal_id"] is None

    goal = (await client.get(f"/goals/{out['goal_id']}")).json()
    assert goal["title"] == "Postgres, properly" and goal["source"] == "ai"
    assert goal["target_date"] == target
    tasks = (await client.get("/tasks", params={"goal_id": out["goal_id"]})).json()["items"]
    by_title = {t["title"]: t for t in tasks}
    assert len(tasks) == 3
    first = by_title["Read the architecture chapter"]
    assert first["due_all_day"] and first["source"] == "ai" and first["milestone_id"]
    assert by_title["Benchmark B-tree vs GIN"]["estimated_minutes"] == 120
    detail = (await client.get(f"/tasks/{by_title['Set up a local cluster']['id']}")).json()
    assert [x["id"] for x in detail["dependencies"]] == [first["id"]]

    actors = set(
        (
            await db.scalars(
                sa.select(ActivityLog.actor).where(ActivityLog.entity_type.in_(("goal", "task")))
            )
        ).all()
    )
    assert actors == {"ai"}

    r = await client.post(f"/goalpilot/drafts/{d['id']}/approve", json={})
    assert r.status_code == 409 and r.json()["code"] == "draft_not_pending"
    r = await client.put(f"/goalpilot/drafts/{d['id']}/plan", json=plan)
    assert r.status_code == 409


async def test_approve_can_request_a_schedule(client: AsyncClient, fake: FakeDecomposer) -> None:
    windows = [{"weekday": w, "start_time": "09:00", "end_time": "13:00"} for w in range(7)]
    assert (await client.put("/me/availability", json={"windows": windows})).status_code == 200
    d = (await client.post("/goalpilot/drafts", json={"prompt": "Postgres"})).json()
    r = await client.post(
        f"/goalpilot/drafts/{d['id']}/approve", json={"schedule": True, "days": 7}
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["proposal_id"]
    p = (await client.get(f"/planner/proposals/{out['proposal_id']}")).json()
    assert p["status"] == "pending"
    # The proposal only covers the new goal's tasks, and the calendar is untouched.
    goal_tasks = {
        t["id"]
        for t in (await client.get("/tasks", params={"goal_id": out["goal_id"]})).json()["items"]
    }
    assert p["items"] and {i["task_id"] for i in p["items"]} <= goal_tasks


async def test_schedule_failure_keeps_the_goal(client: AsyncClient, fake: FakeDecomposer) -> None:
    d = (await client.post("/goalpilot/drafts", json={"prompt": "Postgres"})).json()
    r = await client.post(f"/goalpilot/drafts/{d['id']}/approve", json={"schedule": True})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "approved" and out["goal_id"] and out["proposal_id"] is None
    assert "availability" in out["schedule_error"]


async def test_discard_and_isolation(
    client: AsyncClient, other: AsyncClient, fake: FakeDecomposer
) -> None:
    d = (await client.post("/goalpilot/drafts", json={"prompt": "Postgres"})).json()
    assert (await other.get(f"/goalpilot/drafts/{d['id']}")).status_code == 404
    assert (await other.post(f"/goalpilot/drafts/{d['id']}/discard")).status_code == 404
    r = await client.post(f"/goalpilot/drafts/{d['id']}/discard")
    assert r.json()["status"] == "discarded"
    assert (await client.get("/goalpilot/drafts")).json() == []
    r = await client.post(f"/goalpilot/drafts/{d['id']}/approve", json={})
    assert r.status_code == 409


# --- the Claude provider, with the SDK call stubbed ---------------------------------------


def _claude(monkeypatch: pytest.MonkeyPatch, result: Any) -> provider.ClaudeDecomposer:
    c = provider.ClaudeDecomposer("sk-test", "claude-opus-5-5", 5)

    async def parse(**kwargs: Any) -> Any:
        assert kwargs["output_format"] is LlmPlan and kwargs["fallbacks"] == "default"
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(c._client.beta.messages, "parse", parse)
    return c


def _response(stop: str, parsed: LlmPlan | None) -> Any:
    return SimpleNamespace(
        stop_reason=stop,
        parsed_output=parsed,
        model="claude-opus-5-5",
        usage=SimpleNamespace(input_tokens=10, output_tokens=20),
        _request_id="req_x",
    )


async def test_claude_provider_maps_outcomes(monkeypatch: pytest.MonkeyPatch) -> None:
    ok = await _claude(monkeypatch, _response("end_turn", llm_plan())).decompose("s", "p")
    assert ok.plan.title == "Master PostgreSQL" and ok.request_id == "req_x"

    with pytest.raises(AppError) as e:
        await _claude(monkeypatch, _response("refusal", None)).decompose("s", "p")
    assert e.value.code == "ai_refused"

    with pytest.raises(AppError) as e:
        await _claude(monkeypatch, _response("max_tokens", None)).decompose("s", "p")
    assert e.value.code == "ai_invalid_output"

    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    auth = anthropic.AuthenticationError(
        "bad key", response=httpx.Response(401, request=req), body=None
    )
    with pytest.raises(AppError) as e:
        await _claude(monkeypatch, auth).decompose("s", "p")
    assert e.value.code == "ai_auth_failed" and e.value.status == 502


async def test_draft_for_a_subject_links_topics_and_goal(
    client: AsyncClient, fake: FakeDecomposer
) -> None:
    s = (await client.post("/subjects", json={"name": "PostgreSQL"})).json()
    arch = (await client.post(f"/subjects/{s['id']}/topics", json={"title": "Architecture"})).json()
    idx = (await client.post(f"/subjects/{s['id']}/topics", json={"title": "Indexing"})).json()
    r = await client.post(
        f"/topics/{idx['id']}/prerequisites", json={"prerequisite_id": arch["id"]}
    )
    assert r.status_code == 201
    plan = llm_plan()
    plan.milestones[0].tasks[0].topic = "p1"
    plan.milestones[1].tasks[0].topic = "p2"
    plan.milestones[0].tasks[1].topic = "p99"  # unknown key: dropped
    fake.plan = plan

    r = await client.post("/goalpilot/drafts", json={"prompt": "Postgres", "subject_id": s["id"]})
    assert r.status_code == 201, r.text
    d = r.json()
    # The model saw the topics by key, with prerequisites, and no ids.
    _, prompt = fake.calls[0]
    assert '"key": "p2"' in prompt and '"prerequisites": [\n' in prompt
    assert arch["id"] not in prompt
    t1, t2 = d["plan"]["milestones"][0]["tasks"]
    assert t1["topic_id"] == arch["id"] and t2["topic_id"] is None
    assert d["plan"]["subject_id"] == s["id"]

    r = await client.post(f"/goalpilot/drafts/{d['id']}/approve", json={"schedule": False})
    assert r.status_code == 200, r.text
    goal_id = r.json()["goal_id"]
    tasks = (await client.get("/tasks", params={"goal_id": goal_id})).json()["items"]
    assert {t["title"]: t["topic_id"] for t in tasks} == {
        "Read the architecture chapter": arch["id"],
        "Set up a local cluster": None,
        "Benchmark B-tree vs GIN": idx["id"],
    }
    assert (await client.get(f"/subjects/{s['id']}")).json()["goal_id"] == goal_id


def test_normalize_maps_topic_keys() -> None:
    import uuid

    topic = uuid.uuid4()
    raw = llm_plan()
    raw.milestones[0].tasks[0].topic = "p1"
    raw.milestones[0].tasks[1].topic = "nope"
    plan = normalize(raw, TODAY, {"p1": topic})
    a, b = plan.milestones[0].tasks
    assert a.topic_id == topic and b.topic_id is None
