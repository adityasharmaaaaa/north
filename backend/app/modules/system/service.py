"""Monitoring, kept inside the app (P6.6, Phase 6 decision 4).

Background jobs record a `job_runs` row each time; unhandled 500s record an
`error_events` row. the Settings System section and `GET /system/status` read them with the health
checks (database, pgvector, migrations, Redis, the data directory, job freshness and the
last backup). `GET /healthz/ready` is the public yes/no for a supervisor."""

import asyncio
import os
import platform
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import sqlalchemy as sa
import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.time import utcnow
from app.modules.system.models import ErrorEvent, JobRun
from app.modules.system.schemas import Check, ErrorOut, JobOut, SystemStatus

log = structlog.get_logger()

KEEP = timedelta(days=30)
# The beat schedule (worker.py) and how often each job should succeed.
JOBS: dict[str, timedelta] = {
    "planner.replan_all": timedelta(minutes=get_settings().replan_interval_minutes),
    "learning.ensure_revision_tasks": timedelta(hours=1),
    "insights.prepare_all": timedelta(hours=1),
    "notifications.run_all": timedelta(minutes=5),
    "integrations.google_sync": timedelta(minutes=2),
    "integrations.github_sync": timedelta(hours=1),
}
BACKUP_WARN = timedelta(hours=36)


# --- recording ---------------------------------------------------------------------------


async def track(
    sessionmaker: async_sessionmaker[AsyncSession],
    job: str,
    run: Callable[[async_sessionmaker[AsyncSession]], Awaitable[dict[str, int]]],
) -> dict[str, int]:
    """Run a job and record how it went. A failure is recorded, then raised for Celery."""
    started = utcnow()
    try:
        result = await run(sessionmaker)
    except Exception as exc:
        await _save_run(
            sessionmaker, job, started, False, {"error": f"{type(exc).__name__}: {exc}"[:500]}
        )
        raise
    await _save_run(sessionmaker, job, started, True, dict(result))
    return result


async def _save_run(
    sessionmaker: async_sessionmaker[AsyncSession],
    job: str,
    started: datetime,
    ok: bool,
    detail: dict[str, Any],
) -> None:
    try:
        async with sessionmaker() as db, db.begin():
            db.add(JobRun(job=job, started_at=started, finished_at=utcnow(), ok=ok, detail=detail))
            await db.execute(sa.delete(JobRun).where(JobRun.started_at < utcnow() - KEEP))
    except Exception:  # monitoring must never break the job it watches
        log.exception("system.job_record_failed", job=job)


Recorder = Callable[[dict[str, Any]], Awaitable[None]]


async def _write_error(row: dict[str, Any]) -> None:
    async with get_sessionmaker()() as db, db.begin():
        db.add(ErrorEvent(**row))
        await db.execute(sa.delete(ErrorEvent).where(ErrorEvent.at < utcnow() - KEEP))


_recorder: Recorder = _write_error


def set_recorder(recorder: Recorder | None) -> None:
    """Tests capture errors in memory instead of committing them."""
    global _recorder
    _recorder = recorder or _write_error


async def record_error(method: str, path: str, exc: BaseException, user_id: Any = None) -> None:
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    try:
        await _recorder(
            {
                "method": method,
                "path": path[:500],
                "exc_type": type(exc).__name__,
                "message": str(exc)[:1000],
                "request_id": request_id,
                "user_id": user_id,
            }
        )
    except Exception:
        log.exception("system.error_record_failed")


# --- status ------------------------------------------------------------------------------


def _level(checks: list[Check]) -> Literal["ok", "warn", "fail"]:
    return (
        "fail"
        if any(c.level == "fail" for c in checks)
        else "warn"
        if any(c.level == "warn" for c in checks)
        else "ok"
    )


async def _db_checks(db: AsyncSession) -> tuple[list[Check], dict[str, str]]:
    checks: list[Check] = []
    versions: dict[str, str] = {}
    t0 = time.perf_counter()
    pg = await db.scalar(sa.text("SHOW server_version"))
    checks.append(
        Check(
            name="Database",
            level="ok",
            detail=f"PostgreSQL {pg}, {1000 * (time.perf_counter() - t0):.0f} ms",
        )
    )
    versions["postgres"] = str(pg)
    vector = await db.scalar(
        sa.text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
    )
    checks.append(
        Check(name="pgvector", level="ok", detail=f"version {vector}")
        if vector
        else Check(
            name="pgvector",
            level="fail",
            detail="The vector extension is missing; search won't work.",
        )
    )
    current = await db.scalar(sa.text("SELECT version_num FROM alembic_version"))
    head = _alembic_head()
    versions["schema"] = str(current)
    checks.append(
        Check(name="Migrations", level="ok", detail=f"at {current}")
        if head is None or current == head
        else Check(
            name="Migrations",
            level="fail",
            detail=f"database at {current}, code expects {head}: run make migrate",
        )
    )
    return checks, versions


