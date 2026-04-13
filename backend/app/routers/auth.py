from __future__ import annotations

import math
from typing import Optional

from asyncpg import Pool, UniqueViolationError
from fastapi import APIRouter, Depends, HTTPException, Request
import bcrypt

from app.auth import create_access_token
from app.db import get_pool
from app.middleware import AuthUser, require_auth
from app.schemas import LoginRequest, RegisterRequest

router = APIRouter(prefix="/auth", tags=["auth"])


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def _verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())


def _ceil_div(a: int, b: int) -> int:
    return math.ceil(a / b) if b else 0


# POST /auth/register
@router.post("/register", status_code=201)
async def register(body: RegisterRequest, pool: Pool = Depends(get_pool)):
    hashed = _hash_password(body.password)
    try:
        row = await pool.fetchrow(
            """
            INSERT INTO users(name, email, password_hash)
            VALUES($1, $2, $3)
            RETURNING id, name, email, created_at
            """,
            body.name, body.email, hashed,
        )
    except UniqueViolationError:
        raise HTTPException(
            status_code=400,
            detail={"error": "validation failed", "fields": {"email": "already in use"}},
        )

    token = create_access_token(str(row["id"]), row["email"])
    return {
        "token": token,
        "user": {
            "id": str(row["id"]),
            "name": row["name"],
            "email": row["email"],
            "created_at": row["created_at"],
        },
    }


# POST /auth/login
@router.post("/login", status_code=200)
async def login(body: LoginRequest, pool: Pool = Depends(get_pool)):
    row = await pool.fetchrow(
        "SELECT id, name, email, password_hash, created_at FROM users WHERE email = lower($1)",
        body.email,
    )
    if not row or not _verify_password(body.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail={"error": "unauthorized"})

    token = create_access_token(str(row["id"]), row["email"])
    return {
        "token": token,
        "user": {
            "id": str(row["id"]),
            "name": row["name"],
            "email": row["email"],
            "created_at": row["created_at"],
        },
    }
