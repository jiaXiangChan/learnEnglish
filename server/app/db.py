"""PostgreSQL 连接池（asyncpg）。"""

from __future__ import annotations

import asyncpg

from .config import get_settings

_pool: asyncpg.Pool | None = None


async def init_pool() -> None:
    global _pool
    _pool = await asyncpg.create_pool(get_settings().database_url, min_size=1, max_size=5)


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("连接池未初始化")
    return _pool


async def healthcheck() -> bool:
    try:
        return bool(await pool().fetchval("SELECT 1"))
    except Exception:
        return False
