"""P5.3: the read-only assistant. Keys instead of ids, strict tool schemas, the tool loop
with a scripted model (parallel calls, streaming events, replayed history, citations as
links), limits (tool calls, timeout), refusals, not-configured, conversations, and privacy."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, date, datetime
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.modules.assistant import model as model_mod
from app.modules.assistant import tools
from app.modules.assistant.keys import Refs, minimal
from app.modules.assistant.model import Step
from app.modules.assistant.models import Message
from app.modules.goalpilot.models import AiRun

Make = Callable[..., Any]


# --- pure --------------------------------------------------------------------------------


class _Ref(BaseModel):
    id: uuid.UUID
    title: str


class _Row(BaseModel):
    id: uuid.UUID
    title: str
    goal_id: uuid.UUID | None
    goal: _Ref | None
    tag_ids: list[uuid.UUID]
    created_at: datetime
    due_at: datetime | None
    notes: str | None
    subtasks: list[_Ref]


def test_minimal_keys_ids_and_drops_noise() -> None:
    gid, tid = uuid.uuid4(), uuid.uuid4()
    refs = Refs()
    row = _Row(
        id=tid,
        title="Write intro",
        goal_id=gid,
        goal=_Ref(id=gid, title="Thesis"),
        tag_ids=[uuid.uuid4()],
        created_at=datetime(2026, 11, 1, tzinfo=UTC),
        due_at=datetime(2026, 11, 23, 4, 30, tzinfo=UTC),
        notes=None,
        subtasks=[_Ref(id=uuid.uuid4(), title=f"s{i}") for i in range(30)],
    )
    out = minimal(row, refs, "Asia/Kolkata", "task")
    assert out["key"] == "T1" and out["goal"] == {"key": "G1", "title": "Thesis"}
    # goal_id and the nested goal share one key; tags have no kind and go.
    assert "goal_id" not in out and "tag_ids" not in out and "tags" not in out
    assert "created_at" not in out and "notes" not in out
    assert out["due_at"] == "2026-11-23 10:00"  # local time
    assert out["subtasks"][0] == {"key": "T2", "title": "s0"}
    assert len(out["subtasks"]) == 26 and out["subtasks"][-1] == "… 5 more"
    assert refs.resolve("t1", "task") == tid and refs.resolve("[G1]") == gid
    assert refs.resolve("G1", "task") is None and refs.resolve("Z9") is None
    # Keys are stable when the same record comes back.
    assert refs.key("goal", gid) == "G1"
    again = Refs(dict(refs.data))
    assert again.key("task", tid) == "T1" and again.key("note", uuid.uuid4()) == "N1"


def test_tool_schemas_are_strict() -> None:
    names = [s["name"] for s in tools.schemas()]
    assert len(names) == len(set(names)) == 21  # 12 read + 9 write (proposals)
    text = json.dumps(tools.schemas())
    for word in ('"minimum"', '"maximum"', '"maxLength"', '"default"'):
        assert word not in text
    # Keywords go, but a property that happens to be called "title" stays.
    create = next(s for s in tools.schemas() if s["name"] == "create_task")["input_schema"]
    assert "title" in create["properties"] and "title" in create["required"]
    assert "title" not in create["properties"]["title"]

    def objects(node: Any) -> Iterator[dict[str, Any]]:
        if isinstance(node, dict):
            if node.get("type") == "object":
                yield node
            for v in node.values():
                yield from objects(v)
        elif isinstance(node, list):
            for v in node:
                yield from objects(v)

    for schema in tools.schemas():
        assert schema["strict"] is True
        assert all(o["additionalProperties"] is False for o in objects(schema["input_schema"]))


# --- a scripted model --------------------------------------------------------------------


def text(t: str) -> dict[str, Any]:
    return {"type": "text", "text": t}


def use(name: str, input_: dict[str, Any], id_: str | None = None) -> dict[str, Any]:
    return {
        "type": "tool_use",
        "id": id_ or f"tu_{uuid.uuid4().hex[:8]}",
        "name": name,
        "input": input_,
    }


class Scripted:
    name = "fake"
    model = "fake-assistant"

    def __init__(
        self,
        *steps: list[dict[str, Any]] | Callable[[list[dict[str, Any]]], list[dict[str, Any]]],
        stop: str | None = None,
    ) -> None:
        self.steps = list(steps)
        self.calls: list[list[dict[str, Any]]] = []
        self.system: list[str] = []
        self.stop = stop
        self.delay = 0.0

    async def stream(
        self, *, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]
    ) -> AsyncIterator[str | Step]:
        self.calls.append(json.loads(json.dumps(messages)))
        self.system.append(system)
        if self.delay:
            await asyncio.sleep(self.delay)
        script = self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]
        content = script(messages) if callable(script) else script
        for b in content:
            if b["type"] == "text":
                for word in b["text"].split(" "):
                    yield word + " "
        stop = self.stop or (
            "tool_use" if any(b["type"] == "tool_use" for b in content) else "end_turn"
        )
        yield Step(content, stop, self.model, 100, 20, 0, 5, "req_1")


@pytest.fixture
def scripted() -> Iterator[Callable[..., Scripted]]:
    def install(*steps: Any, **kw: Any) -> Scripted:
        m = Scripted(*steps, **kw)
        model_mod.set_model(m)
        return m

    yield install
    model_mod.set_model(None)


async def ask(client: AsyncClient, conv: str, q: str, status: int = 200) -> list[dict[str, Any]]:
    r = await client.post(f"/assistant/conversations/{conv}/messages", json={"text": q})
    assert r.status_code == status, r.text
    if status != 200:
        return [r.json()]
    assert r.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]


async def new_conv(make: Make) -> str:
    return (await make("assistant/conversations"))["id"]  # type: ignore[no-any-return]


def results(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The tool results in the last user message the model was sent."""
    return [b for b in messages[-1]["content"] if b["type"] == "tool_result"]


