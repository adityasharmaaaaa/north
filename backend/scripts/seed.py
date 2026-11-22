"""Seed realistic demo data through the real services (so every invariant and the activity
log apply exactly as in the app).

    uv run python -m scripts.seed                 # demo@example.com / demo-password-123
    uv run python -m scripts.seed --reset         # delete that user first
    SEED_EMAIL=me@x.com SEED_PASSWORD=... uv run python -m scripts.seed
"""

import argparse
import asyncio
import os
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from app.core.db import get_sessionmaker
from app.core.security import hash_password
from app.models import load_all_models
from app.modules.calendar import service as calendar
from app.modules.calendar.schemas import EventCreate
from app.modules.finance import money
from app.modules.finance import service as finance
from app.modules.finance.models import AccountKind, TxnKind
from app.modules.finance.schemas import AccountCreate, RecurringCreate, SavingsCreate, TxnCreate
from app.modules.fitness import service as fitness
from app.modules.fitness.schemas import (
    BodyIn,
    MealCreate,
    RoutineCreate,
    RoutineItemIn,
    RunCreate,
    SetCreate,
    TargetsPatch,
    WorkoutCreate,
)
from app.modules.goals import service as goals
from app.modules.goals.schemas import GoalCreate, MilestoneCreate, MilestonePatch
from app.modules.habits import service as habits
from app.modules.habits.models import Habit, HabitLog
from app.modules.habits.schemas import HabitCreate
from app.modules.journal import service as journal
from app.modules.journal.schemas import JournalIn
from app.modules.knowledge import service as knowledge
from app.modules.notes import service as notes
from app.modules.notes.schemas import FolderIn, NoteCreate
from app.modules.sessions import service as sessions
from app.modules.sessions.schemas import LogIn, ScheduleIn, SessionPatch
from app.modules.tasks import service as tasks
from app.modules.tasks.schemas import TaskCreate, TaskPatch
from app.modules.users import service as users
from app.modules.users.schemas import AreaIn, AvailabilityWindowIn, TagIn

EMAIL = os.environ.get("SEED_EMAIL", "demo@example.com")
PASSWORD = os.environ.get("SEED_PASSWORD", "demo-password-123")
TZ = os.environ.get("SEED_TIMEZONE", "Asia/Kolkata")


