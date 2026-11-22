"""P5.1: daily briefing and weekly/monthly reviews. Periods in the user's week and month,
priority ranking, planned vs kept blocks, habit adherence over a past week, the keyed
context and normalisation of the AI narrative, the API without and with a (fake) model,
upserted narratives, the audit trail and ownership."""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.time import local_today
from app.modules.activity.models import ActivityLog
from app.modules.goalpilot import provider
from app.modules.goalpilot.models import AiRun
from app.modules.goalpilot.schemas import LlmBrief
from app.modules.habits import stats
from app.modules.habits.models import HabitSchedule
from app.modules.insights import facts as F
from app.modules.insights import narrative
from app.modules.insights.models import Briefing, BriefingKind
from app.modules.insights.schemas import FactGoal, PeriodFacts
from app.modules.sessions.schemas import SessionOut
from app.modules.tasks.schemas import TaskOut, TaskRef
from app.shared.enums import Priority, SessionStatus, TaskStatus

Make = Callable[..., Any]
TZ = "Asia/Kolkata"


def _today() -> date:
    return local_today(TZ)


# --- periods -----------------------------------------------------------------------------


def test_period_bounds_follow_week_start_and_calendar_month() -> None:
    wed = date(2026, 11, 18)
    assert F.period_bounds(BriefingKind.weekly, wed, 0) == (date(2026, 11, 16), date(2026, 11, 22))
    # Weeks starting on Sunday.
    assert F.period_bounds(BriefingKind.weekly, wed, 6) == (date(2026, 11, 15), date(2026, 11, 21))
    assert F.period_bounds(BriefingKind.monthly, wed, 0) == (date(2026, 11, 1), date(2026, 11, 30))
    assert F.period_bounds(BriefingKind.monthly, date(2024, 2, 10), 0) == (
        date(2024, 2, 1),
        date(2024, 2, 29),
    )


def test_default_period_is_last_finished_one_except_on_its_last_day() -> None:
    wed, sun = date(2026, 11, 18), date(2026, 11, 22)
    assert F.default_period(BriefingKind.weekly, wed, 0) == (date(2026, 11, 9), date(2026, 11, 15))
    assert F.default_period(BriefingKind.weekly, sun, 0) == (date(2026, 11, 16), sun)
    assert F.default_period(BriefingKind.monthly, wed, 0) == (date(2026, 10, 1), date(2026, 10, 31))
    assert F.default_period(BriefingKind.monthly, date(2026, 11, 30), 0)[0] == date(2026, 11, 1)
    # January's previous month is last December.
    assert F.previous_start(BriefingKind.monthly, date(2027, 1, 1), 0) == date(2026, 12, 1)


def test_weekly_habit_adherence_over_a_past_week_counts_it_as_closed() -> None:
    rule = stats.Rule(schedule=HabitSchedule.weekly, times_per_week=3)
    mon = date(2026, 11, 16)
    counts = {mon: 1}
    sun = mon + timedelta(days=6)
    # Seen from inside that week it is still open: 1 of 1 so far.
    assert stats.adherence(rule, counts, mon, sun, 7) == 1.0
    # Seen from the next week: 1 of 3.
    assert stats.adherence(rule, counts, mon, sun, 7, now=sun + timedelta(days=3)) == 1 / 3
    daily = stats.Rule(schedule=HabitSchedule.daily)
    # The window's last day counts once it is in the past.
    assert stats.adherence(daily, counts, mon, mon + timedelta(days=1), 2) == 1.0
    assert stats.adherence(daily, counts, mon, mon + timedelta(days=1), 2, now=sun) == 0.5


# --- priorities and sessions -------------------------------------------------------------


def _task(title: str, **kw: Any) -> TaskOut:
    base: dict[str, Any] = {
        "id": uuid.uuid4(),
        "title": title,
        "status": TaskStatus.todo,
        "priority": Priority.medium,
        "due_at": None,
        "goal_id": None,
        "goal": None,
        "estimated_minutes": None,
    }
    return TaskOut.model_construct(**(base | kw))


def _due(d: date) -> datetime:
    # 23:59 IST that day, as an instant.
    return datetime(d.year, d.month, d.day, 18, 29, tzinfo=UTC)