# --- the loop ----------------------------------------------------------------------------


async def test_turn_runs_parallel_tools_streams_and_replays(
    client: AsyncClient, make: Make, db: AsyncSession, scripted: Callable[..., Scripted]
) -> None:
    goal = await make(
        "goals", title="Ship the thesis", horizon="quarterly", target_date="2027-01-31"
    )
    await make("tasks", title="Write the intro", goal_id=goal["id"], priority="high")
    model = scripted(
        [text("Let me look."), use("search_tasks", {"query": "intro"}), use("list_goals", {})],
        [text("Your top task is **Write the intro** for Ship the thesis.")],
        [text("You asked about the intro.")],
    )
    conv = await new_conv(make)
    events = await ask(client, conv, "What should I work on?")
    kinds = [e["type"] for e in events]
    assert kinds[0] == "start" and kinds[-1] == "done"
    assert [e["label"] for e in events if e["type"] == "tool"] == ["Tasks: intro", "Goals"]
    assert "step" in kinds
    streamed = "".join(e["text"] for e in events if e["type"] == "text")
    assert "Write the intro" in streamed
    done = events[-1]["reply"]
    assert done["status"] == "ok" and done["role"] == "assistant"
    assert done["text"].startswith("Let me look.\n\nYour top task")
    assert [t["name"] for t in done["tool_calls"]] == ["search_tasks", "list_goals"]

    # Both results went back in one user message, keyed and without ids.
    sent = model.calls[1]
    res = results(sent)
    assert len(res) == 2 and not any(r.get("is_error") for r in res)
    tasks_json = json.loads(res[0]["content"])
    assert tasks_json["tasks"][0]["title"] == "Write the intro"
    assert tasks_json["tasks"][0]["key"] == "T1" and tasks_json["tasks"][0]["goal"]["key"] == "G1"
    assert goal["id"] not in res[0]["content"] and goal["id"] not in res[1]["content"]
    # The question carried the local time; the system prompt has no date in it.
    first = model.calls[0][0]["content"]
    assert (
        first[0]["text"].startswith("<context>Now: ")
        and first[1]["text"] == "What should I work on?"
    )
    assert "2026" not in model.system[0]

    # The next turn replays the whole first turn unchanged, then the new question.
    await ask(client, conv, "And what did I ask?")
    replay = model.calls[2]
    assert [m["role"] for m in replay] == ["user", "assistant", "user", "assistant", "user"]
    assert replay[1]["content"] == model.calls[1][1]["content"]
    assert replay[2]["content"] == sent[2]["content"]

    detail = (await client.get(f"/assistant/conversations/{conv}")).json()
    assert detail["title"] == "What should I work on?"
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]
    assert detail["links"]["G1"]["kind"] == "goal" and detail["links"]["G1"]["id"] == goal["id"]
    runs = (await db.scalars(sa.select(AiRun).where(AiRun.kind == "assistant_turn"))).all()
    assert len(runs) == 2 and runs[0].input_tokens == 200 and runs[0].output["tools"]


