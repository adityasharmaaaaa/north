from httpx import AsyncClient

from app.core.config import get_settings
from tests.conftest import PASSWORD, register


async def test_healthz(anon: AsyncClient) -> None:
    r = await anon.get("/healthz")
    assert r.json() == {"status": "ok"}


async def test_register_login_me_logout(anon: AsyncClient) -> None:
    user = await register(anon)
    assert user["email"] == "me@example.com"
    assert user["timezone"] == "Asia/Kolkata"
    assert (await anon.get("/auth/me")).json()["id"] == user["id"]

    assert (await anon.post("/auth/logout")).status_code == 204
    r = await anon.get("/auth/me")
    assert r.status_code == 401
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"] == "unauthorized"

    r = await anon.post("/auth/login", json={"email": "ME@example.com", "password": PASSWORD})
    assert r.status_code == 200
    assert (await anon.get("/auth/me")).status_code == 200


async def test_session_cookie_is_httponly(anon: AsyncClient) -> None:
    r = await anon.post("/auth/register", json={"email": "a@example.com", "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


async def test_duplicate_email_conflicts(anon: AsyncClient) -> None:
    await register(anon)
    r = await anon.post("/auth/register", json={"email": "me@example.com", "password": PASSWORD})
    assert r.status_code == 409
    assert r.json()["code"] == "email_taken"


async def test_wrong_password_and_rate_limit(anon: AsyncClient) -> None:
    await register(anon)
    await anon.post("/auth/logout")
    attempts = get_settings().login_rate_limit_attempts
    for _ in range(attempts):
        r = await anon.post("/auth/login", json={"email": "me@example.com", "password": "nope"})
        assert r.status_code == 401
        assert r.json()["code"] == "invalid_credentials"
    r = await anon.post("/auth/login", json={"email": "me@example.com", "password": PASSWORD})
    assert r.status_code == 429


async def test_signup_can_be_disabled(anon: AsyncClient, monkeypatch: object) -> None:
    import os

    os.environ["ALLOW_SIGNUP"] = "false"
    get_settings.cache_clear()
    try:
        r = await anon.post("/auth/register", json={"email": "x@example.com", "password": PASSWORD})
        assert r.status_code == 403
        assert r.json()["code"] == "signup_disabled"
    finally:
        os.environ["ALLOW_SIGNUP"] = "true"
        get_settings.cache_clear()


async def test_csrf_header_required(client: AsyncClient) -> None:
    r = await client.post("/tasks", json={"title": "x"}, headers={"X-Requested-With": ""})
    assert r.status_code == 403
    assert r.json()["code"] == "csrf_header_missing"


async def test_csrf_origin_checked(client: AsyncClient) -> None:
    r = await client.post("/tasks", json={"title": "x"}, headers={"Origin": "https://evil.test"})
    assert r.status_code == 403
    assert r.json()["code"] == "csrf_origin_rejected"
    r = await client.post(
        "/tasks", json={"title": "x"}, headers={"Origin": "http://localhost:3000"}
    )
    assert r.status_code == 201


async def test_validation_errors_are_problem_json(client: AsyncClient) -> None:
    r = await client.post("/tasks", json={})
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "validation_error"
    assert body["errors"]


async def test_users_are_isolated(client: AsyncClient, other: AsyncClient) -> None:
    task = (await client.post("/tasks", json={"title": "mine"})).json()
    assert (await other.get(f"/tasks/{task['id']}")).status_code == 404
    assert (await other.get("/tasks")).json()["items"] == []
