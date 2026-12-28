"""Recruitment outbox regressions. SQLite only, no Telegram calls."""
import unittest
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base
from app.database.models import User
from app.database.recruitment_2027 import RecruitmentCampaign, RecruitmentDelivery
from app.services import recruitment_2027 as r

CLOSE = datetime(2026, 12, 30, 16, tzinfo=timezone.utc)
NOW = CLOSE - timedelta(hours=1)
LINK = {"buttons": [[{"text": "Apply", "url": "https://t.me/{bot}?start=apply"}]]}


class RecruitmentQueueTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        switches = patch.dict(os.environ, {"ERA27_RECOVERY":"1", "ERA27_INVITE_END":"1"})
        switches.start()
        self.addCleanup(switches.stop)
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.factory = async_sessionmaker(engine, expire_on_commit=False)
        self.settings = SimpleNamespace(recruitment_2027_delivery_enabled=True,
                                        recruitment_2027_chair_delivery_enabled=False,
                                        goals_2027_reminders_enabled=False, bot_username="")
        self.bot = SimpleNamespace(me=AsyncMock(return_value=SimpleNamespace(username="example_bot")))
        sender = patch("app.services.notification_service.safe_send_once", new_callable=AsyncMock)
        self.send = sender.start()
        self.addCleanup(sender.stop)
        self.send.return_value = SimpleNamespace(sent=True, error_code=None)
        async with self.factory() as db:
            db.add(User(id=1, telegram_id=901, first_name="Test", application_status="approved"))
            db.add(RecruitmentCampaign(id=1, created_by=1, preview_key="key", positions=["press"],
                                       opens=NOW - timedelta(days=2), closes=CLOSE,
                                       review_until=CLOSE + timedelta(days=7)))
            await db.commit()

    async def add(self, key, kind="invite", **kwargs):
        async with self.factory() as db:
            db.add(RecruitmentDelivery(campaign_id=1, delivery_key=key, chat_id=901, kind=kind, text="Test", **kwargs))
            await db.commit()

    async def states(self):
        async with self.factory() as db:
            return dict((await db.execute(select(RecruitmentDelivery.delivery_key, RecruitmentDelivery.status))).all())

    async def run_queue(self, now=NOW):
        return await r.deliver_due(self.factory, self.bot, self.settings, now=now)

    async def test_lookup_failure_defers_only_unsent_link(self):
        await self.add("link", "group", payload=LINK)
        await self.add("plain")
        self.bot.me.side_effect = TimeoutError()
        self.assertEqual(await self.run_queue(), 1)
        self.assertEqual(await self.states(), {"link": "queued", "plain": "sent"})
        self.bot.me.side_effect = None
        self.assertEqual(await self.run_queue(), 1)
        self.assertEqual(await self.run_queue(), 0)
        self.assertEqual(self.send.await_count, 2)

    async def test_deadline_blocks_invites_but_not_decisions(self):
        await self.add("invite")
        await self.add("group", "group", payload=LINK)
        await self.add("decision", "decision")
        self.assertEqual(await self.run_queue(CLOSE), 1)
        self.assertEqual(await self.states(), {"invite": "cancelled", "group": "cancelled", "decision": "sent"})
        self.assertEqual(self.send.await_count, 1)
        self.bot.me.assert_not_awaited()

    async def test_stale_claim_is_never_replayed(self):
        await self.add("stale", status="sending", updated_at=NOW - r.STUCK_AFTER - timedelta(seconds=1))
        await self.add("live", status="sending", updated_at=NOW)
        self.assertEqual(await self.run_queue(), 0)
        self.assertEqual(await self.states(), {"stale": "uncertain", "live": "sending"})
        self.assertEqual(await self.run_queue(), 0)
        self.send.assert_not_awaited()

    async def test_shutdown_leaves_unstarted_messages_queued(self):
        from asyncio import CancelledError
        await self.add("first")
        await self.add("second")
        self.send.side_effect = CancelledError()
        with self.assertRaises(CancelledError):
            await self.run_queue()
        self.assertEqual(await self.states(), {"first": "sending", "second": "queued"})


    async def test_unavailable_lookup_does_not_starve_next_page(self):
        await self.add("link", "group", payload=LINK)
        await self.add("plain", "decision")
        self.bot.me.side_effect = TimeoutError()
        self.assertEqual(await r.deliver_due(self.factory,self.bot,self.settings,limit=1,now=NOW), 1)
        self.assertEqual(await self.states(), {"link":"queued","plain":"sent"})

    async def test_no_recovery_without_permission(self):
        await self.add("stale",status="sending",updated_at=NOW-timedelta(days=2))
        with patch.dict(os.environ, {"ERA27_RECOVERY":"0"}):
            await self.run_queue()
        self.assertEqual(await self.states(), {"stale":"sending"})
