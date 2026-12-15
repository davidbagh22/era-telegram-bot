"""Audit r2 #10: scheduled jobs run on one instance only, and a leader that
loses its lock session stops running jobs before anyone else can start."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app import scheduler_leader


class FakeScheduler:
    def __init__(self):
        self.running = False
        self.paused = False
        self.events: list[str] = []

    def start(self):
        self.running = True
        self.events.append("start")

    def pause(self):
        self.paused = True
        self.events.append("pause")

    def resume(self):
        self.paused = False
        self.events.append("resume")


def _conn(results):
    return SimpleNamespace(
        scalar=AsyncMock(side_effect=results), commit=AsyncMock(), close=AsyncMock()
    )


def _engine(dialect, conns):
    return SimpleNamespace(
        dialect=SimpleNamespace(name=dialect), connect=AsyncMock(side_effect=conns)
    )


async def _run_for(coro, seconds=0.05):
    task = asyncio.create_task(coro)
    await asyncio.sleep(seconds)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


def test_waits_for_lock_then_starts() -> None:
    sched = FakeScheduler()
    conn = _conn([False, False, True] + [1] * 1000)
    asyncio.run(_run_for(scheduler_leader.supervise_scheduler(
        sched, _engine("postgresql", [conn]), poll_seconds=0.001)))
    assert sched.events[0] == "start"
    conn.close.assert_awaited()


def test_not_started_while_other_instance_holds_lock() -> None:
    sched = FakeScheduler()
    conn = _conn([False] * 10000)
    asyncio.run(_run_for(scheduler_leader.supervise_scheduler(
        sched, _engine("postgresql", [conn]), poll_seconds=0.001)))
    assert sched.events == []


def test_lost_session_pauses_jobs_then_reacquires() -> None:
    sched = FakeScheduler()
    first = _conn([True, 1, ConnectionError("gone")])
    second = _conn([True] + [1] * 1000)
    asyncio.run(_run_for(scheduler_leader.supervise_scheduler(
        sched, _engine("postgresql", [first, second]), poll_seconds=0.001)))
    assert sched.events[:3] == ["start", "pause", "resume"]


def test_transient_error_before_lock_is_retried() -> None:
    sched = FakeScheduler()
    engine = _engine("postgresql", [OSError("db down"), _conn([True] + [1] * 1000)])
    asyncio.run(_run_for(scheduler_leader.supervise_scheduler(
        sched, engine, poll_seconds=0.001)))
    assert sched.events and sched.events[0] == "start"


def test_sqlite_starts_without_lock() -> None:
    sched = FakeScheduler()
    engine = _engine("sqlite", [])
    asyncio.run(scheduler_leader.supervise_scheduler(sched, engine))
    assert sched.events == ["start"]
    engine.connect.assert_not_awaited()
