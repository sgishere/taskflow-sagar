from __future__ import annotations

import datetime
from typing import Optional
from asyncpg import Pool
from fastapi import APIRouter, Depends, HTTPException

from app.db import get_pool
from app.middleware import AuthUser, require_auth
from app.schemas import CreateTaskRequest, UpdateTaskRequest
from app.routers.projects import _ceil_div

router = APIRouter(tags=["tasks"])


def _parse_date(s: Optional[str]) -> Optional[datetime.date]:
    """Convert 'YYYY-MM-DD' string to a date object asyncpg can encode."""
    if s is None:
        return None
    return datetime.date.fromisoformat(s)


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


# GET /projects/{project_id}/tasks
@router.get("/projects/{project_id}/tasks", status_code=200)
async def list_tasks(
    project_id: str,
    status: Optional[str] = None,
    assignee: Optional[str] = None,
    page: int = 1,
    limit: int = 20,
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

    if status and status not in {"todo", "in_progress", "done"}:
        raise HTTPException(
            status_code=400,
            detail={"error": "validation failed", "fields": {"status": "must be todo, in_progress, or done"}},
        )

    limit = min(limit, 100)
    offset = (page - 1) * limit

    # Build query dynamically
    args: list = [project_id]
    where = "project_id = $1"

    if status:
        args.append(status)
        where += f" AND status = ${len(args)}"
    if assignee:
        args.append(assignee)
        where += f" AND assignee_id = ${len(args)}"

    args.append(limit)
    limit_idx = len(args)
    args.append(offset)
    offset_idx = len(args)

    query = f"""
        SELECT id, title, description, status, priority,
               project_id, assignee_id, due_date, creator_id, created_at, updated_at,
               COUNT(*) OVER() AS total
        FROM tasks
        WHERE {where}
        ORDER BY created_at DESC
        LIMIT ${limit_idx} OFFSET ${offset_idx}
    """

    rows = await pool.fetch(query, *args)
    total = rows[0]["total"] if rows else 0

    return {
        "tasks": [_fmt_task(r) for r in rows],
        "pagination": {
            "page": page,
            "limit": limit,
            "total": total,
            "pages": _ceil_div(total, limit),
        },
    }


# POST /projects/{project_id}/tasks
@router.post("/projects/{project_id}/tasks", status_code=201)
async def create_task(
    project_id: str,
    body: CreateTaskRequest,
    auth: AuthUser = Depends(require_auth),
    pool: Pool = Depends(get_pool),
):
    exists = await pool.fetchval(
        "SELECT EXISTS(SELECT 1 FROM projects WHERE id = $1)", project_id
    )
    if not exists:
        raise HTTPException(status_code=404, detail={"error": "not found"})

    priority = body.priority or "medium"
    row = await pool.fetchrow(
        """
        INSERT INTO tasks(title, description, status, priority, project_id, assignee_id, due_date, creator_id)
        VALUES($1, $2, 'todo', $3, $4, $5, $6, $7)
        RETURNING id, title, description, status, priority,
                  project_id, assignee_id, due_date, creator_id, created_at, updated_at
        """,
        body.title, body.description, priority,
        project_id, body.assignee_id, _parse_date(body.due_date), auth.user_id,
    )
    return _fmt_task(row)


# PATCH /tasks/{task_id}
@router.patch("/tasks/{task_id}", status_code=200)
async def update_task(
    task_id: str,
    body: UpdateTaskRequest,
    auth: AuthUser = Depends(require_auth),
    pool: Pool = Depends(get_pool),
):
    task_exists = await pool.fetchval(
        "SELECT EXISTS(SELECT 1 FROM tasks WHERE id = $1)", task_id
    )
    if not task_exists:
        raise HTTPException(status_code=404, detail={"error": "not found"})

    can_edit = await pool.fetchval(
        """
        SELECT EXISTS(
            SELECT 1 FROM tasks t
            JOIN projects p ON p.id = t.project_id
            WHERE t.id = $1 AND (p.owner_id = $2 OR t.creator_id = $2)
        )
        """,
        task_id, auth.user_id,
    )
    if not can_edit:
        raise HTTPException(status_code=403, detail={"error": "forbidden"})

    row = await pool.fetchrow(
        """
        UPDATE tasks
        SET title       = COALESCE($2, title),
            description = COALESCE($3, description),
            status      = COALESCE($4::task_status, status),
            priority    = COALESCE($5::task_priority, priority),
            assignee_id = COALESCE($6::uuid, assignee_id),
            due_date    = COALESCE($7::date, due_date),
            updated_at  = NOW()
        WHERE id = $1
        RETURNING id, title, description, status, priority,
                  project_id, assignee_id, due_date, creator_id, created_at, updated_at
        """,
        task_id,
        body.title, body.description,
        body.status, body.priority,
        body.assignee_id, _parse_date(body.due_date),
    )
    return _fmt_task(row)


# DELETE /tasks/{task_id}
@router.delete("/tasks/{task_id}", status_code=204)
async def delete_task(
    task_id: str,
    auth: AuthUser = Depends(require_auth),
    pool: Pool = Depends(get_pool),
):
    can_delete = await pool.fetchval(
        """
        SELECT EXISTS(
            SELECT 1 FROM tasks t
            JOIN projects p ON p.id = t.project_id
            WHERE t.id = $1 AND (p.owner_id = $2 OR t.creator_id = $2)
        )
        """,
        task_id, auth.user_id,
    )
    if not can_delete:
        # Distinguish 404 from 403
        task_exists = await pool.fetchval(
            "SELECT EXISTS(SELECT 1 FROM tasks WHERE id = $1)", task_id
        )
        if not task_exists:
            raise HTTPException(status_code=404, detail={"error": "not found"})
        raise HTTPException(status_code=403, detail={"error": "forbidden"})

    await pool.execute("DELETE FROM tasks WHERE id = $1", task_id)
