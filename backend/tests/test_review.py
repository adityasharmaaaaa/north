"""P3.3: spaced repetition. FSRS card scheduling (pure, fixed clocks), the topic revision
ladder, Revise tasks, "due today" and weak concepts, and AI-drafted cards."""

from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.time import local_today
from app.modules.goalpilot import cards as card_drafts
from app.modules.goalpilot import provider
from app.modules.goalpilot.models import AiRun
from app.modules.goalpilot.schemas import LlmCards
from app.modules.learning import review, srs
from app.modules.learning.models import CardReview, CardState, TopicRevision
from app.modules.tasks.models import Task
from app.modules.users.models import User

Make = Callable[..., Any]
NOW = datetime(2026, 11, 22, 4, 30, tzinfo=UTC)  # 10:00 in Asia/Kolkata
TZ = "Asia/Kolkata"


def _today() -> date:
    return local_today(TZ)


async def _post(client: AsyncClient, path: str, expected: int = 200, **body: Any) -> Any:
    r = await client.post(path, json=body)
    assert r.status_code == expected, r.text
    return r.json() if r.content else None


async def _patch(client: AsyncClient, path: str, expected: int = 200, **body: Any) -> Any:
    r = await client.patch(path, json=body)
    assert r.status_code == expected, r.text
    return r.json()


async def _get(client: AsyncClient, path: str, expected: int = 200) -> Any:
    r = await client.get(path)
    assert r.status_code == expected, r.text
    return r.json()


async def _topic(make: Make, title: str = "Bayes' theorem", **body: Any) -> dict[str, Any]:
    subject = await make("subjects", name=f"Probability · {title}")
    return await make(f"subjects/{subject['id']}/topics", title=title, **body)  # type: ignore[no-any-return]


async def _revise_tasks(client: AsyncClient) -> list[dict[str, Any]]:
    page = await _get(client, "tasks?limit=100")
    items = page["items"] if isinstance(page, dict) else page
    return [t for t in items if t["title"].startswith("Revise: ")]


# --- FSRS wrapper (pure, fixed clocks) -------------------------------------------------


def test_new_card_follows_learning_steps_and_is_deterministic() -> None:
    m = srs.new_card(NOW)
    again = srs.review(m, 1, NOW, 0.9)
    good = srs.review(m, 3, NOW, 0.9)
    easy = srs.review(m, 4, NOW, 0.9)
    assert again.due - NOW == timedelta(minutes=1)
    assert good.due - NOW == timedelta(minutes=10)
    assert good.state == CardState.learning
    assert easy.state == CardState.review
    assert easy.due - NOW >= timedelta(days=1)
    assert srs.review(m, 4, NOW, 0.9) == easy  # no fuzzing: same input, same output
    assert (again.reps, again.lapses, again.last_review_at) == (1, 0, NOW)


def test_lapse_counts_only_forgetting_a_graduated_card() -> None:
    graduated = srs.review(srs.new_card(NOW), 4, NOW, 0.9)
    later = graduated.due
    lapsed = srs.review(graduated, 1, later, 0.9)
    assert lapsed.state == CardState.relearning
    assert lapsed.lapses == 1
    assert srs.review(srs.new_card(NOW), 1, NOW, 0.9).lapses == 0


def test_higher_retention_means_shorter_intervals() -> None:
    graduated = srs.review(srs.new_card(NOW), 3, NOW, 0.9)
    graduated = srs.review(graduated, 3, graduated.due, 0.9)
    at = graduated.due
    loose = srs.review(graduated, 3, at, 0.8).due
    strict = srs.review(graduated, 3, at, 0.95).due
    assert strict < loose


def test_preview_matches_review() -> None:
    m = srs.review(srs.new_card(NOW), 4, NOW, 0.9)
    at = m.due + timedelta(days=2)
    preview = srs.preview(m, at, 0.9)
    assert preview == {r: srs.review(m, r, at, 0.9).due for r in srs.RATINGS}
    assert preview[1] < preview[2] <= preview[3] < preview[4]


