"""Keep aiogram dialogues in the main database instead of a paid Redis.

``DatabaseKeyValue`` implements the few Redis commands the bot uses, so aiogram's
``RedisStorage`` and the session-revocation code keep their exact key format and
semantics, and the old Redis contents can be copied over key by key.
"""
from __future__ import annotations

import logging
import time

from aiogram.fsm.storage.redis import RedisStorage
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

logger = logging.getLogger(__name__)

IMPORT_MARKER = "era:fsm:imported_from_redis"
IMPORT_PATTERNS = ("fsm:*", "era:session:*")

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

    async def prepare(self, redis_url: str) -> None:
        """Drop expired markers and, on the first start only, copy the old Redis.

        A failed copy aborts startup: Render then keeps the previous instance
        serving, and no dialogue is lost. Once the marker is stored, Redis is
        never contacted again and can be deleted.
        """
        async with self.redis.engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM key_value_entries WHERE expires_at_ms <= :now"), {"now": _now_ms()}
            )
        if await self.redis.get(IMPORT_MARKER) is not None:
            return

        source = Redis.from_url(
            redis_url, decode_responses=True, socket_connect_timeout=5, socket_timeout=5
        )
        rows = []
        try:
            for pattern in IMPORT_PATTERNS:
                async for key in source.scan_iter(match=pattern, count=500):
                    if key.endswith(":lock"):
                        continue
                    value = await source.get(key)
                    if value is None:
                        continue
                    ttl = await source.pttl(key)
                    rows.append({"key": key, "value": value, "expires": _now_ms() + ttl if ttl > 0 else None})
        finally:
            await source.aclose()

        async with self.redis.engine.begin() as conn:
            if rows:
                await conn.execute(_UPSERT, rows)
            await conn.execute(
                _UPSERT, {"key": IMPORT_MARKER, "value": str(_now_ms()), "expires": None}
            )
        logger.info("Bot dialogues copied from Redis to the database: keys=%s", len({r["key"] for r in rows}))