@lru_cache(maxsize=1)
def _alembic_head() -> str | None:
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        ini = Path(__file__).resolve().parents[3] / "alembic.ini"
        return ScriptDirectory.from_config(Config(str(ini))).get_current_head()
    except Exception:
        return None


async def _redis_check() -> Check:
    from redis.asyncio import Redis

    client = Redis.from_url(get_settings().redis_url, socket_connect_timeout=1, socket_timeout=1)
    try:
        await asyncio.wait_for(client.ping(), timeout=1.5)
        return Check(name="Redis", level="ok", detail="reachable")
    except Exception:
        return Check(
            name="Redis",
            level="warn",
            detail="not reachable: background jobs aren't running (make redis, make worker)",
        )
    finally:
        await client.aclose()


def _data_dir_check() -> Check:
    d = get_settings().data_dir
    if not d.exists():
        return Check(name="Data directory", level="ok", detail=f"{d} (created on the first upload)")
    if not os.access(d, os.W_OK):
        return Check(
            name="Data directory", level="fail", detail=f"{d} isn't writable; uploads will fail"
        )
    return Check(name="Data directory", level="ok", detail=str(d))


def _backup_check(now: datetime) -> Check:
    d = get_settings().backup_dir
    dumps = (
        sorted(d.glob("command_center-*.dump"), key=lambda p: p.stat().st_mtime)
        if d.exists()
        else []
    )
    if not dumps:
        return Check(
            name="Backups", level="warn", detail=f"no backups in {d} yet (scripts/backup.sh)"
        )
    age = now - datetime.fromtimestamp(dumps[-1].stat().st_mtime, UTC)
    hours = int(age.total_seconds() // 3600)
    if age > BACKUP_WARN:
        return Check(
            name="Backups",
            level="warn",
            detail=f"last backup {hours} h ago; schedule scripts/backup.sh nightly",
        )
    return Check(name="Backups", level="ok", detail=f"last backup {hours} h ago")


async def _jobs(db: AsyncSession, now: datetime) -> tuple[list[JobOut], list[Check]]:
    out: list[JobOut] = []
    checks: list[Check] = []
    since = now - timedelta(hours=24)
    for job, every in JOBS.items():
        last = await db.scalar(
            sa.select(JobRun).where(JobRun.job == job).order_by(JobRun.started_at.desc()).limit(1)
        )
        last_ok = await db.scalar(
            sa.select(sa.func.max(JobRun.finished_at)).where(JobRun.job == job, JobRun.ok.is_(True))
        )
        counts = (
            await db.execute(
                sa.select(sa.func.count(), sa.func.count().filter(JobRun.ok.is_(False))).where(
                    JobRun.job == job, JobRun.started_at >= since
                )
            )
        ).one()
        out.append(
            JobOut(
                job=job,
                every=_every(every),
                last_run_at=last.started_at if last else None,
                last_ok_at=last_ok,
                last_ok=last.ok if last else None,
                last_detail=last.detail if last else None,
                runs_24h=int(counts[0]),
                failures_24h=int(counts[1]),
            )
        )
        if last_ok is not None and now - last_ok > 3 * every:
            checks.append(
                Check(
                    name=f"Job {job}",
                    level="warn",
                    detail=f"no success for {_every(now - last_ok)}",
                )
            )
    if not any(j.last_run_at for j in out):
        checks.append(
            Check(name="Background jobs", level="warn", detail="no job has run yet (make worker)")
        )
    return out, checks


def _every(d: timedelta) -> str:
    minutes = int(d.total_seconds() // 60)
    return f"{minutes} min" if minutes < 120 else f"{minutes // 60} h"


async def status(db: AsyncSession) -> SystemStatus:
    now = utcnow()
    checks, versions = await _db_checks(db)
    checks.append(await _redis_check())
    checks.append(_data_dir_check())
    jobs, job_checks = await _jobs(db, now)
    checks.extend(job_checks)
    checks.append(_backup_check(now))
    errors = await db.scalars(sa.select(ErrorEvent).order_by(ErrorEvent.at.desc()).limit(20))
    versions.update(python=platform.python_version(), app="0.1.0")
    return SystemStatus(
        level=_level(checks),
        checks=checks,
        jobs=jobs,
        errors=[ErrorOut.model_validate(e) for e in errors.all()],
        versions=versions,
    )


async def ready(db: AsyncSession) -> bool:
    try:
        await db.scalar(sa.text("SELECT 1"))
        return bool(await db.scalar(sa.text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")))
    except Exception:
        return False
