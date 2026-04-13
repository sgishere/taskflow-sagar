import asyncpg
from asyncpg import Pool
from typing import Optional
from app import config

_pool: Optional[Pool] = None


async def get_pool() -> Pool:
    global _pool
    if _pool is None or _pool._closed:
        _pool = await asyncpg.create_pool(config.DATABASE_URL, min_size=2, max_size=10)
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool:
        await _pool.close()
        _pool = None
