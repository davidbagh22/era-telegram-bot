"""One-time move of bot dialogues between Redis and the main database.

Temporary: delete this module (and its call in ``webapp.lifespan``) together
with the Redis instance. ``FSM_STORAGE_MODE`` picks the direction:

* ``database``: copy Redis once, then for a few minutes follow the writes of the
  previous instance, which Render keeps serving until the new one is ready;
* ``redis`` after ``database``: copy everything back, so a rollback keeps dialogues.
"""
from __future__ import annotations

import asyncio
import logging
import time

from aiogram.fsm.storage.redis import RedisStorage
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.services.fsm_database_storage import DatabaseStorage

logger = logging.getLogger(__name__)

MARKER = "era:fsm:imported_from_redis"
PATTERNS = ("fsm:*", "era:session:*")
CATCH_UP_SECONDS = 600
CATCH_UP_PAUSE = 3.0

_INSERT = text(
    "INSERT INTO key_value_entries (key, value, expires_at_ms) VALUES (:key, :value, :expires) "
    "ON CONFLICT (key) DO NOTHING"
)
_UPDATE = text(
    "UPDATE key_value_entries SET value = :value, expires_at_ms = :expires "
    "WHERE key = :key AND value = :seen"
)
_DELETE = text("DELETE FROM key_value_entries WHERE key = :key AND value = :seen")

Snapshot = dict[str, tuple[str, int | None]]


def _now_ms() -> int:
    return int(time.time() * 1000)


def _connect(redis_url: str) -> Redis:
    return Redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=5, socket_timeout=5)


async def _keys(source: Redis) -> list[str]:
    found = {key for pattern in PATTERNS async for key in source.scan_iter(match=pattern, count=500)}
    return sorted(key for key in found if not key.endswith(":lock"))


async def _read(source: Redis) -> Snapshot:
    keys = await _keys(source)
    result: Snapshot = {}
    for start in range(0, len(keys), 500):
        chunk = keys[start:start + 500]
        async with source.pipeline(transaction=True) as pipe:
            pipe.mget(chunk)
            for key in chunk:
                pipe.pttl(key)
            values, *ttls = await pipe.execute()
        for key, value, ttl in zip(chunk, values, ttls, strict=True):
            if value is not None:
                result[key] = (value, _now_ms() + ttl if ttl > 0 else None)
    return result


async def _apply_changes(engine: AsyncEngine, seen: Snapshot, current: Snapshot) -> int:
    """Replay what the previous instance changed, unless this one changed it too."""
    changed = 0
    async with engine.begin() as conn:
        for key in seen.keys() | current.keys():
            old, new = seen.get(key), current.get(key)
            if old and new and old[0] == new[0]:
                continue
            params: dict[str, object] = {"key": key}
            if new:
                params |= {"value": new[0], "expires": new[1]}
            if old:
                params["seen"] = old[0]
            statement = _DELETE if new is None else _UPDATE if old else _INSERT
            changed += (await conn.execute(statement, params)).rowcount
    return changed


async def _catch_up(engine: AsyncEngine, redis_url: str, seen: Snapshot) -> None:
    source = _connect(redis_url)
    deadline = time.monotonic() + CATCH_UP_SECONDS
    total = 0
    try:
        while time.monotonic() < deadline:
            await asyncio.sleep(CATCH_UP_PAUSE)
            try:
                current = await _read(source)
                total += await _apply_changes(engine, seen, current)
                seen = current
            except Exception as exc:  # noqa: BLE001 - the next round retries
                logger.warning("Dialogue catch-up round failed: %s", type(exc).__name__)
        logger.info("Dialogue catch-up from Redis finished: changes=%s", total)
    finally:
        await source.aclose()


async def _copy_to_database(engine: AsyncEngine, redis_url: str) -> Snapshot:
    source = _connect(redis_url)
    try:
        snapshot = await _read(source)
    finally:
        await source.aclose()
    rows = [{"key": key, "value": value, "expires": expires} for key, (value, expires) in snapshot.items()]
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM key_value_entries"))
        if rows:
            await conn.execute(_INSERT, rows)
    logger.info("Bot dialogues copied from Redis to the database: keys=%s", len(snapshot))
    return snapshot


async def confirm_database_move(engine: AsyncEngine) -> None:
    """Called once startup has succeeded; until then a retry copies Redis afresh."""
    async with engine.begin() as conn:
        await conn.execute(_INSERT, {"key": MARKER, "value": str(_now_ms()), "expires": None})


async def _copy_to_redis(engine: AsyncEngine, redis_url: str) -> None:
    async with engine.connect() as conn:
        rows = (await conn.execute(
            text("SELECT key, value, expires_at_ms FROM key_value_entries WHERE key <> :marker"),
            {"marker": MARKER},
        )).all()
    target = _connect(redis_url)
    try:
        stale = await _keys(target)
        async with target.pipeline(transaction=True) as pipe:
            if stale:
                pipe.delete(*stale)
            for key, value, expires in rows:
                left = None if expires is None else expires - _now_ms()
                if left is None or left > 0:
                    pipe.set(key, value, px=left)
            await pipe.execute()
    finally:
        await target.aclose()
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM key_value_entries"))
    logger.info("Bot dialogues copied back from the database to Redis: keys=%s", len(rows))


async def migrate_dialogues(storage: object, engine: AsyncEngine, redis_url: str) -> asyncio.Task | None:
    """Move dialogues if the storage mode changed since the last start.

    A failed copy aborts startup: Render then keeps the previous instance
    serving. Once the database copy is done, Redis is not needed to start.
    """
    to_database = isinstance(storage, DatabaseStorage)
    if not to_database and not isinstance(storage, RedisStorage):
        return None
    async with engine.begin() as conn:
        if to_database:
            await conn.execute(
                text("DELETE FROM key_value_entries WHERE expires_at_ms <= :now"), {"now": _now_ms()}
            )
        moved = await conn.scalar(text("SELECT 1 FROM key_value_entries WHERE key = :key"), {"key": MARKER})
    if to_database and not moved:
        seen = await _copy_to_database(engine, redis_url)
        return asyncio.create_task(_catch_up(engine, redis_url, seen), name="dialogue-catch-up")
    if not to_database and moved:
        await _copy_to_redis(engine, redis_url)
    return None
