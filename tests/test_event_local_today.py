"""Event listings use the Yerevan calendar day, not the UTC server day."""
from __future__ import annotations

import unittest
from datetime import date, datetime, time, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1.admin_event_create import EventDraftCreateIn, create_event_draft
from app.database.base import Base
from app.database.models import Event, User
from app.services import activity_service, event_service
from app.services.activity_service import calendar_items, history_entries, list_events
from app.services.event_service import event_local_today, published_events
from app.utils.constants import EventStatus

# 01:58 on 1 December in Yerevan while the UTC server is still on 30 November.
AFTER_LOCAL_MIDNIGHT = datetime(2026, 11, 30, 21, 58, tzinfo=timezone.utc)


class _FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return AFTER_LOCAL_MIDNIGHT if tz is None else AFTER_LOCAL_MIDNIGHT.astimezone(tz)


class EventLocalTodayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False)

    async def asyncTearDown(self):
        await self.engine.dispose()

    def test_local_day_is_ahead_of_utc_between_midnight_and_four(self):
        self.assertEqual(event_local_today(AFTER_LOCAL_MIDNIGHT), date(2026, 12, 1))
        self.assertEqual(event_local_today(datetime(2026, 11, 30, 18, 50, tzinfo=timezone.utc)), date(2026, 11, 30))

    async def test_yesterdays_local_event_leaves_listings_after_local_midnight(self):
        async with self.factory() as session:
            user = User(telegram_id=100777, first_name="Local", role="participant")
            session.add(user)
            await session.flush()
            yesterday = Event(
                title="Yesterday noon", description="Test", event_date=date(2026, 11, 30),
                event_time=time(12, 0), location="Test", format="offline",
                status=EventStatus.PUBLISHED, created_by=user.id,
            )
            today = Event(
                title="Today evening", description="Test", event_date=date(2026, 12, 1),
                event_time=time(18, 0), location="Test", format="offline",
                status=EventStatus.PUBLISHED, created_by=user.id,
            )
            session.add_all([yesterday, today])
            await session.commit()

            with patch.object(event_service, "datetime", _FrozenDatetime):
                bot_titles = [event.title for event in await published_events(session)]
                app_titles = [event.title for event, _ in await list_events(session, user, "all")]
                calendar_dates = [item.date for item in await calendar_items(session, user)]

        self.assertEqual(bot_titles, ["Today evening"])
        self.assertEqual(app_titles, ["Today evening"])
        self.assertNotIn("2026-11-30", calendar_dates)

    async def test_task_due_later_tonight_stays_in_calendar_on_the_yerevan_day(self):
        # Due 23:00Z on 30 Nov = 03:00 on 1 Dec in Yerevan, one hour after the frozen clock.
        task = SimpleNamespace(id=7, title="Late task", deadline=datetime(2026, 11, 30, 23, 0))
        user = SimpleNamespace(id=1)
        with (
            patch.object(event_service, "datetime", _FrozenDatetime),
            patch.object(activity_service, "list_events", AsyncMock(return_value=[])),
            patch.object(activity_service, "list_tasks", AsyncMock(return_value=[task])),
        ):
            items = await calendar_items(None, user)
        self.assertEqual([(item.kind, item.date, item.time) for item in items], [("task", "2026-12-01", "03:00")])

    async def test_history_completed_task_deadline_uses_the_yerevan_day(self):
        # Same late-night UTC deadline must not show as 2026-11-30 in history.
        task = SimpleNamespace(
            id=8, title="Late completed", deadline=datetime(2026, 11, 30, 23, 0), points=5
        )
        user = SimpleNamespace(id=1)

        class _EmptyRows:
            def all(self):
                return []

        session = AsyncMock()
        session.execute = AsyncMock(return_value=_EmptyRows())
        session.scalars = AsyncMock(return_value=_EmptyRows())
        with patch.object(activity_service, "list_tasks", AsyncMock(return_value=[task])):
            entries = await history_entries(session, user)

        self.assertEqual(
            [(entry.kind, entry.title, entry.date) for entry in entries if entry.kind == "task_completed"],
            [("task_completed", "Late completed", "2026-12-01")],
        )

    async def test_new_admin_draft_defaults_to_the_yerevan_day(self):
        # The Mini App quick and wizard flows take the date from this draft as-is.
        async with self.factory() as session:
            admin = User(telegram_id=100778, first_name="Admin", role="admin")
            session.add(admin)
            await session.flush()
            for mode in ("quick", "wizard"):
                with self.subTest(mode=mode), patch.object(event_service, "datetime", _FrozenDatetime):
                    draft = await create_event_draft(admin, session, EventDraftCreateIn(creation_mode=mode))
                    self.assertEqual(draft.event_date, "2026-12-01")


if __name__ == "__main__":
    unittest.main()
