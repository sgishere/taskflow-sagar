from __future__ import annotations

import math
from typing import Optional

from asyncpg import Pool
from fastapi import APIRouter, Depends, HTTPException

from app.db import get_pool
from app.middleware import AuthUser, require_auth
from app.schemas import CreateProjectRequest, UpdateProjectRequest

router = APIRouter(prefix="/projects", tags=["projects"])


def _ceil_div(a: int, b: int) -> int:
    return math.ceil(a / b) if b else 0


def _fmt_project(row) -> dict:
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "description": row["description"],
        "owner_id": str(row["owner_id"]),
        "created_at": row["created_at"],
    }


def _fmt_task(row) -> dict:
    return {
        "id": str(row["id"]),
        "title": row["title"],
        "description": row["description"],
        "status": row["status"],
        "priority": row["priority"],
        "project_id": str(row["project_id"]),
        "assignee_id": str(row["assignee_id"]) if row["assignee_id"] else None,
        "due_date": row["due_date"],
        "creator_id": str(row["creator_id"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


# GET /projects
@router.get("", status_code=200)
async def list_projects(
    page: int = 1,
    limit: int = 20,
    auth: AuthUser = Depends(require_auth),
    pool: Pool = Depends(get_pool),
):
    limit = min(limit, 100)
    offset = (page - 1) * limit

    rows = await pool.fetch(
        """
        SELECT DISTINCT p.id, p.name, p.description, p.owner_id, p.created_at,
               COUNT(*) OVER() AS total
        FROM projects p
        LEFT JOIN tasks t ON t.project_id = p.id
        WHERE p.owner_id = $1 OR t.assignee_id = $1
        ORDER BY p.created_at DESC
        LIMIT $2 OFFSET $3
        """,
        auth.user_id, limit, offset,
    )

    total = rows[0]["total"] if rows else 0
    return {
        "projects": [_fmt_project(r) for r in rows],
        "pagination": {
            "page": page,
            "limit": limit,
            "total": total,
            "pages": _ceil_div(total, limit),
        },
    }


# POST /projects
@router.post("", status_code=201)
async def create_project(
    body: CreateProjectRequest,
    auth: AuthUser = Depends(require_auth),
    pool: Pool = Depends(get_pool),
):
    row = await pool.fetchrow(
        """
        INSERT INTO projects(name, description, owner_id)
        VALUES($1, $2, $3)
        RETURNING id, name, description, owner_id, created_at
        """,
        body.name, body.description, auth.user_id,
    )
    return _fmt_project(row)


# GET /projects/{project_id}
@router.get("/{project_id}", status_code=200)
async def get_project(
    project_id: str,
    auth: AuthUser = Depends(require_auth),
    pool: Pool = Depends(get_pool),
):
    row = await pool.fetchrow(
        "SELECT id, name, description, owner_id, created_at FROM projects WHERE id = $1",
        project_id,
    )
    if not row:
        raise HTTPException(status_code=404, detail={"error": "not found"})

    ok = await pool.fetchval(
        """
        SELECT EXISTS(
            SELECT 1 FROM projects p
            LEFT JOIN tasks t ON t.project_id = p.id
            WHERE p.id = $1 AND (p.owner_id = $2 OR t.assignee_id = $2)
        )
        """,
        project_id, auth.user_id,
    )
    if not ok:
        raise HTTPException(status_code=403, detail={"error": "forbidden"})

    tasks = await pool.fetch(
        """
        SELECT id, title, description, status, priority,
               project_id, assignee_id, due_date, creator_id, created_at, updated_at
        FROM tasks WHERE project_id = $1
        ORDER BY created_at DESC
        """,
        project_id,
    )

    return {
        **_fmt_project(row),
        "tasks": [_fmt_task(t) for t in tasks],
    }


# GET /projects/{project_id}/stats
@router.get("/{project_id}/stats", status_code=200)
async def get_stats(
    project_id: str,
    auth: AuthUser = Depends(require_auth),
    pool: Pool = Depends(get_pool),
):
    exists = await pool.fetchval(
        "SELECT EXISTS(SELECT 1 FROM projects WHERE id = $1)", project_id
    )
    if not exists:
        raise HTTPException(status_code=404, detail={"error": "not found"})

    ok = await pool.fetchval(
        """
        SELECT EXISTS(
            SELECT 1 FROM projects p
            LEFT JOIN tasks t ON t.project_id = p.id
            WHERE p.id = $1 AND (p.owner_id = $2 OR t.assignee_id = $2)
        )
        """,
        project_id, auth.user_id,
    )
    if not ok:
        raise HTTPException(status_code=403, detail={"error": "forbidden"})

    by_status = await pool.fetch(
        "SELECT status, COUNT(*)::int AS count FROM tasks WHERE project_id = $1 GROUP BY status",
        project_id,
    )
    by_assignee = await pool.fetch(
        """
        SELECT t.assignee_id, u.name AS assignee_name, COUNT(*)::int AS count
        FROM tasks t
        LEFT JOIN users u ON u.id = t.assignee_id
        WHERE t.project_id = $1
        GROUP BY t.assignee_id, u.name
        """,
        project_id,
    )

    return {
        "by_status": [{"status": r["status"], "count": r["count"]} for r in by_status],
        "by_assignee": [
            {
                "assignee_id": str(r["assignee_id"]) if r["assignee_id"] else None,
                "assignee_name": r["assignee_name"],
                "count": r["count"],
            }
            for r in by_assignee
        ],
    }


# PATCH /projects/{project_id}
@router.patch("/{project_id}", status_code=200)
async def update_project(
    project_id: str,
    body: UpdateProjectRequest,
    auth: AuthUser = Depends(require_auth),
    pool: Pool = Depends(get_pool),
):
    if body.name is None and body.description is None:
        raise HTTPException(
            status_code=400,
            detail={"error": "validation failed", "fields": {"body": "at least one field is required"}},
        )

    owner_id = await pool.fetchval(
        "SELECT owner_id FROM projects WHERE id = $1", project_id
    )
    if not owner_id:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    if str(owner_id) != auth.user_id:
        raise HTTPException(status_code=403, detail={"error": "forbidden"})

    row = await pool.fetchrow(
        """
        UPDATE projects
        SET name        = COALESCE($2, name),
            description = COALESCE($3, description)
        WHERE id = $1
        RETURNING id, name, description, owner_id, created_at
        """,
        project_id, body.name, body.description,
    )
    return _fmt_project(row)


# DELETE /projects/{project_id}
@router.delete("/{project_id}", status_code=204)
async def delete_project(
    project_id: str,
    auth: AuthUser = Depends(require_auth),
    pool: Pool = Depends(get_pool),
):
    owner_id = await pool.fetchval(
        "SELECT owner_id FROM projects WHERE id = $1", project_id
    )
    if not owner_id:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    if str(owner_id) != auth.user_id:
        raise HTTPException(status_code=403, detail={"error": "forbidden"})

    await pool.execute("DELETE FROM projects WHERE id = $1", project_id)
