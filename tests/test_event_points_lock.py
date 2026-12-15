from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from sqlalchemy.dialects import postgresql

from app.services import event_registration_service as svc


def _session():
    return SimpleNamespace(execute=AsyncMock(), scalar=AsyncMock(return_value=None))


class EventPointsLockTests(unittest.IsolatedAsyncioTestCase):
    """Attendance paths pay under different idempotency keys, so visit points
    are serialized per (event, user) by locking that registration row — the
    same row every path writes, so lock order is always the same."""

    def test_lock_is_row_lock_on_this_registration(self) -> None:
        sql = str(
            svc.event_points_lock_statement(event_id=7, user_id=3).compile(
                dialect=postgresql.dialect()
            )
        )
        self.assertIn("FROM event_registrations", sql)
        self.assertIn("FOR UPDATE", sql)
        self.assertNotIn("advisory", sql)

    async def test_flag_takes_lock_before_ledger_check(self) -> None:
        session = _session()
        await svc.event_points_already_awarded(session, event_id=7, user_id=3, lock=True)
        session.execute.assert_awaited_once()
        session.scalar.assert_awaited_once()

    async def test_no_lock_without_flag(self) -> None:
        session = _session()
        await svc.event_points_already_awarded(session, event_id=7, user_id=3)
        session.execute.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
