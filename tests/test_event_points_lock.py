from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.services import event_registration_service as svc


def _session(dialect: str):
    return SimpleNamespace(
        bind=SimpleNamespace(dialect=SimpleNamespace(name=dialect)),
        execute=AsyncMock(),
        scalar=AsyncMock(return_value=None),
    )


class EventPointsLockTests(unittest.IsolatedAsyncioTestCase):
    """Attendance paths pay under different idempotency keys, so visit points
    must be serialized per (event, user) with a transaction advisory lock."""

    async def test_postgres_takes_same_lock_for_same_event_and_user(self) -> None:
        a, b = _session("postgresql"), _session("postgresql")
        await svc.event_points_already_awarded(a, event_id=7, user_id=3, lock=True)
        await svc.event_points_already_awarded(b, event_id=7, user_id=3, lock=True)
        sql, params = a.execute.await_args.args
        self.assertIn("pg_advisory_xact_lock", str(sql))
        self.assertEqual(params, b.execute.await_args.args[1])

    async def test_different_user_gets_different_lock(self) -> None:
        a, b = _session("postgresql"), _session("postgresql")
        await svc.lock_event_points(a, event_id=7, user_id=3)
        await svc.lock_event_points(b, event_id=7, user_id=4)
        self.assertNotEqual(a.execute.await_args.args[1], b.execute.await_args.args[1])

    async def test_no_lock_without_flag_or_on_sqlite(self) -> None:
        pg, lite = _session("postgresql"), _session("sqlite")
        await svc.event_points_already_awarded(pg, event_id=7, user_id=3)
        await svc.event_points_already_awarded(lite, event_id=7, user_id=3, lock=True)
        pg.execute.assert_not_awaited()
        lite.execute.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