@pytest.mark.parametrize(
    ("step", "recall", "expected"),
    [(0, 1, 0), (2, 1, 1), (2, 2, 1), (2, 3, 2), (2, 4, 3), (2, 5, 4), (4, 5, 5), (5, 4, 5)],
)
def test_ladder_moves_by_recall(step: int, recall: int, expected: int) -> None:
    assert srs.next_step(step, recall, 6) == expected


def test_rung_clamps_to_a_shrunk_ladder() -> None:
    assert srs.rung([1, 3, 7], 5) == (2, 7)
    assert srs.rung([1, 3, 7], 0) == (0, 1)
    with pytest.raises(ValueError, match="recall"):
        srs.next_step(0, 6, 6)


# --- cards -----------------------------------------------------------------------------


async def test_card_crud_and_topic_detail(
    client: AsyncClient, make: Make, other: AsyncClient
) -> None:
    topic = await _topic(make)
    card = await make(f"topics/{topic['id']}/cards", prompt=" P(A|B)? ", answer="P(B|A)P(A)/P(B)")
    assert card["prompt"] == "P(A|B)?"
    assert (card["state"], card["reps"], card["source"]) == ("learning", 0, "user")

    detail = await _get(client, f"topics/{topic['id']}")
    assert [c["id"] for c in detail["cards"]] == [card["id"]]

    edited = await _patch(client, f"cards/{card['id']}", answer="Bayes")
    assert edited["answer"] == "Bayes"
    await _patch(other, f"cards/{card['id']}", 404, answer="x")
    await _post(other, f"topics/{topic['id']}/cards", 404, prompt="x", answer="y")

    batch = await _post(
        client,
        f"topics/{topic['id']}/cards/batch",
        201,
        cards=[{"prompt": "a", "answer": "b"}, {"prompt": "c", "answer": "d"}],
        source="ai",
    )
    assert [c["source"] for c in batch] == ["ai", "ai"]

    r = await client.delete(f"cards/{card['id']}")
    assert r.status_code == 204
    assert len((await _get(client, f"topics/{topic['id']}"))["cards"]) == 2


async def test_review_queue_and_rating(client: AsyncClient, make: Make, db: AsyncSession) -> None:
    topic = await _topic(make)
    card = await make(f"topics/{topic['id']}/cards", prompt="q", answer="a")

    q = await _get(client, "learning/review/queue")
    assert [c["id"] for c in q["cards"]] == [card["id"]]
    queued = q["cards"][0]
    assert queued["topic"]["title"] == "Bayes' theorem"
    assert set(queued["next_due"]) == {"again", "hard", "good", "easy"}

    again = await _post(client, f"cards/{card['id']}/review", rating=1)
    assert datetime.fromisoformat(again["due"]) < datetime.fromisoformat(q["until"])
    assert again["reps"] == 1

    easy = await _post(client, f"cards/{card['id']}/review", rating=4)
    assert datetime.fromisoformat(easy["due"]) > datetime.fromisoformat(q["until"])
    assert (await _get(client, "learning/review/queue"))["cards"] == []
    # Scoped to a topic
    assert (await _get(client, f"learning/review/queue?topic_id={topic['id']}"))["cards"] == []

    logged = (await db.scalars(sa.select(CardReview).order_by(CardReview.reviewed_at))).all()
    assert [r.rating for r in logged] == [1, 4]
    assert logged[0].elapsed_days is None and logged[1].elapsed_days is not None

    await _post(client, f"cards/{card['id']}/review", 422, rating=5)


# --- topic revisions -------------------------------------------------------------------


