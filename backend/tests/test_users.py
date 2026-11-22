from collections.abc import Callable
from typing import Any

from httpx import AsyncClient

Make = Callable[..., Any]


async def test_profile(client: AsyncClient) -> None:
    r = await client.patch("/me", json={"display_name": "Aditya", "timezone": "Europe/London"})
    assert r.json()["display_name"] == "Aditya" and r.json()["timezone"] == "Europe/London"
    r = await client.patch("/me", json={"timezone": "Mars/Olympus"})
    assert r.status_code == 422


async def test_settings(client: AsyncClient) -> None:
    s = (await client.get("/me/settings")).json()
    assert s["default_task_minutes"] == 30 and s["theme"] == "system"
    r = await client.patch("/me/settings", json={"theme": "dark", "daily_work_limit_minutes": 240})
    assert r.json()["theme"] == "dark" and r.json()["daily_work_limit_minutes"] == 240
    r = await client.patch("/me/settings", json={"daily_work_limit_minutes": None})
    assert r.json()["daily_work_limit_minutes"] is None
    r = await client.patch("/me/settings", json={"week_starts_on": 9})
    assert r.status_code == 422


async def test_availability_replaces_atomically(client: AsyncClient) -> None:
    windows = [
        {"weekday": 0, "start_time": "09:00", "end_time": "12:00", "purpose": "deep_work"},
        {"weekday": 0, "start_time": "14:00", "end_time": "17:00"},
    ]
    r = await client.put("/me/availability", json={"windows": windows})
    assert len(r.json()) == 2
    r = await client.put(
        "/me/availability",
        json={"windows": [*windows, {"weekday": 0, "start_time": "11:00", "end_time": "15:00"}]},
    )
    assert r.json()["code"] == "availability_overlap"
    assert len((await client.get("/me/availability")).json()) == 2
    r = await client.put(
        "/me/availability",
        json={"windows": [{"weekday": 1, "start_time": "10:00", "end_time": "09:00"}]},
    )
    assert r.status_code == 422


async def test_areas(client: AsyncClient, make: Make) -> None:
    area = await make("areas", name="Mathematics", color="#4f46e5")
    r = await client.post("/areas", json={"name": "mathematics"})
    assert r.json()["code"] == "area_exists"
    r = await client.patch(f"/areas/{area['id']}", json={"archived": True})
    assert r.json()["archived_at"] is not None
    task = await make("tasks", title="t", area_id=area["id"])
    await client.delete(f"/areas/{area['id']}")
    assert (await client.get(f"/tasks/{task['id']}")).json()["area_id"] is None


async def test_tags(client: AsyncClient, make: Make) -> None:
    tag = await make("tags", name="Urgent")
    r = await client.post("/tags", json={"name": "urgent"})
    assert r.status_code == 409
    assert (await client.delete(f"/tags/{tag['id']}")).status_code == 204
    assert (await client.get("/tags")).json() == []
