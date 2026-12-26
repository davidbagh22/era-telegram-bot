"""Synthetic registration and export regressions, no network or production DB."""
import sqlite3
import os
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from app.services import event_owner_export_service as export
from app.services import event_service as events
from app.services.event_registration_policy import registration_is_closed
from app.utils.constants import EventStatus, RegistrationStatus


@patch.dict(os.environ, {"ERA27_EVENT_END":"1", "ERA27_REJOIN":"1"})
class EventRegressions(IsolatedAsyncioTestCase):
    def test_midnight_boundary_and_overnight_end(self):
        event = SimpleNamespace(event_date=date(2027, 1, 3), event_time=time(23))
        midnight = datetime(2027, 1, 3, 20, tzinfo=timezone.utc)
        self.assertFalse(registration_is_closed(None, event=event, now=midnight - timedelta(seconds=1)))
        self.assertTrue(registration_is_closed(None, event=event, now=midnight))
        rich = SimpleNamespace(end_time=time(2), registration_close_at=None)
        self.assertFalse(registration_is_closed(rich, event=event, now=midnight))
        self.assertTrue(registration_is_closed(rich, event=event, now=midnight + timedelta(hours=2)))
        rich.registration_close_at = midnight.replace(tzinfo=None)
        self.assertTrue(registration_is_closed(rich, event=event, now=midnight))

    async def test_stale_join_rejected_before_award(self):
        event = SimpleNamespace(id=12, event_date=date(2001, 1, 1), event_time=time(16),
                                status=EventStatus.REGISTRATION_OPEN, participant_limit=None)
        session = AsyncMock()
        session.get.return_value = None
        session.scalar.side_effect = [event, None]
        with patch.object(events.anniversary, "is_public_anniversary", return_value=False), \
             patch.object(events, "award_event_registration", new_callable=AsyncMock) as award, \
             patch.object(events, "audit", new_callable=AsyncMock):
            self.assertEqual(await events.register_for_event(session, event, 2), (None, "closed"))
            award.assert_not_awaited()
            session.flush.assert_not_awaited()

    async def test_promote_by_latest_entry_then_id(self):
        event = SimpleNamespace(id=12, event_date=date(2099, 1, 1), participant_limit=1)
        session = AsyncMock()
        session.scalar.side_effect = [event, None]
        session.get.return_value = None
        with patch.object(events.anniversary, "is_public_anniversary", return_value=False), \
             patch.object(events, "available_places", new=AsyncMock(return_value="1")):
            await events.promote_waitlist(session, event)
        query = str(session.scalar.await_args.args[0].compile(compile_kwargs={"literal_binds":True}))
        order = query.split("ORDER BY ", 1)[1].split("LIMIT", 1)[0].strip()
        # A left, B stayed, A rejoined. A's row is older but its queue entry is newer.
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE event_registrations (id INTEGER, created_at INTEGER, user_id INTEGER, event_id INTEGER)")
        db.executemany("INSERT INTO event_registrations VALUES (?, ?, ?, ?)", [(1, 1, 1, 12), (2, 2, 2, 12)])
        db.execute("CREATE TABLE audit_logs(actor_id INTEGER, entity_id INTEGER, entity_type TEXT, action TEXT, created_at INTEGER)")
        db.executemany("INSERT INTO audit_logs VALUES (?,12,'event','event.waitlisted',?)", [(1,1),(2,2),(1,3)])
        first = db.execute(f"SELECT id FROM event_registrations ORDER BY {order} LIMIT 1").fetchone()
        self.assertEqual(first, (2,))

    def test_caption_uses_export_snapshot(self):
        added = (SimpleNamespace(signup={"full_name": "Test"}, status=RegistrationStatus.WAITLIST), None)
        rows = [added] + [(SimpleNamespace(status=status), None) for status in (
            RegistrationStatus.REGISTERED, RegistrationStatus.WILL_COME,
            RegistrationStatus.ATTENDED, RegistrationStatus.CANCELLED,
        )]
        caption = export._caption(SimpleNamespace(title="ERA"), [added], rows)
        self.assertEqual(
            caption, "📋 ERA\nДобавлен: Test (лист ожидания)\nЗарегистрировано: 3\nВ листе ожидания: 1"
        )