async def test_completing_a_topic_opens_revision_one_with_a_task(
    client: AsyncClient, make: Make
) -> None:
    topic = await _topic(make)
    await _patch(client, f"topics/{topic['id']}", status="completed")

    detail = await _get(client, f"topics/{topic['id']}")
    [rev] = detail["revisions"]
    assert (rev["step"], rev["interval_days"], rev["done_at"]) == (0, 1, None)
    assert rev["due_on"] == (_today() + timedelta(days=1)).isoformat()

    [task] = await _revise_tasks(client)
    assert task["title"] == "Revise: Bayes' theorem"
    assert task["topic_id"] == topic["id"]
    assert task["revision_id"] == rev["id"]
    assert task["due_all_day"] is True
    [linked] = (await _get(client, f"topics/{topic['id']}"))["revisions"]
    assert linked["task_id"] == task["id"]

    # Completing it again (no status change) does not open a second revision.
    await _patch(client, f"topics/{topic['id']}", status="completed")
    assert len((await _get(client, f"topics/{topic['id']}"))["revisions"]) == 1


async def test_rating_recall_moves_up_the_ladder_and_completes_the_task(
    client: AsyncClient, make: Make
) -> None:
    topic = await _topic(make, status="completed")
    [rev] = (await _get(client, f"topics/{topic['id']}"))["revisions"]

    nxt = await _post(client, f"revisions/{rev['id']}/complete", recall=4)
    assert (nxt["step"], nxt["interval_days"]) == (1, 3)
    assert nxt["due_on"] == (_today() + timedelta(days=3)).isoformat()

    task = await _get(client, f"tasks/{rev['task_id']}")
    assert task["status"] == "completed"
    assert task["revision_id"] is None
    # Due in 3 days: inside the lookahead, so its Revise task exists already.
    open_tasks = [t for t in await _revise_tasks(client) if t["status"] != "completed"]
    assert [t["revision_id"] for t in open_tasks] == [nxt["id"]]

    await _post(client, f"revisions/{rev['id']}/complete", 422, recall=3)
    await _post(client, f"revisions/{nxt['id']}/complete", 422, recall=6)

    # Recall 5 skips a rung: step 1 -> 3 (14 days), beyond the lookahead: no task yet.
    far = await _post(client, f"revisions/{nxt['id']}/complete", recall=5)
    assert (far["step"], far["interval_days"], far["task_id"]) == (3, 14, None)


async def test_completing_the_task_directly_counts_as_recall_three(
    client: AsyncClient, make: Make
) -> None:
    topic = await _topic(make, status="completed")
    [rev] = (await _get(client, f"topics/{topic['id']}"))["revisions"]
    await _patch(client, f"tasks/{rev['task_id']}", status="completed")

    revs = (await _get(client, f"topics/{topic['id']}"))["revisions"]
    open_rev, done = revs
    assert done["recall"] == 3 and done["done_at"] is not None
    assert (open_rev["step"], open_rev["interval_days"], open_rev["done_at"]) == (0, 1, None)


async def test_reopening_or_deleting_a_topic_drops_the_open_revision(
    client: AsyncClient, make: Make
) -> None:
    topic = await _topic(make, status="completed")
    assert len(await _revise_tasks(client)) == 1
    await _patch(client, f"topics/{topic['id']}", status="learning")
    assert (await _get(client, f"topics/{topic['id']}"))["revisions"] == []
    assert await _revise_tasks(client) == []

    other_topic = await _topic(make, title="Markov chains", status="completed")
    r = await client.delete(f"topics/{other_topic['id']}")
    assert r.status_code == 204
    assert await _revise_tasks(client) == []


async def test_deleted_revise_task_is_recreated(client: AsyncClient, make: Make) -> None:
    topic = await _topic(make, status="completed")
    [task] = await _revise_tasks(client)
    r = await client.delete(f"tasks/{task['id']}")
    assert r.status_code == 204
    assert await _revise_tasks(client) == []

    await _get(client, "learning/review")  # reading the summary makes sure tasks exist
    [again] = await _revise_tasks(client)
    assert again["id"] != task["id"] and again["topic_id"] == topic["id"]