async def test_knowledge_hits_become_citation_links(
    client: AsyncClient, make: Make, scripted: Callable[..., Scripted]
) -> None:
    note = await make("notes", title="Kafka basics", body="Partitions give ordering per key.")
    model = scripted(
        [use("search_knowledge", {"query": "kafka partitions"})],
        lambda msgs: [text("Ordering holds per partition [N1].")],
    )
    conv = await new_conv(make)
    events = await ask(client, conv, "What do my notes say about Kafka?")
    hit = json.loads(results(model.calls[1])[0]["content"])["results"][0]
    assert hit["key"] == "N1" and hit["kind"] == "note" and "Partitions" in hit["passage"]
    links = events[-1]["links"]
    assert links["N1"] == {"kind": "note", "id": note["id"], "title": "Kafka basics", "day": None}


async def test_bad_input_and_unknown_keys_come_back_as_errors(
    client: AsyncClient, make: Make, scripted: Callable[..., Scripted]
) -> None:
    model = scripted(
        [
            use("search_tasks", {"goal": "G9"}),
            use("get_calendar", {"start": "2026-11-01", "end": "2026-12-30"}),
            use("search_tasks", {"limit": "lots", "extra": 1}),
            use("delete_everything", {}),
        ],
        [text("Sorry.")],
    )
    conv = await new_conv(make)
    events = await ask(client, conv, "x")
    res = results(model.calls[1])
    assert all(r["is_error"] for r in res)
    assert "Unknown goal key 'G9'" in res[0]["content"]
    assert "at most 14 days" in res[1]["content"]
    assert "Invalid input" in res[2]["content"]
    assert "Unknown tool" in res[3]["content"]
    assert events[-1]["type"] == "done"


