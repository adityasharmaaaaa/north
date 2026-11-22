"""P2.3 natural-language scheduling: normalising the model's reading of a command, and the
command → proposal / what-if flow. The LLM is always faked here."""

import json
import uuid
from collections.abc import Callable, Iterator
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import local_today
from app.modules.goalpilot import provider
from app.modules.goalpilot.command import Keys, normalize_command
from app.modules.goalpilot.models import AiRun
from app.modules.goalpilot.schemas import LlmCommand
from app.modules.planner.schemas import (
    AddTime,
    ChangeRequest,
    KeepFree,
    MoveSessions,
    WhatIfRequest,
)

Make = Callable[..., Any]
IST = ZoneInfo("Asia/Kolkata")
TODAY = date(2026, 11, 22)


def cmd(**over: Any) -> LlmCommand:
    base: dict[str, Any] = {
        "intent": "change",
        "summary": "Keep Sunday free.",
        "changes": [],
        "what_if": None,
        "note": None,
    }
    base.update(over)
    return LlmCommand.model_validate(base)


def change(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "kind": "keep_free",
        "dates": [],
        "start_time": None,
        "end_time": None,
        "session_keys": [],
        "task_keys": [],
        "goal_key": None,
        "minutes_per_day": None,
        "days": None,
    }
    base.update(over)
    return base


# --- normalisation (pure) ----------------------------------------------------------------


def test_normalize_maps_keys_and_drops_bad_parts() -> None:
    g, t, s = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    keys = Keys(goals={"g1": g}, tasks={"t1": t}, sessions={"s1": s})
    sunday = TODAY + timedelta(days=7)
    out = normalize_command(
        cmd(
            changes=[
                change(dates=[sunday, TODAY - timedelta(days=1), TODAY + timedelta(days=90)]),
                change(kind="move_sessions", session_keys=["s1", "s9"], dates=[TODAY]),
                change(
                    kind="add_time",
                    goal_key="g1",
                    minutes_per_day=5000,
                    dates=[TODAY],
                    start_time="06:00",
                    end_time="05:00",  # ends before it starts: range dropped
                ),
                change(kind="limit_load", goal_key="g404", dates=[TODAY], minutes_per_day=60),
                change(
                    kind="add_time",
                    task_keys=["t1"],
                    minutes_per_day=60,
                    dates=[TODAY],
                    start_time="7:30",
                    end_time="noon",
                ),  # bad time: change dropped
            ]
        ),
        keys,
        TODAY,
        14,
        "“Keep Sunday free”",
    )
    assert isinstance(out.request, ChangeRequest)
    kinds = [type(c) for c in out.request.changes]
    assert kinds == [KeepFree, MoveSessions, AddTime]
    keep, move, add = out.request.changes
    assert isinstance(keep, KeepFree) and keep.dates == [sunday]
    assert isinstance(move, MoveSessions) and move.session_ids == [s]
    assert isinstance(add, AddTime)
    assert add.goal_id == g and add.minutes_per_day == 720 and add.start_time is None
    assert len(out.notes) >= 3


def test_normalize_unsupported_and_empty() -> None:
    out = normalize_command(
        cmd(intent="unsupported", note="I can't create gym events yet."), Keys(), TODAY, 14, "x"
    )
    assert out.request is None and out.notes == ["I can't create gym events yet."]
    out = normalize_command(
        cmd(changes=[change(kind="finish_earlier", goal_key="g9", days=5)]), Keys(), TODAY, 14, "x"
    )
    assert out.request is None


def test_normalize_what_if() -> None:
    g = uuid.uuid4()
    out = normalize_command(
        cmd(
            intent="what_if",
            what_if={
                "goal_keys": ["g1", "g2"],
                "days_off": [TODAY + timedelta(days=1), TODAY + timedelta(days=60)],
                "extra_work": [{"label": "  C++ ", "minutes_per_week": 600}],
                "finish_earlier_days": None,
            },
        ),
        Keys(goals={"g1": g}),
        TODAY,
        14,
        "x",
    )
    req = out.request
    assert isinstance(req, WhatIfRequest)
    assert req.goal_ids == [g] and req.days_off == [TODAY + timedelta(days=1)]
    assert req.extra_work[0].label == "C++" and req.finish_earlier_days == 0


# --- API -------------------------------------------------------------------------------