async def test_ensure_revision_tasks_is_idempotent_and_respects_lookahead(
    client: AsyncClient, make: Make, db: AsyncSession
) -> None:
    topic = await _topic(make, status="completed")
    [rev] = (await _get(client, f"topics/{topic['id']}"))["revisions"]
    far = await _post(client, f"revisions/{rev['id']}/complete", recall=5)  # 7 days out
    assert far["task_id"] is None

    user = await db.scalar(sa.select(User))
    assert user is not None
    today = _today()
    assert await review.ensure_revision_tasks(db, user, today) == 0
    assert await review.ensure_revision_tasks(db, user, today + timedelta(days=4)) == 1
    assert await review.ensure_revision_tasks(db, user, today + timedelta(days=4)) == 0


async def test_custom_ladder_and_settings_validation(client: AsyncClient, make: Make) -> None:
    s = await _get(client, "me/settings")
    assert s["revision_intervals"] == [1, 3, 7, 14, 30, 60]
    assert s["desired_retention"] == 0.9
    await _patch(client, "me/settings", 422, revision_intervals=[3, 3])
    await _patch(client, "me/settings", 422, revision_intervals=[0, 3])
    await _patch(client, "me/settings", 422, desired_retention=0.99)
    await _patch(client, "me/settings", revision_intervals=[2, 5], desired_retention=0.85)

    topic = await _topic(make, status="completed")
    [rev] = (await _get(client, f"topics/{topic['id']}"))["revisions"]
    assert rev["interval_days"] == 2
    top = await _post(client, f"revisions/{rev['id']}/complete", recall=5)
    assert (top["step"], top["interval_days"]) == (1, 5)  # clamped to the top rung


# --- due today and weak concepts -------------------------------------------------------


async def test_summary_splits_due_and_upcoming_and_finds_weak_topics(
    client: AsyncClient, make: Make, db: AsyncSession
) -> None:
    bayes = await _topic(make, status="completed")
    [rev] = (await _get(client, f"topics/{bayes['id']}"))["revisions"]
    s = await _get(client, "learning/review")
    assert s["revisions_due"] == []
    assert [r["id"] for r in s["revisions_upcoming"]] == [rev["id"]]

    # Pretend it fell due yesterday.
    await db.execute(
        sa.update(TopicRevision)
        .where(TopicRevision.id == rev["id"])
        .values(due_on=_today() - timedelta(days=1))
    )
    s = await _get(client, "learning/review")
    assert [r["id"] for r in s["revisions_due"]] == [rev["id"]]

    # Low recall makes the topic weak.
    await _post(client, f"revisions/{rev['id']}/complete", recall=2)
    # So does forgetting many card reviews in another topic.
    subject_id = bayes["subject_id"]
    markov = await make(f"subjects/{subject_id}/topics", title="Markov chains")
    card = await make(f"topics/{markov['id']}/cards", prompt="q", answer="a")
    for rating in (1, 1, 3, 3):
        await _post(client, f"cards/{card['id']}/review", rating=rating)
    card2 = await make(f"topics/{markov['id']}/cards", prompt="q2", answer="a2")

    s = await _get(client, "learning/review")
    weak = {w["topic"]["title"]: w["reason"] for w in s["weak_topics"]}
    assert weak == {
        "Bayes' theorem": "last revision recall 2/5",
        "Markov chains": "2 of 4 recent card reviews forgotten",
    }
    assert s["weak_topics"][0]["topic"]["title"] == "Bayes' theorem"  # recall outranks cards
    assert s["cards_due"] == 1  # card2 is new, so due now; card 1 was rated Good
    assert card2["id"]


async def test_dashboard_has_review_widget(client: AsyncClient, make: Make) -> None:
    topic = await _topic(make)
    await make(f"topics/{topic['id']}/cards", prompt="q", answer="a")
    today = await _get(client, "dashboard/today")
    assert today["review"]["cards_due"] == 1
    assert "review" in [w["id"] for w in today["layout"]["widgets"]]


# --- AI-drafted cards ------------------------------------------------------------------