async def test_read_tools_run_against_real_services(
    client: AsyncClient,
    make: Make,
    scripted: Callable[..., Scripted],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every read tool runs without error on a fresh account."""
    monkeypatch.setenv("ASSISTANT_MAX_TOOL_CALLS", "12")
    get_settings.cache_clear()
    calls = [
        use("get_briefing", {}),
        use("get_calendar", {"start": date.today().isoformat(), "end": date.today().isoformat()}),
        use("learning_progress", {"weeks": 4}),
        use("project_summary", {}),
        use("focus_trends", {"weeks": 4}),
        use("habit_stats", {}),
        use("fitness_summary", {}),
        use("finance_summary", {}),
    ]
    model = scripted(
        calls,
        [use("what_if", {"days": 7, "extra_work": [{"label": "Swim", "minutes_per_week": 120}]})],
        [text("ok")],
    )
    conv = await new_conv(make)
    events = await ask(client, conv, "Overview please")
    for r in results(model.calls[1]) + results(model.calls[2]):
        assert not r.get("is_error"), r["content"]
        json.loads(r["content"])
    assert events[-1]["reply"]["status"] == "ok"


async def test_tool_call_limit(
    client: AsyncClient, make: Make, scripted: Callable[..., Scripted]
) -> None:
    model = scripted([use("list_goals", {}), use("habit_stats", {}), use("project_summary", {})])
    conv = await new_conv(make)
    events = await ask(client, conv, "Loop forever")
    limit = get_settings().assistant_max_tool_calls
    tool_events = [e for e in events if e["type"] == "tool"]
    assert len(tool_events) == limit
    done = events[-1]["reply"]
    assert done["status"] == "limited" and len(done["tool_calls"]) == limit
    # 3 + 3 + 2 calls ran; the ninth was refused and the model told to answer. It asked
    # again, every call was refused, and the turn stopped.
    assert len(model.calls) == 4
    third = results(model.calls[3])
    assert [bool(r.get("is_error")) for r in third] == [False, False, True]
    # The limited turn still replays: every tool_use has its result.
    model.steps = [[text("fine")]]
    await ask(client, conv, "next")
    replay = model.calls[-1]
    assert replay[-2]["role"] == "user" and replay[-1]["role"] == "user"
    assert all("Limit reached" in r["content"] for r in results(replay[:-1]))


async def test_refusal_and_timeout_are_kept_but_not_replayed(
    client: AsyncClient,
    make: Make,
    db: AsyncSession,
    scripted: Callable[..., Scripted],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = scripted([text("")], stop="refusal")
    conv = await new_conv(make)
    events = await ask(client, conv, "Something odd")
    assert events[-1]["type"] == "error" and "declined" in events[-1]["message"]
    assert events[-1]["reply"]["status"] == "error"

    monkeypatch.setenv("ASSISTANT_TIMEOUT_SECONDS", "0.05")
    get_settings.cache_clear()
    model.stop, model.delay = None, 0.5
    events = await ask(client, conv, "Slow one")
    assert events[-1]["type"] == "error" and "too long" in events[-1]["message"]
    monkeypatch.delenv("ASSISTANT_TIMEOUT_SECONDS")
    get_settings.cache_clear()

    model.delay = 0
    model.steps = [[text("Hello")]]
    await ask(client, conv, "Third")
    # Only the new question: both failed turns are left out of the history.
    assert [m["role"] for m in model.calls[-1]] == ["user"]
    rows = (
        await db.scalars(sa.select(Message).where(Message.conversation_id == uuid.UUID(conv)))
    ).all()
    assert len(rows) == 6


async def test_not_configured(
    client: AsyncClient, make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    get_settings.cache_clear()
    assert (await client.get("/assistant/status")).json()["configured"] is False
    conv = await new_conv(make)
    [body] = await ask(client, conv, "hi", status=503)
    assert body["code"] == "ai_not_configured"


async def test_conversations_crud_and_privacy(
    client: AsyncClient, other: AsyncClient, make: Make, scripted: Callable[..., Scripted]
) -> None:
    scripted([text("hi")])
    a = await new_conv(make)
    b = (await make("assistant/conversations", title="Planning"))["id"]
    r = await client.patch(f"/assistant/conversations/{a}", json={"pinned": True, "title": "Mine"})
    assert r.status_code == 200 and r.json()["pinned"] is True
    listed = (await client.get("/assistant/conversations")).json()
    assert [c["id"] for c in listed] == [a, b]

    await client.patch(f"/assistant/conversations/{b}", json={"archived": True})
    assert [c["id"] for c in (await client.get("/assistant/conversations")).json()] == [a]
    [body] = await ask(client, b, "hello?", status=409)
    assert body["code"] == "conversation_archived"

    for call in (
        other.get(f"/assistant/conversations/{a}"),
        other.patch(f"/assistant/conversations/{a}", json={"title": "x"}),
        other.delete(f"/assistant/conversations/{a}"),
        other.post(f"/assistant/conversations/{a}/messages", json={"text": "hi"}),
    ):
        r = await call
        assert r.status_code == 404 and r.json()["code"] == "conversation_not_found"
    assert (await other.get("/assistant/conversations")).json() == []

    r = await client.post(f"/assistant/conversations/{a}/messages", json={"text": "  "})
    assert r.status_code == 422
    assert (await client.delete(f"/assistant/conversations/{a}")).status_code == 204
    assert (await client.get(f"/assistant/conversations/{a}")).status_code == 404


# --- the Claude adapter, against a stubbed SDK stream --------------------------------------


class _Block:
    def __init__(self, d: dict[str, Any]) -> None:
        self.d = d

    def to_dict(self) -> dict[str, Any]:
        return self.d


class _Usage:
    input_tokens = 50
    cache_creation_input_tokens = 10
    cache_read_input_tokens = 900
    output_tokens = 30


class _Final:
    content = [_Block({"type": "thinking", "thinking": "", "signature": "sig"}), _Block(text("Hi"))]
    stop_reason = "end_turn"
    model = "claude-opus-5-5"
    usage = _Usage()
    _request_id = "req_x"


class _Event:
    def __init__(self, type_: str, text_: str = "") -> None:
        self.type, self.text = type_, text_


class _Stream:
    def __init__(self, error: Exception | None) -> None:
        self.error = error

    async def __aenter__(self) -> "_Stream":
        if self.error:
            raise self.error
        return self

    async def __aexit__(self, *exc: Any) -> None:
        return None

    def __aiter__(self) -> AsyncIterator[_Event]:
        async def gen() -> AsyncIterator[_Event]:
            for e in (_Event("thinking"), _Event("text", "Hi")):
                yield e

        return gen()

    async def get_final_message(self) -> _Final:
        return _Final()


async def test_claude_adapter_request_shape_and_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    import anthropic
    import httpx

    sent: dict[str, Any] = {}
    error: list[Exception | None] = [None]
    c = model_mod.ClaudeAssistant("sk-test", "claude-opus-5-5", 30, 16000)

    def stream(**kwargs: Any) -> _Stream:
        sent.update(kwargs)
        return _Stream(error[0])

    monkeypatch.setattr(c._client.beta.messages, "stream", stream)
    out = [
        x
        async for x in c.stream(
            system="SYS", tools=tools.schemas(), messages=[{"role": "user", "content": "q"}]
        )
    ]
    assert out[0] == "Hi" and isinstance(out[1], Step)
    step = out[1]
    assert step.content[0] == {"type": "thinking", "thinking": "", "signature": "sig"}
    assert step.input_tokens == 60 and step.cache_read_tokens == 900 and step.request_id == "req_x"
    assert sent["model"] == "claude-opus-5-5" and sent["max_tokens"] == 16000
    assert sent["thinking"] == {"type": "adaptive"}
    assert sent["output_config"] == {"effort": "medium"}
    assert sent["system"] == [
        {"type": "text", "text": "SYS", "cache_control": {"type": "ephemeral"}}
    ]
    assert sent["cache_control"] == {"type": "ephemeral"}
    assert sent["fallbacks"] == "default" and sent["betas"] == ["server-side-fallback-2026-07-01"]
    assert "tool_choice" not in sent and all(t["strict"] for t in sent["tools"])

    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    for exc, code in (
        (
            anthropic.AuthenticationError(
                "bad", response=httpx.Response(401, request=req), body=None
            ),
            "ai_auth_failed",
        ),
        (
            anthropic.RateLimitError("slow", response=httpx.Response(429, request=req), body=None),
            "ai_rate_limited",
        ),
        (anthropic.APIConnectionError(request=req), "ai_unavailable"),
    ):
        error[0] = exc
        with pytest.raises(Exception) as caught:
            _ = [x async for x in c.stream(system="S", tools=[], messages=[])]
        assert getattr(caught.value, "code", None) == code


async def test_scripted_assistant_for_e2e(
    client: AsyncClient, make: Make, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    script = tmp_path / "script.json"
    script.write_text(
        json.dumps(
            [
                {
                    "match": "passport",
                    "steps": [
                        [use("create_task", {"title": "Renew passport"})],
                        [text("Ready to approve.")],
                    ],
                },
                {"match": ".", "steps": [[text("Hello.")]]},
            ]
        )
    )
    monkeypatch.setenv("ASSISTANT_SCRIPT", str(script))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    get_settings.cache_clear()
    assert (await client.get("/assistant/status")).json()["configured"] is True
    conv = await new_conv(make)
    events = await ask(client, conv, "Remind me about my passport")
    assert next(e for e in events if e["type"] == "action")["action"]["kind"] == "create_task"
    assert events[-1]["reply"]["text"] == "Ready to approve."
    events = await ask(client, conv, "hi")
    assert events[-1]["reply"]["text"] == "Hello."

    monkeypatch.setenv("ENV", "production")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError):
        model_mod.get_model()
