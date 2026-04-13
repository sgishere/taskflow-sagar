"""
Integration tests for the TaskFlow Python API.

All async fixtures and tests share a SINGLE event loop (session scope).
This is required because asyncpg binds its pool to the loop it was created
on — reusing a different loop per test causes "Future attached to a different
loop" / "Event loop is closed" errors.

Requires pytest-asyncio >= 1.0 (1.x series).
pytest.ini sets:
    asyncio_default_fixture_loop_scope = session
    asyncio_default_test_loop_scope    = session
"""
from __future__ import annotations

import os
import uuid
from typing import AsyncGenerator, Dict

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

# ── env vars must be set before importing app modules ─────────────────────────
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql://taskflow:taskflow_secret@localhost:5432/taskflow",
)
os.environ.setdefault("JWT_SECRET", "test_secret_min_16_chars")

from app.main import app  # noqa: E402
from app.db import close_pool  # noqa: E402


# ── Single AsyncClient for the whole test session ────────────────────────────

@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def client() -> AsyncGenerator[AsyncClient, None]:
    """
    One AsyncClient (and one asyncpg pool) for the entire test session.
    The ASGITransport drives the FastAPI app directly in-process.
    """
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
    # Lifespan already calls close_pool() on shutdown; this is a safety net.
    await close_pool()


# ── Helpers ───────────────────────────────────────────────────────────────────

def rand_email() -> str:
    return f"user_{uuid.uuid4().hex[:8]}@example.com"


# ── Health ────────────────────────────────────────────────────────────────────

async def test_health(client: AsyncClient):
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


# ── Register ──────────────────────────────────────────────────────────────────

async def test_register_success(client: AsyncClient):
    r = await client.post(
        "/auth/register",
        json={"name": "Test User", "email": rand_email(), "password": "password123"},
    )
    assert r.status_code == 201
    data = r.json()
    assert "token" in data
    assert "user" in data
    assert "id" in data["user"]


async def test_register_duplicate_email(client: AsyncClient):
    email = rand_email()
    payload = {"name": "User", "email": email, "password": "password123"}
    await client.post("/auth/register", json=payload)
    r = await client.post("/auth/register", json=payload)
    assert r.status_code == 400
    body = r.json()
    # fields may be top-level or nested under detail
    fields = body.get("fields") or body.get("detail", {}).get("fields", {})
    assert "email" in fields


async def test_register_missing_fields(client: AsyncClient):
    r = await client.post("/auth/register", json={"email": "x@x.com"})
    assert r.status_code == 400
    assert "error" in r.json()


# ── Login ─────────────────────────────────────────────────────────────────────

async def test_login_success(client: AsyncClient):
    email = rand_email()
    await client.post(
        "/auth/register",
        json={"name": "U", "email": email, "password": "password123"},
    )
    r = await client.post("/auth/login", json={"email": email, "password": "password123"})
    assert r.status_code == 200
    assert "token" in r.json()


async def test_login_wrong_password(client: AsyncClient):
    email = rand_email()
    await client.post(
        "/auth/register",
        json={"name": "U", "email": email, "password": "password123"},
    )
    r = await client.post("/auth/login", json={"email": email, "password": "wrongpass"})
    assert r.status_code == 401


async def test_login_unknown_email(client: AsyncClient):
    r = await client.post(
        "/auth/login",
        json={"email": "nobody@nowhere.com", "password": "password123"},
    )
    assert r.status_code == 401


# ── Auth guard ────────────────────────────────────────────────────────────────

async def test_no_token_returns_401(client: AsyncClient):
    r = await client.get("/projects")
    assert r.status_code == 401


# ── Shared auth fixture ───────────────────────────────────────────────────────

@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def auth_headers(client: AsyncClient) -> Dict[str, str]:
    email = rand_email()
    r = await client.post(
        "/auth/register",
        json={"name": "Main", "email": email, "password": "password123"},
    )
    assert r.status_code == 201, f"register failed: {r.text}"
    token = r.json()["token"]
    return {"Authorization": f"Bearer {token}"}


# ── Projects ──────────────────────────────────────────────────────────────────

async def test_create_project(client: AsyncClient, auth_headers: Dict[str, str]):
    r = await client.post(
        "/projects",
        json={"name": "My Project", "description": "desc"},
        headers=auth_headers,
    )
    assert r.status_code == 201
    data = r.json()
    assert data["name"] == "My Project"
    assert "id" in data
    pytest.project_id = data["id"]  # type: ignore[attr-defined]


async def test_list_projects(client: AsyncClient, auth_headers: Dict[str, str]):
    r = await client.get("/projects", headers=auth_headers)
    assert r.status_code == 200
    ids = [p["id"] for p in r.json()["projects"]]
    assert pytest.project_id in ids  # type: ignore[attr-defined]


async def test_get_project_returns_tasks_array(
    client: AsyncClient, auth_headers: Dict[str, str]
):
    r = await client.get(f"/projects/{pytest.project_id}", headers=auth_headers)  # type: ignore[attr-defined]
    assert r.status_code == 200
    assert "tasks" in r.json()


async def test_get_nonexistent_project_returns_404(
    client: AsyncClient, auth_headers: Dict[str, str]
):
    r = await client.get(
        "/projects/00000000-0000-0000-0000-000000000000", headers=auth_headers
    )
    assert r.status_code == 404


# ── Tasks ─────────────────────────────────────────────────────────────────────

async def test_create_task(client: AsyncClient, auth_headers: Dict[str, str]):
    r = await client.post(
        f"/projects/{pytest.project_id}/tasks",  # type: ignore[attr-defined]
        json={"title": "Test task", "priority": "high"},
        headers=auth_headers,
    )
    assert r.status_code == 201
    data = r.json()
    assert data["title"] == "Test task"
    assert data["status"] == "todo"
    pytest.task_id = data["id"]  # type: ignore[attr-defined]


async def test_list_tasks(client: AsyncClient, auth_headers: Dict[str, str]):
    r = await client.get(
        f"/projects/{pytest.project_id}/tasks", headers=auth_headers  # type: ignore[attr-defined]
    )
    assert r.status_code == 200
    ids = [t["id"] for t in r.json()["tasks"]]
    assert pytest.task_id in ids  # type: ignore[attr-defined]


async def test_patch_task_status(client: AsyncClient, auth_headers: Dict[str, str]):
    r = await client.patch(
        f"/tasks/{pytest.task_id}",  # type: ignore[attr-defined]
        json={"status": "done"},
        headers=auth_headers,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "done"


async def test_delete_task(client: AsyncClient, auth_headers: Dict[str, str]):
    r = await client.delete(
        f"/tasks/{pytest.task_id}", headers=auth_headers  # type: ignore[attr-defined]
    )
    assert r.status_code == 204


async def test_delete_project(client: AsyncClient, auth_headers: Dict[str, str]):
    r = await client.delete(
        f"/projects/{pytest.project_id}", headers=auth_headers  # type: ignore[attr-defined]
    )
    assert r.status_code == 204
