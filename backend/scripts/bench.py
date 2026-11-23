"""Time the heaviest endpoints on the seeded demo account: `make bench`.

Runs in-process (ASGI, no network) against DATABASE_URL, logs in as the demo user, and
prints p50/p95 milliseconds and the SQL statements per request. Read-only."""

import asyncio
import statistics
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from httpx import ASGITransport, AsyncClient
from sqlalchemy import event

from app.core.db import get_engine
from app.main import create_app

RUNS = 15


async def main() -> None:
    app = create_app()
    engine = get_engine()
    count = [0]

    def before(*_: Any) -> None:
        count[0] += 1

    event.listen(engine.sync_engine, "before_cursor_execute", before)
    now = datetime.now(UTC)
    start, end = (now - timedelta(days=7)).isoformat(), (now + timedelta(days=28)).isoformat()
    feed = f"/calendar/feed?start={start}&end={end}"
    paths = [
        "/dashboard/today",
        "/tasks",
        feed.replace("+00:00", "Z"),
        "/goals",
        "/insights/daily",
        "/notes",
        "/analytics",
        "/search?q=a",
        "/assistant/conversations",
    ]
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://bench/api/v1",
        headers={"X-Requested-With": "bench", "Origin": "http://localhost:3000"},
    ) as c:
        r = await c.post(
            "/auth/login", json={"email": "demo@example.com", "password": "demo-password-123"}
        )
        r.raise_for_status()
        print(f"{'endpoint':42} {'p50 ms':>8} {'p95 ms':>8} {'queries':>8}")
        for path in paths:
            times, queries = [], []
            for _ in range(RUNS):
                count[0] = 0
                t0 = time.perf_counter()
                r = await c.get(path)
                times.append((time.perf_counter() - t0) * 1000)
                queries.append(count[0])
                r.raise_for_status()
            times.sort()
            p95 = times[int(len(times) * 0.95) - 1]
            name, p50, q = path.split("?")[0], statistics.median(times), statistics.median(queries)
            print(f"{name:42} {p50:8.1f} {p95:8.1f} {q:8.0f}")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
