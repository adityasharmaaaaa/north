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
from app.modules.planner import replan
from app.modules.sessions.service import register_hooks as register_session_hooks
from app.modules.tasks.service import register_hooks as register_task_hooks

settings = get_settings()
configure_logging(settings.log_json)
register_task_hooks()
register_session_hooks()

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
        }
    },
)


async def _replan_all() -> dict[str, int]:
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        return await replan.run_all(async_sessionmaker(engine, expire_on_commit=False))
    finally:
        await engine.dispose()


def replan_all() -> dict[str, int]:
    """Check every user's schedule and prepare re-plan proposals where needed."""
    return asyncio.run(_replan_all())


replan_all_task: Any = celery_app.task(name="planner.replan_all")(replan_all)
