"""Test harness: a real Postgres database, migrated once per run (down to base, then up to
head, so the downgrade path is exercised too). Each test runs inside a transaction that is
rolled back; each HTTP request inside it runs in a savepoint, mirroring the production
commit/rollback-per-request behaviour."""

import os
import subprocess
import sys
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://localhost:5432/command_center_test"
)
os.environ["DATABASE_URL"] = TEST_DB
os.environ["ALLOW_SIGNUP"] = "true"
# The knowledge index: a deterministic embedder and a throwaway place for uploads.
os.environ["EMBEDDER"] = "hash"
os.environ["DATA_DIR"] = __import__("tempfile").mkdtemp(prefix="cc-test-data-")

import pytest  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.db import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.modules.auth.service import login_limiter  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
PASSWORD = "correct-horse-battery"


@pytest.fixture(scope="session", autouse=True)
def _migrate() -> None:
    env = {**os.environ, "DATABASE_URL": TEST_DB}
    for args in (["downgrade", "base"], ["upgrade", "head"]):
        subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=BACKEND,
            env=env,
            check=True,
            capture_output=True,
        )


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    eng = create_async_engine(TEST_DB)
    yield eng
    await eng.dispose()


@pytest.fixture
async def db(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with engine.connect() as conn:
        outer = await conn.begin()
        session = AsyncSession(
            bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        try:
            yield session
        finally:
            await session.close()
            await outer.rollback()


@pytest.fixture(autouse=True)
def _reset_state() -> None:
    login_limiter.reset()
    get_settings.cache_clear()


@pytest.fixture
def app(db: AsyncSession) -> FastAPI:
    application = create_app()

    async def _db() -> AsyncIterator[AsyncSession]:
        nested = await db.begin_nested()
        try:
            yield db
            if nested.is_active:
                await nested.commit()
        except BaseException:
            # A failed flush leaves the savepoint inactive; it still has to be rolled back.
            await nested.rollback()
            raise
        finally:
            db.expire_all()

    application.dependency_overrides[get_db] = _db
    return application


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test/api/v1/",
        headers={"X-Requested-With": "pytest"},
    )


@pytest.fixture
async def anon(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with _client(app) as c:
        yield c


async def register(
    c: AsyncClient, email: str = "me@example.com", timezone: str = "Asia/Kolkata"
) -> dict[str, Any]:
    r = await c.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD, "display_name": "Me", "timezone": timezone},
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
async def client(anon: AsyncClient) -> AsyncClient:
    await register(anon)
    return anon


@pytest.fixture
async def other(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """A second, independent user."""
    async with _client(app) as c:
        await register(c, "other@example.com")
        yield c


@pytest.fixture
def make(client: AsyncClient) -> Callable[..., Any]:
    """Factory: `await make("tasks", title="x")` POSTs and returns the JSON body."""

    async def _make(path: str, expected: int = 201, **body: Any) -> dict[str, Any]:
        r = await client.post(f"/{path}", json=body)
        assert r.status_code == expected, r.text
        return r.json()  # type: ignore[no-any-return]

    return _make
