"""Keep aiogram dialogues in the main database instead of a paid Redis.

``DatabaseKeyValue`` implements the few Redis commands the bot uses, so aiogram's
``RedisStorage`` and the session-revocation code keep their exact key format and
semantics, and the old Redis contents can be copied over key by key.
"""
from __future__ import annotations

import time

from aiogram.fsm.storage.redis import RedisStorage
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

_UPSERT = text(
    "INSERT INTO key_value_entries (key, value, expires_at_ms) VALUES (:key, :value, :expires) "
    "ON CONFLICT (key) DO UPDATE SET value = excluded.value, expires_at_ms = excluded.expires_at_ms"
)
_SELECT = text(
    "SELECT value FROM key_value_entries "
    "WHERE key = :key AND (expires_at_ms IS NULL OR expires_at_ms > :now)"
)


def _now_ms() -> int:
    return int(time.time() * 1000)


class DatabaseKeyValue:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def get(self, key: str) -> str | None:
        async with self.engine.connect() as conn:
            return await conn.scalar(_SELECT, {"key": key, "now": _now_ms()})

    async def set(self, key: str, value: object, ex: int | None = None) -> None:
        expires = _now_ms() + ex * 1000 if ex is not None else None
        async with self.engine.begin() as conn:
            await conn.execute(_UPSERT, {"key": key, "value": str(value), "expires": expires})

    async def delete(self, key: str) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(text("DELETE FROM key_value_entries WHERE key = :key"), {"key": key})

    async def aclose(self, close_connection_pool: bool | None = None) -> None:
        await self.engine.dispose()


class DatabaseStorage(RedisStorage):
    """aiogram storage over ``DatabaseKeyValue``.

    Handlers touch the dialogue while holding their own connection from the main
    pool. A separate small pool keeps a burst of updates from deadlocking on it.
    """

    redis: DatabaseKeyValue

    @classmethod
    def from_database_url(cls, database_url: str) -> "DatabaseStorage":
        options = {} if database_url.startswith("sqlite") else {"pool_size": 3, "max_overflow": 2}
        engine = create_async_engine(
            database_url, pool_pre_ping=True, hide_parameters=True, **options
        )
        return cls(redis=DatabaseKeyValue(engine))
