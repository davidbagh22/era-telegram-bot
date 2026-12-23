from __future__ import annotations

import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import Settings
from app.database.base import Base
from app.database.models import AuditLog, User
from app.services import owner_supervision_service as svc


class OwnerSupervisionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False)
        self.settings = Settings(
            bot_token="1234567890:test-token",
            event_registration_owner_telegram_id=100,
            owner_supervised_admin_telegram_ids=[200],
        )

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()

    async def test_only_supervised_admin_actions_reach_owner_once(self) -> None:
        async with self.factory() as session:
            owner = User(telegram_id=100, first_name="Давид", role="admin")
            elena = User(telegram_id=200, first_name="Елена", last_name="Карапетян", role="admin")
            session.add_all([owner, elena])
            await session.flush()
            session.add(AuditLog(actor_id=elena.id, action="user.approved", entity_type="user", entity_id=1))
            await session.commit()

        sender = AsyncMock(return_value=NS(sent=True, duplicate=False, status="delivered"))
        with patch.object(svc, "safe_send_once", sender):
            # First run only sets the cursor: history is never replayed.
            self.assertEqual(await svc.deliver_supervised_admin_notices(None, self.settings, self.factory), 0)
            async with self.factory() as session:
                session.add(AuditLog(actor_id=owner.id, action="user.rejected", entity_type="user", entity_id=2,
                                     created_at=datetime.now().astimezone() - timedelta(minutes=5)))
                old = datetime.now().astimezone() - timedelta(minutes=5)
                session.add(AuditLog(actor_id=elena.id, action="broadcast.sent", entity_type="broadcast", entity_id=3,
                                     created_at=old))
                # Analytics share the ledger and must never reach the owner.
                session.add(AuditLog(actor_id=elena.id, action="product.screen_view", entity_type="product_event",
                                     created_at=old))
                session.add(AuditLog(actor_id=elena.id, action="user.approved", entity_type="user",
                                     entity_id=owner.id, created_at=old))
                session.add(AuditLog(actor_id=elena.id, action="user.approved", entity_type="user", entity_id=4))
                await session.commit()
            self.assertEqual(await svc.deliver_supervised_admin_notices(None, self.settings, self.factory), 1)
            self.assertEqual(await svc.deliver_supervised_admin_notices(None, self.settings, self.factory), 0)

        sender.assert_awaited_once()
        args, kwargs = sender.await_args
        self.assertEqual(args[2], 100)
        text = args[3]
        self.assertTrue(text.startswith("👁 Елена Карапетян в админке"))
        self.assertIn("отправил(а) рассылку", text)
        self.assertIn("одобрил(а) заявку: Давид", text)
        self.assertNotIn("screen", text)
        self.assertNotIn("product", text)
        self.assertNotIn("отменить", text)
        self.assertEqual(text.count("•"), 2)
        self.assertTrue(kwargs["delivery_key"].startswith("owner-supervision:digest:"))

    async def test_disabled_when_list_empty(self) -> None:
        settings = Settings(bot_token="1234567890:test-token")
        self.assertEqual(await svc.deliver_supervised_admin_notices(None, settings, self.factory), 0)


def test_unknown_action_is_described_without_codes() -> None:
    log = AuditLog(action="minutes.something_odd", entity_type="minutes")
    assert svc.describe_action(log, None) == "внёс(ла) изменение в админке"
    log = AuditLog(action="event.updated", entity_type="event")
    assert svc.describe_action(log, "«Встреча»") == "изменил(а) мероприятие: «Встреча»"
    assert not svc.is_reportable(AuditLog(action="leaders.working_topic_opened", entity_type="chat"))
