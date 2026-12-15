"""Audit r2 #10: only one instance runs the scheduler during a Render deploy."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from app import scheduler_leader


def _engine(dialect: str, lock_results: list[bool]):
    conn = SimpleNamespace(
        scalar=AsyncMock(side_effect=lock_results),
        commit=AsyncMock(),
        close=AsyncMock(),
    )
    engine = SimpleNamespace(
        dialect=SimpleNamespace(name=dialect),
        connect=AsyncMock(return_value=conn),
    )
    return engine, conn


def test_waits_for_lock_then_starts_once() -> None:
    scheduler = MagicMock()
    engine, conn = _engine("postgresql", [False, False, True])
    held = asyncio.run(
        scheduler_leader.run_scheduler_when_leader(scheduler, engine, poll_seconds=0)
    )
    assert held is conn
    assert conn.scalar.await_count == 3
    scheduler.start.assert_called_once()
    conn.close.assert_not_awaited()  # lock must stay held


def test_not_started_while_other_instance_holds_lock() -> None:
    scheduler = MagicMock()
    engine, conn = _engine("postgresql", [False] * 1000)

    async def run():
        task = asyncio.create_task(
            scheduler_leader.run_scheduler_when_leader(scheduler, engine, poll_seconds=0.001)
        )
        await asyncio.sleep(0.05)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    asyncio.run(run())
    scheduler.start.assert_not_called()
    conn.close.assert_awaited_once()


def test_sqlite_starts_without_lock() -> None:
    scheduler = MagicMock()
    engine, _ = _engine("sqlite", [])
    assert asyncio.run(scheduler_leader.run_scheduler_when_leader(scheduler, engine)) is None
    scheduler.start.assert_called_once()
    engine.connect.assert_not_awaited()
