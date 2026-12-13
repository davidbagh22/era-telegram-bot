"""GET /events must batch-load card data (no N+1) and not load poster blobs."""
from __future__ import annotations

import tempfile
import unittest
from datetime import date, time, timedelta
from pathlib import Path

from sqlalchemy import event as sa_event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1.events import _load_event_card_context, _to_event_out
from app.database.base import Base
from app.database.event_experience import EventExperience
from app.database.models import Event, EventRegistration, User
from app.utils.constants import ApplicationStatus, EventStatus, RegistrationStatus, Role


class EventsListBatchLoadTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.engine = create_async_engine("sqlite+aiosqlite:///" + str(Path(self.tmp.name) / "t.db"))
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False)
        self.statements = 0

        def _count(*_args, **_kwargs) -> None:
            self.statements += 1

        sa_event.listen(self.engine.sync_engine, "before_cursor_execute", _count)

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()
        self.tmp.cleanup()

    async def _seed(self, n: int) -> None:
        async with self.factory() as session:
            users = [
                User(telegram_id=1000 + i, first_name=f"U{i}", role=Role.PARTICIPANT,
                     application_status=ApplicationStatus.APPROVED, is_blocked=False, is_archived=False)
                for i in range(n + 1)
            ]
            session.add_all(users)
            await session.flush()
            for i in range(n):
                ev = Event(title=f"E{i}", description="d", event_date=date.today() + timedelta(days=3),
                           event_time=time(18, 0), location="HQ", format="offline",
                           participant_limit=10 if i % 2 else None,
                           status=EventStatus.REGISTRATION_OPEN, created_by=users[i].id)
                session.add(ev)
                await session.flush()
                if i % 2 == 0:
                    session.add(EventExperience(event_id=ev.id, short_description="s",
                                                poster_bytes=b"x" * 10 if i % 4 == 0 else None))
                session.add(EventRegistration(event_id=ev.id, user_id=users[n].id,
                                              status=RegistrationStatus.REGISTERED))
            await session.commit()

    async def _render(self, batch: bool) -> tuple[list[dict], int]:
        from sqlalchemy import select

        async with self.factory() as session:
            viewer = await session.scalar(select(User).order_by(User.id.desc()))
            events = list((await session.scalars(select(Event).order_by(Event.id))).all())
            self.statements = 0
            ctx = await _load_event_card_context(session, events) if batch else None
            cards = [(await _to_event_out(session, ev, None, viewer, ctx)).model_dump() for ev in events]
            return cards, self.statements

    async def test_batch_matches_per_event_and_query_count_is_constant(self) -> None:
        await self._seed(8)
        single, single_queries = await self._render(batch=False)
        batched, batched_queries = await self._render(batch=True)
        self.assertEqual(batched, single)
        self.assertLessEqual(batched_queries, 4)  # experiences, posters, counts, creators
        self.assertGreater(single_queries, batched_queries)
        self.assertTrue(any(card["poster_url"] for card in batched))
        self.assertEqual(batched[1]["registered_count"], 1)
        self.assertEqual(batched[1]["available_places"], "9")


if __name__ == "__main__":
    unittest.main()