def at(day: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(day, time(hh, mm), tzinfo=ZoneInfo(TZ)).astimezone(UTC)


async def seed(reset: bool) -> None:
    load_all_models()
    tasks.register_hooks()
    sessions.register_hooks()
    # Demo notes and journal entries land in the knowledge index as they are written.
    knowledge.register_hooks()
    async with get_sessionmaker()() as db:
        existing = await users.get_user_by_email(db, EMAIL)
        if existing and not reset:
            raise SystemExit(f"{EMAIL} already exists; pass --reset to recreate it.")
        if existing:
            await db.execute(sa.delete(users.User).where(users.User.id == existing.id))
            await db.flush()

        user = await users.create_user(
            db,
            email=EMAIL,
            password_hash=hash_password(PASSWORD),
            display_name="Demo",
            timezone=TZ,
        )
        today = datetime.now(ZoneInfo(TZ)).date()
        monday = today - timedelta(days=today.weekday())

        # Areas, tags, availability.
        maths = await users.create_area(db, user.id, AreaIn(name="Mathematics", color="#6366f1"))
        code = await users.create_area(db, user.id, AreaIn(name="Programming", color="#0ea5e9"))
        fit = await users.create_area(db, user.id, AreaIn(name="Fitness", color="#10b981"))
        deep = await users.create_tag(db, user.id, TagIn(name="deep"))
        quick = await users.create_tag(db, user.id, TagIn(name="quick"))
        windows = (
            [
                AvailabilityWindowIn(
                    weekday=d, start_time=time(9), end_time=time(12, 30), purpose="deep_work"
                )
                for d in range(5)
            ]
            + [
                AvailabilityWindowIn(weekday=d, start_time=time(14), end_time=time(18))
                for d in range(5)
            ]
            + [AvailabilityWindowIn(weekday=5, start_time=time(10), end_time=time(13))]
        )
        await users.replace_availability(db, user.id, windows)

        # Goals.
        career = await goals.create_goal(
            db,
            user,
            GoalCreate(
                title="Become a strong software engineer",
                horizon="annual",
                priority="high",
                area_id=code.id,
                target_date=today + timedelta(days=300),
                start_date=today - timedelta(days=60),
            ),
        )
        ship = await goals.create_goal(
            db,
            user,
            GoalCreate(
                title="Ship Command Center Phase 1",
                horizon="monthly",
                priority="high",
                parent_goal_id=career.id,
                area_id=code.id,
                completion_criteria="E2E journey passes; used daily for a week",
                start_date=today - timedelta(days=12),
                target_date=today + timedelta(days=18),
            ),
        )
        exam = await goals.create_goal(
            db,
            user,
            GoalCreate(
                title="Ace the Linear Algebra final",
                horizon="quarterly",
                priority="critical",
                area_id=maths.id,
                completion_criteria="Score 85%+ on the final",
                start_date=today - timedelta(days=30),
                target_date=today + timedelta(days=45),
            ),
        )
        await goals.create_goal(
            db,
            user,
            GoalCreate(
                title="Run 5K in under 25 minutes",
                horizon="quarterly",
                area_id=fit.id,
                progress_mode="metric",
                metric_unit="min",
                metric_start=31,
                metric_target=25,
                metric_current=28.5,
                start_date=today - timedelta(days=40),
                target_date=today + timedelta(days=50),
            ),
        )

        m_vec = await goals.create_milestone(
            db,
            user,
            exam.id,
            MilestoneCreate(
                title="Vector spaces & linear maps", target_date=today - timedelta(days=5)
            ),
        )
        m_eig = await goals.create_milestone(
            db,
            user,
            exam.id,
            MilestoneCreate(
                title="Eigenvalues & diagonalisation", target_date=today + timedelta(days=15)
            ),
        )
        m_rev = await goals.create_milestone(
            db,
            user,
            exam.id,
            MilestoneCreate(title="Past papers", target_date=today + timedelta(days=40)),
        )
        await goals.update_milestone(db, user, m_vec.id, MilestonePatch(status="completed"))
        m_api = await goals.create_milestone(db, user, ship.id, MilestoneCreate(title="Backend"))
        m_ui = await goals.create_milestone(db, user, ship.id, MilestoneCreate(title="Frontend"))

        async def task(title: str, **kw: object) -> tasks.Task:
            return await tasks.create_task(db, user, TaskCreate(title=title, **kw))  # type: ignore[arg-type]

        t1 = await task(
            "Problem set 4: subspaces",
            milestone_id=m_vec.id,
            estimated_minutes=90,
            status="completed",
            tag_ids=[deep.id],
        )
        t2 = await task(
            "Watch lecture 9: eigenvectors",
            milestone_id=m_eig.id,
            estimated_minutes=60,
            due_at=at(today, 21),
            priority="high",
        )
        t3 = await task(
            "Problem set 5: diagonalisation",
            milestone_id=m_eig.id,
            estimated_minutes=120,
            due_at=at(today + timedelta(days=3), 23, 59),
            tag_ids=[deep.id],
            difficulty=4,
            energy="high",
        )
        await task(
            "2023 final paper",
            milestone_id=m_rev.id,
            estimated_minutes=180,
            due_at=at(today + timedelta(days=35), 18),
        )
        await task(
            "Email TA about office hours",
            goal_id=exam.id,
            estimated_minutes=10,
            due_at=at(today - timedelta(days=1), 17),
            priority="medium",
            tag_ids=[quick.id],
        )
        api_t = await task(
            "Sessions + dashboard API",
            milestone_id=m_api.id,
            estimated_minutes=240,
            status="completed",
        )
        ui_t = await task(
            "Calendar drag & drop",
            milestone_id=m_ui.id,
            estimated_minutes=180,
            status="in_progress",
            tag_ids=[deep.id],
        )
        e2e = await task(
            "Playwright journey test",
            milestone_id=m_ui.id,
            estimated_minutes=90,
            due_at=at(today + timedelta(days=2), 18),
        )
        await tasks.add_dependency(db, user, e2e.id, ui_t.id)
        await task("Write ADRs", goal_id=ship.id, estimated_minutes=45, status="backlog")
        parent = await task(
            "Plan next week",
            estimated_minutes=30,
            due_at=at(today, 0),
            due_all_day=True,
            recurrence_rule="FREQ=WEEKLY",
        )
        await task("Review calendar", parent_task_id=parent.id)
        await task("Pick 3 priorities", parent_task_id=parent.id)
        await task(
            "Renew gym membership",
            due_at=at(today + timedelta(days=5), 0),
            due_all_day=True,
            area_id=fit.id,
            tag_ids=[quick.id],
            priority="low",
        )
        await task(
            "Read 'A Philosophy of Software Design' ch. 4",
            area_id=code.id,
            status="backlog",
            estimated_minutes=40,
            priority="low",
        )

        # Calendar: recurring fixed lectures, flexible gym, a one-off.
        await calendar.create_event(
            db,
            user,
            EventCreate(
                title="Linear Algebra lecture",
                start_at=at(monday, 11),
                end_at=at(monday, 12),
                recurrence_rule="FREQ=WEEKLY;BYDAY=MO,WE",
                location="Room 204",
                area_id=maths.id,
            ),
        )
        await calendar.create_event(
            db,
            user,
            EventCreate(
                title="Gym",
                start_at=at(monday + timedelta(days=1), 18, 30),
                end_at=at(monday + timedelta(days=1), 19, 30),
                flexibility="flexible",
                recurrence_rule="FREQ=WEEKLY;BYDAY=TU,TH,SA",
                area_id=fit.id,
            ),
        )
        await calendar.create_event(
            db,
            user,
            EventCreate(
                title="Dentist",
                start_at=at(today + timedelta(days=2), 16),
                end_at=at(today + timedelta(days=2), 16, 45),
            ),
        )
        await calendar.create_event(
            db,
            user,
            EventCreate(
                title="Mid-sem break",
                all_day=True,
                start_date=today + timedelta(days=9),
                end_date=today + timedelta(days=11),
            ),
        )

        # Work sessions: done today, one needing review, upcoming blocks, logged time.
        done = await sessions.schedule_task(
            db, user, t2.id, ScheduleIn(start_at=at(today, 9), end_at=at(today, 10))
        )
        if at(today, 10) < datetime.now(UTC):
            await sessions.update_session(db, user, done.id, SessionPatch(status="completed"))
        await sessions.schedule_task(
            db,
            user,
            ui_t.id,
            ScheduleIn(
                start_at=at(today - timedelta(days=1), 14), end_at=at(today - timedelta(days=1), 16)
            ),
        )
        await sessions.schedule_task(
            db,
            user,
            t3.id,
            ScheduleIn(
                start_at=at(today + timedelta(days=1), 9, 30),
                end_at=at(today + timedelta(days=1), 11, 30),
            ),
        )
        await sessions.schedule_task(
            db,
            user,
            e2e.id,
            ScheduleIn(
                start_at=at(today + timedelta(days=1), 14),
                end_at=at(today + timedelta(days=1), 15, 30),
            ),
        )
        await sessions.log_time(
            db,
            user,
            api_t.id,
            LogIn(
                actual_start_at=at(today - timedelta(days=2), 14),
                actual_end_at=at(today - timedelta(days=2), 17, 30),
            ),
        )
        await sessions.log_time(
            db,
            user,
            t1.id,
            LogIn(actual_minutes=95, actual_end_at=at(today - timedelta(days=4), 12)),
        )
        await tasks.update_task(
            db,
            user,
            api_t.id,
            TaskPatch(description=("Feed, schedule/log endpoints, hooks into tasks & goals.")),
        )

        # Habits with five weeks of history (logs written directly: the API only back-fills
        # 7 days). A deterministic pattern so streaks and adherence look lived-in.
        since = today - timedelta(days=35)
        for spec, keep in (
            (HabitCreate(name="Read 20 pages", goal_id=career.id), lambda i: i % 6 != 2),
            (HabitCreate(name="Water", target_count=8), lambda i: i % 4 != 0),
            (
                HabitCreate(name="Gym", schedule="weekly", times_per_week=3),
                lambda i: i % 7 in (0, 2, 4),
            ),
            (
                HabitCreate(
                    name="Revise flashcards", schedule="weekdays", weekdays=[0, 1, 2, 3, 4]
                ),
                lambda i: i % 9 != 5,
            ),
        ):
            h = await habits.create_habit(db, user, spec)
            await db.execute(
                sa.update(Habit).where(Habit.id == h.id).values(created_at=at(since, 8))
            )
            for i in range(35):  # up to yesterday; today is left to tick
                day = since + timedelta(days=i)
                if keep(i) and (spec.schedule != "weekdays" or day.weekday() < 5):
                    db.add(
                        HabitLog(user_id=user.id, habit_id=h.id, day=day, count=spec.target_count)
                    )

        # Notes: a small linked web in a folder, plus a quick capture.
        cs = await notes.create_folder(db, user, FolderIn(name="Computer science"))
        for spec in (
            NoteCreate(
                title="Graph search",
                kind="technical",
                folder_id=cs.id,
                body=(
                    "BFS and DFS both run in $O(V + E)$.\n\n"
                    "- BFS finds shortest paths in unweighted graphs\n"
                    "- Weighted? Use [[Dijkstra]]\n\n"
                    "```python\nfrom collections import deque\nqueue = deque([start])\n```"
                ),
            ),
            NoteCreate(
                title="Dijkstra",
                kind="technical",
                folder_id=cs.id,
                body=(
                    "Greedy shortest paths with a min-heap: $O((V + E) \\log V)$.\n\n"
                    "Fails with negative edges. Compare [[Graph search]]."
                ),
            ),
            NoteCreate(
                title="Ideas for the dashboard",
                kind="idea",
                pinned=True,
                body="- A weekly review page\n- Show tomorrow's priorities at the top",
            ),
            NoteCreate(body="Call the bank about the card renewal"),
        ):
            await notes.create_note(db, user, spec)

        # Last night's journal, with today's priorities.
        await journal.put_entry(
            db,
            user,
            today - timedelta(days=1),
            JournalIn(
                accomplished="Finished the sessions API and its tests.",
                learned="Composite foreign keys keep milestone and goal in step.",
                grateful="A quiet morning to focus.",
                mood=4,
                energy=3,
                priority_task_ids=[api_t.id],
            ),
        )

        # Fitness: targets, a routine done twice (so "last time" and a record show), runs,
        # a week of body weight, and today's breakfast.
        await fitness.update_targets(
            db,
            user,
            TargetsPatch(
                weekly_workout_target=4,
                weekly_run_km_target=15,
                daily_kcal_target=2400,
                daily_protein_g_target=140,
                daily_water_ml_target=3000,
            ),
        )
        lib = {e.name: e.id for e in await fitness.list_exercises(db, user)}
        push = await fitness.create_routine(
            db,
            user,
            RoutineCreate(
                name="Push",
                exercises=[
                    RoutineItemIn(
                        exercise_id=lib["Bench press"],
                        target_sets=3,
                        target_reps=5,
                        target_weight_kg=60,
                    ),
                    RoutineItemIn(exercise_id=lib["Overhead press"], target_sets=3, target_reps=8),
                    RoutineItemIn(exercise_id=lib["Dip"], target_sets=2, target_reps=10),
                ],
            ),
        )
        for days_ago, bench_kg in ((6, 57.5), (2, 60)):
            d = today - timedelta(days=days_ago)
            w = await fitness.create_workout(
                db,
                user,
                WorkoutCreate(routine_id=push.id, started_at=at(d, 7), ended_at=at(d, 8)),
            )
            for ex, reps, kg in (
                ("Bench press", 5, bench_kg),
                ("Bench press", 5, bench_kg),
                ("Bench press", 5, bench_kg),
                ("Overhead press", 8, 35.0),
                ("Overhead press", 8, 35.0),
                ("Dip", 10, None),
                ("Dip", 9, None),
            ):
                await fitness.add_set(
                    db, user, w.id, SetCreate(exercise_id=lib[ex], reps=reps, weight_kg=kg)
                )
        for days_ago, metres, secs in ((5, 5000, 1680), (3, 3000, 990), (1, 6000, 1980)):
            await fitness.create_run(
                db,
                user,
                RunCreate(day=today - timedelta(days=days_ago), distance_m=metres, duration_s=secs),
            )
        for i, kg in enumerate((75.2, 75.0, 74.9, 75.1, 74.8, 74.6, 74.7)):
            await fitness.put_body(
                db,
                user,
                today - timedelta(days=6 - i),
                BodyIn(weight_kg=kg, sleep_minutes=420 + 10 * (i % 3)),
            )
        await fitness.create_meal(
            db,
            user,
            MealCreate(
                name="Oats with whey",
                eaten_at=min(at(today, 8, 30), datetime.now(UTC)),
                kcal=520,
                protein_g=38,
                carbs_g=62,
                fat_g=11,
                save=True,
            ),
        )

        # Finance: accounts, two months of salary and spending, a card bill, a SIP into an
        # index fund with a valuation, budgets, rent (overdue, to Record) and a subscription,
        # and a savings goal.
        def rupees(r: float) -> int:
            return round(r * 100)

        acc = {}
        for name, kind, opening in (
            ("HDFC", AccountKind.bank, 85_000),
            ("Cash", AccountKind.cash, 3_000),
            ("Credit card", AccountKind.card, 0),
            ("Savings pot", AccountKind.bank, 45_000),
            ("Index fund", AccountKind.investment, 60_000),
        ):
            a = await finance.create_account(
                db, user, AccountCreate(name=name, kind=kind, opening_balance_paise=rupees(opening))
            )
            acc[name] = a.id
        cat = {c.name: c.id for c in await finance.list_categories(db, user)}
        for name, amount in (("Groceries", 8_000), ("Eating out", 4_000), ("Shopping", 5_000)):
            await finance.set_budget(db, user, cat[name], rupees(amount))

        async def txn(
            days_ago: int, amount: float, category: str | None = None, **kw: object
        ) -> None:
            day = today - timedelta(days=days_ago)
            if day > today:
                return
            await finance.create_transaction(
                db,
                user,
                TxnCreate(
                    day=day,
                    amount_paise=rupees(amount),
                    category_id=cat[category] if category else None,
                    **kw,  # type: ignore[arg-type]
                ),
            )

        this_month = money.month_start(today)
        for first in (money.add_months(this_month, -1), this_month):  # salary on the 1st
            await txn(
                (today - first).days, 120_000, "Salary", account_id=acc["HDFC"], kind=TxnKind.income
            )
        spending = [
            (2, 1_840, "Groceries", "Credit card", "Weekly shop"),
            (3, 640, "Eating out", "Credit card", "Dinner with friends"),
            (5, 220, "Transport", "Cash", "Auto"),
            (6, 2_499, "Shopping", "Credit card", "Running shoes"),
            (9, 1_560, "Groceries", "Credit card", "Weekly shop"),
            (12, 1_200, "Fitness", "HDFC", "Gym membership"),
            (16, 1_930, "Groceries", "Credit card", "Weekly shop"),
            (20, 850, "Eating out", "Cash", "Lunch"),
            (24, 3_400, "Rent and utilities", "HDFC", "Electricity"),
            (33, 2_100, "Groceries", "Credit card", "Weekly shop"),
            (38, 1_150, "Entertainment", "Credit card", "Concert"),
            (45, 7_800, "Travel", "Credit card", "Train to Jaipur"),
        ]
        for days_ago, amount, category, account, note in spending:
            await txn(days_ago, amount, category, account_id=acc[account], note=note)
        await txn(
            10,
            15_000,
            account_id=acc["HDFC"],
            kind=TxnKind.transfer,
            to_account_id=acc["Credit card"],
            note="Card bill",
        )
        await txn(
            15,
            10_000,
            account_id=acc["HDFC"],
            kind=TxnKind.transfer,
            to_account_id=acc["Index fund"],
            note="SIP",
        )
        await finance.set_valuation(
            db, user, acc["Index fund"], today - timedelta(days=7), rupees(73_400)
        )
        await finance.create_recurring(
            db,
            user,
            RecurringCreate(
                name="Rent",
                amount_paise=rupees(22_000),
                next_due=today - timedelta(days=1),
                account_id=acc["HDFC"],
                category_id=cat["Rent and utilities"],
            ),
        )
        await finance.create_recurring(
            db,
            user,
            RecurringCreate(
                name="Netflix",
                amount_paise=rupees(649),
                next_due=today + timedelta(days=4),
                is_subscription=True,
                account_id=acc["Credit card"],
                category_id=cat["Subscriptions"],
            ),
        )
        await finance.create_recurring(
            db,
            user,
            RecurringCreate(
                name="Spotify",
                amount_paise=rupees(119),
                next_due=today + timedelta(days=18),
                is_subscription=True,
                account_id=acc["Credit card"],
                category_id=cat["Subscriptions"],
            ),
        )
        await finance.create_savings(
            db,
            user,
            SavingsCreate(
                name="New laptop",
                target_paise=rupees(1_20_000),
                target_date=today + timedelta(days=150),
                account_id=acc["Savings pot"],
            ),
        )

        await db.commit()
    print(f"Seeded {EMAIL} / {PASSWORD} ({TZ})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", action="store_true", help="delete the seed user first")
    asyncio.run(seed(parser.parse_args().reset))


if __name__ == "__main__":
    main()
