# TaskFlow — Python Backend API

> A production-quality task management REST API built with **Python + FastAPI + PostgreSQL**.  
> JWT authentication · Role-based access · Auto-migrations · Docker-first · Zero manual setup.

---

## Table of Contents

1. [Overview](#1-overview)
2. [Tech Stack](#2-tech-stack)
3. [Project Structure](#3-project-structure)
4. [Data Model](#4-data-model)
5. [Features & Functionality](#5-features--functionality)
6. [API Reference](#6-api-reference)
7. [Steps to Run](#7-steps-to-run)
8. [Environment Variables](#8-environment-variables)
9. [Running Tests](#9-running-tests)
10. [Architecture Decisions](#10-architecture-decisions)

---

## 1. Overview

TaskFlow is a task management system where users can:

- **Register and log in** with email + password (JWT-based auth)
- **Create projects** and manage them
- **Add tasks** to projects with title, status, priority, assignee, and due date
- **Filter tasks** by status or assignee
- **View project statistics** (task counts by status and assignee)

Everything runs in Docker. Migrations run automatically on startup, and a seed user is created so you can log in immediately.

---

## 2. Tech Stack

| Layer       | Technology                                                       |
|-------------|------------------------------------------------------------------|
| Language    | Python 3.12                                                      |
| Framework   | [FastAPI](https://fastapi.tiangolo.com/)                        |
| Server      | [Uvicorn](https://www.uvicorn.org/) (ASGI)                      |
| Database    | PostgreSQL 16                                                    |
| DB Driver   | [asyncpg](https://github.com/MagicStack/asyncpg) (async)        |
| Auth        | JWT ([python-jose](https://github.com/mpdavis/python-jose)) + bcrypt (passlib, cost 12) |
| Validation  | [Pydantic v2](https://docs.pydantic.dev/)                       |
| Migrations  | Plain SQL files run on startup                                   |
| Testing     | pytest + pytest-asyncio + httpx (ASGI transport)                |
| Container   | Docker multi-stage build → slim Python runtime                  |

---

## 3. Project Structure

```
taskflow-sagar/
├── .env.example                 ← All environment variables with defaults
├── .env                         ← Your local config (not committed)
├── .gitignore
├── README.md
├── Dockerfile                   ← Multi-stage: build deps → slim runtime
├── docker-compose.yml           ← Spins up Postgres + API
├── migrations/
│   ├── 000001_init.up.sql       ← Creates users, projects, tasks tables
│   └── 000001_init.down.sql     ← Drops all tables and types
└── backend/
    ├── requirements.txt
    ├── pytest.ini
    ├── app/
    │   ├── main.py              ← FastAPI app: lifespan, routes, error handlers
    │   ├── config.py            ← Env var validation (fail-fast on startup)
    │   ├── db.py                ← asyncpg connection pool
    │   ├── auth.py              ← JWT sign / decode helpers
    │   ├── middleware.py        ← Bearer token verification → AuthUser dependency
    │   ├── schemas.py           ← Pydantic request models with validation
    │   ├── seed.py              ← Idempotent seed (1 user, 1 project, 3 tasks)
    │   └── routers/
    │       ├── auth.py          ← POST /auth/register, POST /auth/login
    │       ├── projects.py      ← Full project CRUD + /stats
    │       └── tasks.py         ← Full task CRUD with filters
    └── tests/
        └── test_api.py          ← Integration tests via httpx ASGI transport
```

---

## 4. Data Model

```
User
  id            uuid, primary key, auto-generated
  name          text, required
  email         text, unique, required
  password_hash text, bcrypt cost 12
  created_at    timestamptz

Project
  id            uuid, primary key
  name          text, required
  description   text, optional
  owner_id      uuid → users(id), cascade delete
  created_at    timestamptz

Task
  id            uuid, primary key
  title         text, required
  description   text, optional
  status        enum: todo | in_progress | done   (default: todo)
  priority      enum: low | medium | high          (default: medium)
  project_id    uuid → projects(id), cascade delete
  assignee_id   uuid → users(id), nullable, set null on delete
  due_date      date, optional
  creator_id    uuid → users(id), cascade delete
  created_at    timestamptz
  updated_at    timestamptz
```

---

## 5. Features & Functionality

### Authentication
- **Register** with name, email, password (min 8 chars)
- **Login** with email and password
- Passwords hashed with **bcrypt at cost 12**
- Returns a **JWT** valid for **24 hours**
- All non-auth endpoints require `Authorization: Bearer <token>`
- **401** for missing/invalid/expired token, **403** for valid token but wrong permissions

### Projects
- **Create** a project (owner = logged-in user)
- **List** all projects you own or have tasks assigned in — paginated
- **Get** a project by ID with all its tasks embedded
- **Update** name/description — owner only
- **Delete** a project and all its tasks — owner only
- **Stats**: task counts grouped by status and by assignee

### Tasks
- **Create** a task inside a project
- **List** tasks — filterable by `?status=` and `?assignee=` — paginated
- **Update** title, description, status, priority, assignee, due date — project owner or task creator
- **Delete** a task — project owner or task creator

---

## 6. API Reference

Base URL: `http://localhost:8080`

### Auth

| Method | Endpoint        | Auth | Description        |
|--------|----------------|------|--------------------|
| GET    | /health         | ❌   | Health check       |
| POST   | /auth/register  | ❌   | Register new user  |
| POST   | /auth/login     | ❌   | Login, get JWT     |

### Projects

| Method | Endpoint              | Auth | Description                          |
|--------|-----------------------|------|--------------------------------------|
| GET    | /projects             | ✅   | List projects (paginated)            |
| POST   | /projects             | ✅   | Create a project                     |
| GET    | /projects/{id}        | ✅   | Get project + embedded tasks         |
| GET    | /projects/{id}/stats  | ✅   | Task counts by status and assignee   |
| PATCH  | /projects/{id}        | ✅   | Update name/description (owner only) |
| DELETE | /projects/{id}        | ✅   | Delete project + tasks (owner only)  |

### Tasks

| Method | Endpoint                | Auth | Description                         |
|--------|-------------------------|------|-------------------------------------|
| GET    | /projects/{id}/tasks    | ✅   | List tasks (`?status=` `?assignee=` `?page=` `?limit=`) |
| POST   | /projects/{id}/tasks    | ✅   | Create a task                       |
| PATCH  | /tasks/{id}             | ✅   | Update task                         |
| DELETE | /tasks/{id}             | ✅   | Delete task                         |

### Error Responses

| Status | When |
|--------|------|
| 400    | Validation failed — includes `fields` map |
| 401    | Missing, malformed, or expired JWT |
| 403    | Valid JWT but insufficient permissions |
| 404    | Resource not found |
| 500    | Internal server error |

---

## 7. Steps to Run

### Prerequisites

- **Docker Desktop** — [download here](https://www.docker.com/products/docker-desktop/)  
  That is the **only** requirement.

---

### Step 1 — Clone the repo

```bash
git clone https://github.com/sgishere/taskflow-sagar
cd taskflow-sagar
```

### Step 2 — Create your `.env` file

```bash
cp .env.example .env
```

The defaults work out of the box.

### Step 3 — Start everything

```bash
docker compose up --build
```

This single command:
1. Builds the Python image
2. Starts **PostgreSQL 16**
3. Waits for the DB to be healthy
4. Runs **database migrations** automatically
5. **Seeds** the test user, project, and 3 tasks
6. Starts the **API on port 8080**

Expected output:
```
api-1  | database connected
api-1  | migrations applied
api-1  | seed complete
api-1  | api started on port 8080
```

### Step 4 — Verify it's working

```bash
curl http://localhost:8080/health
# → {"ok":true}
```

### Step 5 — Log in with seed credentials

```bash
curl -s -X POST http://localhost:8080/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com","password":"password123"}'
```

```bash
TOKEN="<paste token here>"

# List projects
curl -s http://localhost:8080/projects \
  -H "Authorization: Bearer $TOKEN"
```

### Step 6 — Stop the stack

```bash
docker compose down        # keep data
docker compose down -v     # wipe database volume
```

---

### Quick curl walkthrough

```bash
# Register
curl -s -X POST http://localhost:8080/auth/register \
  -H "Content-Type: application/json" \
  -d '{"name":"Jane Doe","email":"jane@example.com","password":"password123"}'

# Login and capture token
TOKEN=$(curl -s -X POST http://localhost:8080/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"jane@example.com","password":"password123"}' \
  | grep -o '"token":"[^"]*"' | cut -d'"' -f4)

# Create project
PROJECT=$(curl -s -X POST http://localhost:8080/projects \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"My Project","description":"First project"}')
PROJECT_ID=$(echo $PROJECT | grep -o '"id":"[^"]*"' | head -1 | cut -d'"' -f4)

# Create task
curl -s -X POST http://localhost:8080/projects/$PROJECT_ID/tasks \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"Design homepage","priority":"high","due_date":"2026-05-01"}'

# List tasks with filter
curl -s "http://localhost:8080/projects/$PROJECT_ID/tasks?status=todo" \
  -H "Authorization: Bearer $TOKEN"

# Project stats
curl -s http://localhost:8080/projects/$PROJECT_ID/stats \
  -H "Authorization: Bearer $TOKEN"
```

---

## 8. Environment Variables

| Variable            | Default                                                 | Description                              |
|---------------------|---------------------------------------------------------|------------------------------------------|
| `POSTGRES_DB`       | `taskflow`                                              | PostgreSQL database name                 |
| `POSTGRES_USER`     | `taskflow`                                              | PostgreSQL username                      |
| `POSTGRES_PASSWORD` | `taskflow_secret`                                       | PostgreSQL password                      |
| `POSTGRES_PORT`     | `5432`                                                  | Host port for Postgres                   |
| `DATABASE_URL`      | `postgresql://taskflow:taskflow_secret@db:5432/taskflow`| Full DSN used by the API                 |
| `JWT_SECRET`        | *(must be set)*                                         | Secret for signing JWTs — min 16 chars   |
| `API_PORT`          | `8080`                                                  | Port the API listens on                  |
| `LOG_LEVEL`         | `info`                                                  | `debug` \| `info` \| `warn` \| `error`  |
| `SEED`              | `true`                                                  | Set to `true` to seed on startup         |

---

## 9. Running Tests

Integration tests use `httpx` with FastAPI's ASGI transport — no separate server needed.

**Requirements:** Python 3.9+ and a running PostgreSQL instance.

```bash
# 1. Start only the database
docker compose up db -d

# 2. Install dependencies (pytest-asyncio >= 1.0 required)
cd backend
pip install -r requirements.txt

# 3. Run tests (17 tests, ~2s)
DATABASE_URL="postgresql://taskflow:taskflow_secret@localhost:5432/taskflow" \
  JWT_SECRET="test_secret_min_16_chars" \
  pytest -v
```

> **Note:** Tests require `pytest-asyncio >= 1.0`. The `pytest.ini` sets
> `asyncio_default_fixture_loop_scope = session` and
> `asyncio_default_test_loop_scope = session` so that all tests share one
> event loop — required because asyncpg binds its connection pool to the loop
> it was created on.

| Test | What it verifies |
|------|-----------------|
| `test_health` | GET /health returns 200 |
| `test_register_success` | 201 + token returned |
| `test_register_duplicate_email` | 400 with `fields.email` error |
| `test_register_missing_fields` | 400 validation error |
| `test_login_success` | 200 + token returned |
| `test_login_wrong_password` | 401 unauthorized |
| `test_login_unknown_email` | 401 unauthorized |
| `test_no_token_returns_401` | 401 on protected route |
| `test_create_project` | 201 + project ID |
| `test_list_projects` | 200 + includes created project |
| `test_get_project_returns_tasks_array` | 200 + tasks array |
| `test_get_nonexistent_project_returns_404` | 404 not found |
| `test_create_task` | 201 + task fields |
| `test_list_tasks` | 200 + tasks array |
| `test_patch_task_status` | 200 + status updated |
| `test_delete_task` | 204 no content |
| `test_delete_project` | 204 no content |

---

## 10. Architecture Decisions

### Why FastAPI?
FastAPI is built on Pydantic and Starlette — async-first, automatic OpenAPI docs at `/docs`, and request validation with zero boilerplate. It's the de-facto standard for modern Python APIs.

### asyncpg over SQLAlchemy ORM
Raw async SQL with `asyncpg` instead of an ORM. The schema is small and explicit; hand-written queries are easier to review and avoid ORM abstraction overhead.

### Pydantic v2 for validation
Declarative request validation with clear error messages. `field_validator` decorators provide custom validation logic per field.

### Plain SQL migrations
SQL files are run directly on startup via `asyncpg`. `IF NOT EXISTS` guards make them idempotent — safe to restart at any time.

### Strict 401 vs 403
- **401** — no token, bad token, expired token  
- **403** — valid token, but you don't own this resource
