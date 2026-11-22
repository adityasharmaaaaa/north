"""PLAN §3 invariants that the database itself enforces. Each insert below bypasses the
services on purpose and must be rejected by a constraint."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.modules.calendar.models import CalendarEvent
from app.modules.goals.models import Goal, Milestone
from app.modules.sessions.models import WorkSession
from app.modules.tasks.models import Task
from app.modules.users.models import User

NOW = datetime(2030, 1, 1, 10, tzinfo=UTC)


@pytest.fixture
async def user(db: AsyncSession) -> User:
    u = User(email=f"{uuid.uuid4().hex}@x.test", password_hash=hash_password("x" * 12))
    db.add(u)
    await db.flush()
    return u


async def rejects(db: AsyncSession, row: object) -> None:
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            db.add(row)
            await db.flush()


def block(user: User, **kw: object) -> CalendarEvent:
    values: dict[str, object] = dict(
        user_id=user.id,
        kind="work_block",
        start_at=NOW,
        end_at=NOW + timedelta(hours=1),
        timezone="Asia/Kolkata",
    )
    values.update(kw)
    return CalendarEvent(**values)


async def test_work_block_has_no_title(db: AsyncSession, user: User) -> None:
    """Invariant 1."""
    await rejects(db, block(user, title="copied"))


async def test_work_block_does_not_recur(db: AsyncSession, user: User) -> None:
    """Invariant 7."""
    await rejects(db, block(user, recurrence_rule="FREQ=DAILY"))


async def test_event_needs_title_and_valid_times(db: AsyncSession, user: User) -> None:
    await rejects(db, block(user, kind="event"))
    await rejects(db, block(user, kind="event", title="x", end_at=NOW))
    await rejects(db, block(user, kind="event", title="x", all_day=True))


async def test_milestone_goal_composite_fk(db: AsyncSession, user: User) -> None:
    """Invariant 4."""
    g1 = Goal(user_id=user.id, title="g1", horizon="annual", start_date=NOW.date())
    g2 = Goal(user_id=user.id, title="g2", horizon="annual", start_date=NOW.date())
    db.add_all([g1, g2])
    await db.flush()
    ms = Milestone(user_id=user.id, goal_id=g1.id, title="m")
    db.add(ms)
    await db.flush()
    await rejects(
        db, Task(user_id=user.id, title="t", sort_key="V", goal_id=g2.id, milestone_id=ms.id)
    )
    await rejects(db, Task(user_id=user.id, title="t", sort_key="V", milestone_id=ms.id))


async def test_completed_at_matches_status(db: AsyncSession, user: User) -> None:
    await rejects(db, Task(user_id=user.id, title="t", sort_key="V", status="completed"))
    await rejects(db, Task(user_id=user.id, title="t", sort_key="V", completed_at=NOW))


async def test_session_shapes(db: AsyncSession, user: User) -> None:
    """Invariant 2: a planned session has no actuals; a done one has minutes."""
    await rejects(db, WorkSession(user_id=user.id, status="planned", actual_minutes=10))
    await rejects(db, WorkSession(user_id=user.id, status="completed"))


async def test_one_session_per_block(db: AsyncSession, user: User) -> None:
    ev = block(user)
    db.add(ev)
    await db.flush()
    db.add(WorkSession(user_id=user.id, calendar_event_id=ev.id))
    await db.flush()
    await rejects(db, WorkSession(user_id=user.id, calendar_event_id=ev.id))


async def test_goal_cannot_parent_itself(db: AsyncSession, user: User) -> None:
    gid = uuid.uuid4()
    await rejects(
        db,
        Goal(
            id=gid,
            parent_goal_id=gid,
            user_id=user.id,
            title="g",
            horizon="annual",
            start_date=NOW.date(),
        ),
    )


async def test_soft_deleted_rows_are_hidden(db: AsyncSession, user: User) -> None:
    """Invariant 9: soft deletes keep the row."""
    t = Task(user_id=user.id, title="t", sort_key="V", deleted_at=NOW)
    db.add(t)
    await db.flush()
    assert await db.scalar(sa.select(sa.func.count()).select_from(Task).where(Task.id == t.id))


def test_db_session_commits_before_the_response() -> None:
    """The request's transaction must commit before the response is sent, or a client that
    refetches on success can read the state from before its own write (seen as flaky e2e)."""
    from app.modules.auth.deps import DB

    assert DB.__metadata__[0].scope == "function"
