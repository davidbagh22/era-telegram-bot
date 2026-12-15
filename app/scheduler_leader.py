"""Run the APScheduler jobs on one instance only.

Render briefly runs the old and the new instance together during a deploy,
and each one used to start its own scheduler, so a reminder, digest or
broadcast due in that window could fire twice (audit r2 #10). The scheduler
now starts only after this process holds a PostgreSQL session advisory lock
on a dedicated connection. The lock is released when that connection closes,
i.e. when the old instance stops, and the new one takes over within seconds.
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

logger = logging.getLogger(__name__)

SCHEDULER_LOCK_KEY = 7_202_612_160_001
POLL_SECONDS = 5.0


async def run_scheduler_when_leader(
    scheduler, engine: AsyncEngine, *, poll_seconds: float = POLL_SECONDS
) -> AsyncConnection | None:
    """Start ``scheduler`` once this process is the leader.

    Returns the connection that holds the lock (keep it open; close it on
    shutdown), or ``None`` when no lock is needed (non-PostgreSQL).
    """
    if engine.dialect.name != "postgresql":
        scheduler.start()
        return None
    conn = await engine.connect()
    try:
        waited = False
        while True:
            acquired = await conn.scalar(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": SCHEDULER_LOCK_KEY}
            )
            # A plain SELECT opens a transaction; end it so the connection
            # does not sit "idle in transaction" while it holds the lock.
            await conn.commit()
            if acquired:
                break
            if not waited:
                logger.info("Scheduler lock held by another instance; waiting")
                waited = True
            await asyncio.sleep(poll_seconds)
        scheduler.start()
        logger.info("Scheduler lock acquired; scheduler started")
        return conn
    except BaseException:
        await conn.close()
        raise