def test_rank_priorities_orders_by_reason_then_priority() -> None:
    today = date(2026, 11, 23)
    goal = uuid.uuid4()
    picked = _task("Picked", priority=Priority.low)
    late = _task("Late", due_at=_due(today - timedelta(days=2)))
    due_low = _task("Due today low", priority=Priority.low, due_at=_due(today))
    due_high = _task("Due today high", priority=Priority.high, due_at=_due(today))
    block = _task("Scheduled", due_at=_due(today + timedelta(days=3)))
    behind = _task("Behind", due_at=_due(today + timedelta(days=4)), goal_id=goal)
    later = _task("Later", due_at=_due(today + timedelta(days=5)))
    done = _task("Done", status=TaskStatus.completed, due_at=_due(today))

    ranked = F.rank_priorities(
        today=today,
        tz_name=TZ,
        picked=[picked],
        # The picked task is also overdue: it keeps its best reason, once.
        overdue=[late, picked],
        upcoming=[later, behind, block, due_low, due_high, done],
        scheduled_task_ids={block.id},
        behind_goal_ids={goal},
    )
    assert [(p.title, p.reason) for p in ranked] == [
        ("Picked", "picked"),
        ("Late", "overdue"),
        ("Due today high", "due_today"),
        ("Due today low", "due_today"),
        ("Scheduled", "scheduled"),
    ]
    assert ranked[1].due_date == today - timedelta(days=2)
    more = F.rank_priorities(
        today=today,
        tz_name=TZ,
        picked=[],
        overdue=[],
        upcoming=[later, behind],
        scheduled_task_ids=set(),
        behind_goal_ids={goal},
    )
    assert [p.reason for p in more] == ["goal_at_risk", "due_soon"]


def _session(status: SessionStatus, minutes: int | None = None, **kw: Any) -> SessionOut:
    start = datetime(2026, 11, 18, 4, 30, tzinfo=UTC)
    base: dict[str, Any] = {
        "status": status,
        "planned_start_at": start,
        "planned_end_at": start + timedelta(minutes=60),
        "actual_minutes": minutes,
        "focus_rating": None,
        "task": None,
        "topic": None,
    }
    return SessionOut.model_construct(**(base | kw))


def test_block_stats_and_rating() -> None:
    t = TaskRef(id=uuid.uuid4(), title="Probability set", status=TaskStatus.todo)
    items = [
        _session(SessionStatus.completed, 60, focus_rating=8),
        _session(SessionStatus.partial, 30, focus_rating=5),
        _session(SessionStatus.missed, task=t),
        _session(SessionStatus.skipped, task=t),
        _session(SessionStatus.planned),
        # Ad-hoc: never planned, but its rating counts.
        _session(
            SessionStatus.completed,
            30,
            focus_rating=8,
            planned_start_at=None,
            planned_end_at=None,
        ),
    ]
    assert F.block_stats(items) == (300, 2, 2, ["Probability set"])
    # (8*60 + 5*30 + 8*30) / 120
    assert F.avg_rating(items) == 7.2


# --- narrative ---------------------------------------------------------------------------


def _goal(title: str, health: str = "off_track") -> FactGoal:
    return FactGoal(id=uuid.uuid4(), title=title, health=health, progress=0.1)


