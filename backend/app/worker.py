"""Celery app for background jobs. Run with `make worker` (worker + beat in one process).

Jobs call ordinary async services. Each run gets its own engine (NullPool) because every
task runs in a fresh event loop and asyncpg connections can't cross loops."""

import asyncio
from typing import Any

from celery import Celery
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.modules.finance.service import register_hooks as register_finance_hooks
from app.modules.fitness.service import register_hooks as register_fitness_hooks
from app.modules.habits.service import register_hooks as register_habit_hooks
from app.modules.insights import service as insights
from app.modules.integrations import service as integrations
from app.modules.knowledge.service import register_hooks as register_knowledge_hooks
from app.modules.learning import review
from app.modules.learning.service import register_hooks as register_learning_hooks
from app.modules.notifications import service as notifications
from app.modules.planner import replan
from app.modules.projects.service import register_hooks as register_project_hooks
from app.modules.sessions.service import register_hooks as register_session_hooks
from app.modules.system import service as system
from app.modules.tasks.service import register_hooks as register_task_hooks

settings = get_settings()
configure_logging(settings.log_json)
register_task_hooks()
register_session_hooks()
register_learning_hooks()
# Goal health (briefings) reads habits, fitness and finance through their hooks.
register_habit_hooks()
register_project_hooks()
register_fitness_hooks()
register_finance_hooks()
register_knowledge_hooks()

celery_app = Celery("command_center", broker=settings.redis_url)
celery_app.conf.update(
    timezone="UTC",
    task_ignore_result=True,
    # A slow run must not pile up behind itself: drop runs older than one interval.
    task_default_expires=settings.replan_interval_minutes * 60,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    beat_schedule={
        "replan-every-interval": {
            "task": "planner.replan_all",
            "schedule": settings.replan_interval_minutes * 60.0,
        },
        # Revise tasks appear 3 days ahead, so hourly is plenty; it is idempotent.
        "revision-tasks-hourly": {"task": "learning.ensure_revision_tasks", "schedule": 3600.0},
        # Hourly, in each user's own timezone: the morning briefing from 06:00 and the weekly
        # review on the evening of the week's last day. Idempotent; needs an API key.
        "briefings-hourly": {"task": "insights.prepare_all", "schedule": 3600.0},
        # Reminders, push, urgent email and the morning digest. Idempotent.
        "notifications-5min": {"task": "notifications.run_all", "schedule": 300.0},
        # Two-way Google Calendar: push local changes, then pull Google's.
        "google-sync-2min": {"task": "integrations.google_sync", "schedule": 120.0},
        # GitHub: your commits, PRs and assigned issues in linked repos (ETag-cached).
        "github-sync-hourly": {"task": "integrations.github_sync", "schedule": 3600.0},
    },
)


async def _replan_all() -> dict[str, int]:
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        return await system.track(
            async_sessionmaker(engine, expire_on_commit=False), "planner.replan_all", replan.run_all
        )
    finally:
        await engine.dispose()


def replan_all() -> dict[str, int]:
    """Check every user's schedule and prepare re-plan proposals where needed."""
    return asyncio.run(_replan_all())


replan_all_task: Any = celery_app.task(name="planner.replan_all")(replan_all)


async def _ensure_revision_tasks() -> dict[str, int]:
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        return await system.track(
            async_sessionmaker(engine, expire_on_commit=False),
            "learning.ensure_revision_tasks",
            review.ensure_all,
        )
    finally:
        await engine.dispose()


def ensure_revision_tasks() -> dict[str, int]:
    """Create "Revise: <topic>" tasks for topic revisions coming due."""
    return asyncio.run(_ensure_revision_tasks())


ensure_revision_tasks_task: Any = celery_app.task(name="learning.ensure_revision_tasks")(
    ensure_revision_tasks
)


async def _prepare_briefings() -> dict[str, int]:
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        return await system.track(
            async_sessionmaker(engine, expire_on_commit=False),
            "insights.prepare_all",
            insights.prepare_all,
        )
    finally:
        await engine.dispose()


def prepare_briefings() -> dict[str, int]:
    """Write the morning briefing and the weekly review ahead of time."""
    return asyncio.run(_prepare_briefings())


prepare_briefings_task: Any = celery_app.task(name="insights.prepare_all")(prepare_briefings)


async def _run_notifications() -> dict[str, int]:
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        return await system.track(
            async_sessionmaker(engine, expire_on_commit=False),
            "notifications.run_all",
            notifications.run_all,
        )
    finally:
        await engine.dispose()


def run_notifications() -> dict[str, int]:
    """Create due reminders and deliver them (push, urgent email, the morning digest)."""
    return asyncio.run(_run_notifications())


run_notifications_task: Any = celery_app.task(name="notifications.run_all")(run_notifications)


async def _google_sync() -> dict[str, int]:
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        return await system.track(
            async_sessionmaker(engine, expire_on_commit=False),
            "integrations.google_sync",
            integrations.run_all,
        )
    finally:
        await engine.dispose()


def google_sync() -> dict[str, int]:
    """Sync every connected Google Calendar both ways."""
    return asyncio.run(_google_sync())


google_sync_task: Any = celery_app.task(name="integrations.google_sync")(google_sync)


async def _github_sync() -> dict[str, int]:
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        return await system.track(
            async_sessionmaker(engine, expire_on_commit=False),
            "integrations.github_sync",
            integrations.run_github_all,
        )
    finally:
        await engine.dispose()


def github_sync() -> dict[str, int]:
    """Poll linked GitHub repos for every connected account."""
    return asyncio.run(_github_sync())


github_sync_task: Any = celery_app.task(name="integrations.github_sync")(github_sync)