class FakeCardWriter:
    name = "fake"
    model = "fake-model"

    def __init__(self, cards: list[dict[str, str]], error: AppError | None = None) -> None:
        self.cards, self.error = cards, error
        self.calls: list[tuple[str, str]] = []

    async def draft_cards(self, system: str, prompt: str) -> provider.CardsCompletion:
        self.calls.append((system, prompt))
        if self.error:
            raise self.error
        return provider.CardsCompletion(
            LlmCards.model_validate({"cards": self.cards}), "fake", "fake-model", 900, 300, 4, "r"
        )


@pytest.fixture(autouse=True)
def _no_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    yield
    provider.set_card_writer(None)


def test_normalize_drafts_dedupes_and_caps() -> None:
    raw = LlmCards.model_validate(
        {
            "cards": [
                {"prompt": "  What is  Bayes? ", "answer": " A rule "},
                {"prompt": "what is bayes?", "answer": "dup"},
                {"prompt": "Existing one", "answer": "x"},
                {"prompt": " ", "answer": "empty prompt"},
                {"prompt": "Why priors?", "answer": "They encode belief"},
                {"prompt": "Third", "answer": "over the cap"},
            ]
        }
    )
    out = card_drafts.normalize(raw, ["existing ONE"], 2)
    assert [(c.prompt, c.answer) for c in out] == [
        ("What is  Bayes?", "A rule"),
        ("Why priors?", "They encode belief"),
    ]


async def test_draft_cards_from_notes(client: AsyncClient, make: Make, db: AsyncSession) -> None:
    topic = await _topic(make, notes="Bayes: P(A|B) = P(B|A)P(A)/P(B).")
    await make(f"topics/{topic['id']}/cards", prompt="State Bayes' rule", answer="…")
    writer = FakeCardWriter(
        [
            {"prompt": "State Bayes' rule", "answer": "dup of an existing card"},
            {"prompt": "What does P(A) represent?", "answer": "The prior"},
        ]
    )
    provider.set_card_writer(writer)

    out = await _post(client, "goalpilot/cards", topic_id=topic["id"], count=5)
    assert [c["prompt"] for c in out["cards"]] == ["What does P(A) represent?"]
    [(system, prompt)] = writer.calls
    assert "flashcards" in system
    assert "P(A|B)" in prompt and "State Bayes' rule" in prompt
    run = await db.get(AiRun, out["ai_run_id"])
    assert run is not None and run.kind == "card_drafts"
    # Nothing saved until approved.
    assert len((await _get(client, f"topics/{topic['id']}"))["cards"]) == 1

    saved = await _post(
        client,
        f"topics/{topic['id']}/cards/batch",
        201,
        cards=out["cards"],
        source="ai",
        ai_run_id=out["ai_run_id"],
    )
    assert saved[0]["source"] == "ai"


async def test_draft_cards_needs_notes_and_a_key(client: AsyncClient, make: Make) -> None:
    topic = await _topic(make)
    r = await client.post("goalpilot/cards", json={"topic_id": topic["id"]})
    assert r.status_code == 503 and r.json()["code"] == "ai_not_configured"

    provider.set_card_writer(FakeCardWriter([]))
    r = await client.post("goalpilot/cards", json={"topic_id": topic["id"]})
    assert r.status_code == 422 and r.json()["code"] == "topic_has_no_notes"

    await _patch(client, f"topics/{topic['id']}", notes="Some notes")
    r = await client.post("goalpilot/cards", json={"topic_id": topic["id"]})
    assert r.status_code == 422 and r.json()["code"] == "ai_no_cards"


async def test_revise_tasks_have_no_revision_after_task_deleted_from_db(
    client: AsyncClient, make: Make, db: AsyncSession
) -> None:
    """The ON DELETE SET NULL path (hard delete) also leads to a fresh task."""
    topic = await _topic(make, status="completed")
    [task] = await _revise_tasks(client)
    await db.execute(sa.delete(Task).where(Task.id == task["id"]))
    await _get(client, "learning/review")
    [fresh] = await _revise_tasks(client)
    assert fresh["topic_id"] == topic["id"]