def test_context_has_no_ids_and_normalize_maps_goal_keys() -> None:
    g1, g2 = _goal("Probability"), _goal("PostgreSQL", "at_risk")
    facts = PeriodFacts.model_validate(
        {
            "kind": "weekly",
            "start": date(2026, 11, 16),
            "end": date(2026, 11, 22),
            "in_progress": False,
            **{
                k: 0
                for k in (
                    "tasks_completed",
                    "focus_minutes",
                    "focus_minutes_previous",
                    "focus_sessions",
                    "planned_minutes",
                    "blocks_kept",
                    "blocks_missed",
                    "learning_minutes",
                    "card_reviews",
                    "workouts",
                    "run_km",
                    "income_paise",
                    "expense_paise",
                    "journal_entries",
                    "overdue_count",
                )
            },
            **{
                k: []
                for k in (
                    "completed_highlights",
                    "goals_completed",
                    "milestones_completed",
                    "missed",
                    "learning_by_subject",
                    "topics_completed",
                    "habits",
                    "top_spending",
                    "overdue",
                )
            },
            "avg_focus_rating": None,
            "workout_target": None,
            "run_km_target": None,
            "avg_mood": None,
            "avg_energy": None,
            "challenges": ["x" * 1000],
            "goals": [g1, g2],
        }
    )
    context, ids = narrative.period_context(facts, TZ)
    text = narrative.user_message(context)
    assert str(g1.id) not in text and str(g2.id) not in text
    assert [g["key"] for g in context["goals"]] == ["g1", "g2"]
    assert len(context["challenges"][0]) == narrative.MAX_CHALLENGE

    brief = LlmBrief.model_validate(
        {
            "headline": "  A steady week.  ",
            "body": "- " + "y" * 5000,
            "suggestions": [
                {"text": "Two short probability blocks", "action": "goal", "goal": "G1"},
                {"text": "Unknown goal", "action": "goal", "goal": "g9"},
                {"text": " ", "action": "plan"},
                {"text": "Plan Tuesday", "action": "plan"},
                {"text": "Over the cap", "action": "journal"},
            ],
        }
    )
    now = datetime(2026, 11, 23, tzinfo=UTC)
    out = narrative.normalize(brief, ids, generated_at=now, ai_run_id=None)
    assert out.headline == "A steady week."
    assert len(out.body) == narrative.MAX_BODY and out.body.endswith("…")
    assert [(s.action, s.goal_id) for s in out.suggestions] == [
        ("goal", g1.id),
        ("none", None),
        ("plan", None),
    ]


# --- API ---------------------------------------------------------------------------------


class FakeBriefWriter:
    name = "fake"
    model = "fake-model"

    def __init__(self, brief: dict[str, Any] | None = None, error: AppError | None = None):
        self.brief = brief or {
            "headline": "Start with the overdue report.",
            "body": "- Finish **Write report** first.",
            "suggestions": [{"text": "Plan the afternoon", "action": "plan"}],
        }
        self.error = error
        self.calls: list[tuple[str, str]] = []

    async def write_brief(self, system: str, prompt: str) -> provider.BriefCompletion:
        self.calls.append((system, prompt))
        if self.error:
            raise self.error
        return provider.BriefCompletion(
            LlmBrief.model_validate(self.brief), "fake", "fake-model", 1200, 200, 5, "r"
        )


@pytest.fixture(autouse=True)
def _no_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    yield
    provider.set_brief_writer(None)


async def test_daily_briefing_without_ai(client: AsyncClient, make: Make) -> None:
    yesterday = (_today() - timedelta(days=1)).isoformat()
    await make("tasks", title="Write report", due_at=f"{yesterday}T00:00:00", due_all_day=True)
    await make("tasks", title="Someday")

    r = await client.get("insights/daily")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ai_available"] is False and body["narrative"] is None
    facts = body["facts"]
    assert facts["date"] == _today().isoformat()
    assert [(p["title"], p["reason"]) for p in facts["priorities"]] == [("Write report", "overdue")]
    assert facts["overdue_count"] == 1

    r = await client.post("insights/daily/narrative")
    assert r.status_code == 503 and r.json()["code"] == "ai_not_configured"


async def test_daily_narrative_is_written_once_per_day_and_audited(
    client: AsyncClient, make: Make, db: AsyncSession
) -> None:
    yesterday = (_today() - timedelta(days=1)).isoformat()
    await make("tasks", title="Write report", due_at=f"{yesterday}T00:00:00", due_all_day=True)
    writer = FakeBriefWriter()
    provider.set_brief_writer(writer)

    r = await client.post("insights/daily/narrative")
    assert r.status_code == 200, r.text
    n = r.json()["narrative"]
    assert n["headline"] == "Start with the overdue report."
    assert n["suggestions"] == [{"text": "Plan the afternoon", "action": "plan", "goal_id": None}]
    [(system, prompt)] = writer.calls
    assert "morning briefing" in system
    assert "Write report" in prompt and '"id"' not in prompt and "me@example.com" not in prompt

    got = (await client.get("insights/daily")).json()
    assert got["ai_available"] is True and got["narrative"]["headline"] == n["headline"]

    # Regenerating replaces it: still one row, with a new run.
    writer.brief = {"headline": "Second take.", "body": "- ok", "suggestions": []}
    r = await client.post("insights/daily/narrative")
    assert r.json()["narrative"]["headline"] == "Second take."
    rows = (await db.scalars(sa.select(Briefing))).all()
    assert len(rows) == 1 and rows[0].kind == BriefingKind.daily
    run = await db.get(AiRun, rows[0].ai_run_id)
    assert run is not None and run.kind == "daily_briefing"
    log = (
        await db.scalars(
            sa.select(ActivityLog)
            .where(ActivityLog.entity_type == "briefing")
            .order_by(ActivityLog.created_at)
        )
    ).all()
    assert [(a.action.value, a.actor.value) for a in log] == [("created", "ai"), ("updated", "ai")]