class FakeInterpreter:
    name = "fake"
    model = "fake-model"

    def __init__(self) -> None:
        self.next: Callable[[dict[str, Any]], LlmCommand] = lambda _ctx: cmd(
            intent="unsupported", note="Not set up."
        )
        self.prompts: list[str] = []

    async def interpret(self, system: str, prompt: str) -> provider.CommandCompletion:
        self.prompts.append(prompt)
        ctx = json.loads(prompt.split("<context>")[1].split("</context>")[0])
        return provider.CommandCompletion(self.next(ctx), "fake", "fake-model", 900, 120, 4, "r")


@pytest.fixture(autouse=True)
def _no_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    yield
    provider.set_interpreter(None)


@pytest.fixture
def fake() -> FakeInterpreter:
    f = FakeInterpreter()
    provider.set_interpreter(f)
    return f


async def _setup(client: AsyncClient, make: Make) -> tuple[dict[str, Any], dict[str, Any], date]:
    windows = [{"weekday": d, "start_time": "00:00", "end_time": "23:45"} for d in range(7)]
    assert (await client.put("/me/availability", json={"windows": windows})).status_code == 200
    goal = await make("goals", title="C++", horizon="monthly")
    task = await make("tasks", title="Templates chapter", goal_id=goal["id"], estimated_minutes=60)
    day = local_today("Asia/Kolkata") + timedelta(days=1)
    start = datetime.combine(day, time(10), tzinfo=IST)
    s = await make(
        f"tasks/{task['id']}/sessions",
        start_at=start.isoformat(),
        end_at=(start + timedelta(hours=1)).isoformat(),
    )
    return goal, s, day


async def test_command_becomes_a_proposal(
    client: AsyncClient, make: Make, fake: FakeInterpreter, db: AsyncSession
) -> None:
    goal, s, day = await _setup(client, make)
    target = day + timedelta(days=1)

    def answer(ctx: dict[str, Any]) -> LlmCommand:
        (sess,) = ctx["sessions"]
        assert sess["task"] == "Templates chapter" and sess["goal"] == "g1"
        return cmd(
            summary="Move tomorrow's C++ session to the day after.",
            changes=[change(kind="move_sessions", session_keys=[sess["key"]], dates=[target])],
        )

    fake.next = answer
    r = await client.post("/goalpilot/commands", json={"text": "move tomorrow's C++ session"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["intent"] == "change" and out["proposal_id"]
    p = (await client.get(f"/planner/proposals/{out['proposal_id']}")).json()
    assert p["status"] == "pending" and p["title"] == "“move tomorrow's C++ session”"
    (item,) = p["items"]
    assert item["action"] == "move" and item["session_id"] == s["id"]
    assert datetime.fromisoformat(item["start_at"]).astimezone(IST).date() == target

    # The model saw names and keys, never ids or the user's email.
    prompt = fake.prompts[0]
    assert goal["id"] not in prompt and s["id"] not in prompt and "@" not in prompt
    run = (await db.scalars(sa.select(AiRun).where(AiRun.kind == "schedule_command"))).one()
    assert run.output["intent"] == "change"


async def test_command_what_if(client: AsyncClient, make: Make, fake: FakeInterpreter) -> None:
    await _setup(client, make)
    fake.next = lambda ctx: cmd(
        intent="what_if",
        summary="What if you add 10 hours of C++ a week?",
        what_if={
            "goal_keys": [],
            "days_off": [],
            "extra_work": [{"label": "C++", "minutes_per_week": 600}],
            "finish_earlier_days": None,
        },
    )
    out = (await client.post("/goalpilot/commands", json={"text": "what if +10h C++/week"})).json()
    assert out["intent"] == "what_if" and out["proposal_id"] is None
    assert out["what_if"]["scenario"]["extra"][0]["requested_minutes"] == 600
    assert (await client.get("/planner/proposals")).json() == []


async def test_command_unsupported_and_wider_dates(
    client: AsyncClient, make: Make, fake: FakeInterpreter
) -> None:
    await _setup(client, make)
    out = (await client.post("/goalpilot/commands", json={"text": "book a gym slot"})).json()
    assert out["intent"] == "unsupported" and out["notes"] == ["Not set up."]

    # A date beyond the requested horizon (but within 28 days) widens the plan.
    far = local_today("Asia/Kolkata") + timedelta(days=20)
    fake.next = lambda ctx: cmd(
        changes=[change(kind="keep_free", dates=[far])],
    )
    r = await client.post("/goalpilot/commands", json={"text": "keep that day free", "days": 7})
    out = r.json()
    assert r.status_code == 200 and out["intent"] == "change"


async def test_command_needs_a_key(client: AsyncClient) -> None:
    r = await client.post("/goalpilot/commands", json={"text": "keep Sundays free"})
    assert r.status_code == 503 and r.json()["code"] == "ai_not_configured"
