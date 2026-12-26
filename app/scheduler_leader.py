"""Run the APScheduler jobs on one instance only.

Render briefly runs the old and the new instance together during a deploy,
and each one used to start its own scheduler, so a reminder, digest or
broadcast due in that window could fire twice (audit r2 #10). Jobs now run
only while this process holds a PostgreSQL session advisory lock on a
dedicated connection. A supervisor keeps checking that connection: if it is
lost, the lock is gone too, so jobs are paused at once and the supervisor
reconnects and competes for the lock again. Transient database errors never
end the supervisor.
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

logger = logging.getLogger(__name__)

SCHEDULER_LOCK_KEY = 7_202_612_160_001
POLL_SECONDS = 5.0


def _run_jobs(scheduler) -> None:
    if not scheduler.running:
        scheduler.start()
    else:
        scheduler.resume()


def _pause_jobs(scheduler) -> None:
    if scheduler.running:
        scheduler.pause()


async def supervise_scheduler(
    scheduler, engine: AsyncEngine, *, poll_seconds: float = POLL_SECONDS
) -> None:
    """Run ``scheduler`` only while this process holds the leader lock.

    Runs until cancelled. Non-PostgreSQL engines (tests, e2e) start at once.
    """
    if engine.dialect.name != "postgresql":
        _run_jobs(scheduler)
        return
    while True:
        conn = None
        leading = False
        try:
            conn = await engine.connect()
            while True:
                if not leading:
                    acquired = await conn.scalar(
                        text("SELECT pg_try_advisory_lock(:key)"), {"key": SCHEDULER_LOCK_KEY}
                    )
                    if acquired:
                        leading = True
                        _run_jobs(scheduler)
                        logger.info("Scheduler lock acquired; jobs running")
                else:
                    # Session still alive means the lock is still ours.
                    await conn.scalar(text("SELECT 1"))
                # End the implicit transaction so the session never sits
                # "idle in transaction" while it holds the lock.
                await conn.commit()
                await asyncio.sleep(poll_seconds)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — any DB error: step down and retry
            if leading:
                _pause_jobs(scheduler)
                leading = False
            logger.warning("Scheduler leader connection lost; pausing jobs")
            await asyncio.sleep(poll_seconds)
        finally:
            if leading:
                _pause_jobs(scheduler)
            if conn is not None:
                try:
                    # A session-level advisory lock survives pool rollback.
                    # This dedicated connection ends only on failure or stop.
                    try:
                        await conn.invalidate()
                    finally:
                        await conn.close()
                except Exception:  # noqa: BLE001 — already broken
                    logger.debug("closing scheduler lock connection failed", exc_info=True)