async def test_weekly_review_facts_and_narrative(
    client: AsyncClient, other: AsyncClient, make: Make
) -> None:
    today = _today().isoformat()
    task = await make("tasks", title="Ship briefings", priority="high")
    assert (
        await client.patch(f"/tasks/{task['id']}", json={"status": "completed"})
    ).status_code == 200
    focus = await make("tasks", title="Deep work")
    await make(f"tasks/{focus['id']}/sessions/log", actual_minutes=50)
    bank = await make("finance/accounts", name="HDFC", kind="bank")
    await make("finance/transactions", account_id=bank["id"], amount_paise=45_000)
    r = await client.put(
        f"/journal/{today}", json={"challenges": "Phone during focus", "mood": 4, "energy": 2}
    )
    assert r.status_code == 200

    r = await client.get("insights/review", params={"kind": "weekly", "day": today})
    assert r.status_code == 200, r.text
    body = r.json()
    f = body["facts"]
    assert f["in_progress"] is True and body["next_start"] is None
    assert f["tasks_completed"] == 1 and f["completed_highlights"] == ["Ship briefings"]
    assert f["focus_minutes"] == 50 and f["expense_paise"] == 45_000
    assert f["journal_entries"] == 1 and f["avg_mood"] == 4
    assert f["challenges"] == ["Phone during focus"]
    assert date.fromisoformat(body["previous_start"]) == date.fromisoformat(f["start"]) - timedelta(
        days=7
    )

    future = (_today() + timedelta(days=40)).isoformat()
    r = await client.get("insights/review", params={"kind": "monthly", "day": future})
    assert r.status_code == 422 and r.json()["code"] == "period_in_future"

    # Default: the latest finished month, with a link to the next one.
    m = (await client.get("insights/review", params={"kind": "monthly"})).json()
    assert m["facts"]["in_progress"] is (m["facts"]["end"] == today)
    assert m["next_start"] is not None or m["facts"]["in_progress"]

    provider.set_brief_writer(FakeBriefWriter())
    r = await client.post("insights/review/narrative", json={"kind": "weekly", "start": today})
    assert r.status_code == 200, r.text
    assert r.json()["narrative"]["headline"]
    listed = (await client.get("insights/reviews")).json()
    assert [(i["kind"], i["start"]) for i in listed] == [("weekly", f["start"])]
    assert (await client.get("insights/reviews", params={"kind": "monthly"})).json() == []
    # Another user sees none of it.
    assert (await other.get("insights/reviews")).json() == []
    o = (await other.get("insights/review", params={"kind": "weekly", "day": today})).json()
    assert o["facts"]["tasks_completed"] == 0 and o["narrative"] is None


async def test_prepare_user_writes_morning_briefing_once(
    client: AsyncClient, db: AsyncSession
) -> None:
    from app.modules.insights import service
    from app.modules.users.models import User

    user = (await db.scalars(sa.select(User))).one()
    provider.set_brief_writer(FakeBriefWriter())
    # 05:00 IST: too early.
    early = datetime.combine(_today(), datetime.min.time(), UTC) - timedelta(minutes=30)
    assert await service.prepare_user(db, user, early) == []
    morning = early + timedelta(hours=2)
    written = await service.prepare_user(db, user, morning)
    assert written[:1] == ["daily"]
    assert "daily" not in await service.prepare_user(db, user, morning + timedelta(hours=1))
