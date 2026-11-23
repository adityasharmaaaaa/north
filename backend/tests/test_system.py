"""P6.6: monitoring. Jobs record their runs (failures too, then re-raise), unhandled errors
become a problem+json 500 and a recorded event, readiness is public, and the status page
reports checks, jobs, errors, backups and versions to a signed-in user."""

import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.core.config import get_settings
from app.modules.system import service as system
from app.modules.system.models import JobRun


async def test_track_records_success_and_failure(engine: AsyncEngine) -> None:
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def ok(_: Any) -> dict[str, int]:
        return {"users": 2}

    async def boom(_: Any) -> dict[str, int]:
        raise RuntimeError("redis went away")

    try:
        assert await system.track(maker, "test.ok", ok) == {"users": 2}
        with pytest.raises(RuntimeError):
            await system.track(maker, "test.boom", boom)
        async with maker() as db:
            rows = {
                r.job: r
                for r in (
                    await db.scalars(sa.select(JobRun).where(JobRun.job.like("test.%")))
                ).all()
            }
        assert rows["test.ok"].ok and rows["test.ok"].detail == {"users": 2}
        assert not rows["test.boom"].ok and "redis went away" in rows["test.boom"].detail["error"]
    finally:
        async with maker() as db, db.begin():
            await db.execute(sa.delete(JobRun).where(JobRun.job.like("test.%")))


@pytest.fixture
def captured() -> Iterator[list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []

    async def keep(row: dict[str, Any]) -> None:
        rows.append(row)

    system.set_recorder(keep)
    yield rows
    system.set_recorder(None)


async def test_unhandled_errors_are_recorded(app: FastAPI, captured: list[dict[str, Any]]) -> None:
    async def explode() -> None:
        raise ValueError("division by zero somewhere")

    app.add_api_route("/api/v1/explode", explode)
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test/api/v1/"
    ) as c:
        r = await c.get("/explode", headers={"x-request-id": "req-123"})
    assert r.status_code == 500
    assert r.json()["code"] == "internal_error" and "division" not in r.text  # no internals leak
    [row] = captured
    assert (
        row["exc_type"] == "ValueError"
        and row["path"] == "/api/v1/explode"
        and row["method"] == "GET"
    )
    assert row["request_id"] == "req-123"


async def test_ready_and_status(
    app: FastAPI, client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test/api/v1/"
    ) as anon:
        r = await anon.get("/healthz/ready")
        assert r.status_code == 200 and r.json() == {"status": "ok"}
        assert (await anon.get("/system/status")).status_code == 401

    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")  # nothing listens there
    get_settings.cache_clear()
    s = (await client.get("/system/status")).json()
    checks = {c["name"]: c for c in s["checks"]}
    assert checks["Database"]["level"] == "ok" and checks["pgvector"]["level"] == "ok"
    assert checks["Migrations"]["level"] == "ok"
    assert checks["Redis"]["level"] == "warn"
    assert checks["Backups"]["level"] == "warn"
    assert s["level"] == "warn"
    assert {j["job"] for j in s["jobs"]} == set(system.JOBS)
    assert s["versions"]["schema"] == "0020" and s["versions"]["postgres"]

    dump = tmp_path / "command_center-20261123T000000Z.dump"
    dump.write_bytes(b"x")
    s = (await client.get("/system/status")).json()
    assert {c["name"]: c for c in s["checks"]}["Backups"]["level"] == "ok"
    old = time.time() - 3 * 86400
    os.utime(dump, (old, old))
    s = (await client.get("/system/status")).json()
    assert "72 h ago" in {c["name"]: c for c in s["checks"]}["Backups"]["detail"]
