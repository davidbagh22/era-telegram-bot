"""The approved New Year greeting is queued once and only in its evening."""
import unittest
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import Settings
from app.database import Base
from app.database.models import User
from app.database.recruitment_2027 import RecruitmentDelivery
from app.services import new_year_2027 as ny
from app.services import recruitment_2027 as r

NOW = datetime(2027, 1, 2, 14, 30, tzinfo=timezone.utc)  # 18:30 in Yerevan


class NewYearTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False)
        self.cfg = Settings(bot_token="0000000000:TEST_ONLY", era_chair_user_id=1, miniapp_url="https://era.test/app",
                            miniapp_auth_secret="test-only-secret",
                            recruitment_2027_delivery_enabled=True)
        async with self.factory() as db:
            db.add_all([User(id=i, telegram_id=900 + i, first_name="А", application_status=state)
                        for i, state in ((1, "approved"), (2, "approved"), (3, "rejected"))])
            await db.commit()

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def test_only_in_the_approved_window(self):
        for moment in (NOW.replace(hour=14, minute=9), NOW.replace(hour=17, minute=0), NOW.replace(day=3)):
            self.assertEqual(await ny.queue_greeting(self.cfg, self.factory, moment), 0)

    async def test_one_message_per_active_member(self):
        self.assertEqual(await ny.queue_greeting(self.cfg, self.factory, NOW), 2)
        self.assertEqual(await ny.queue_greeting(self.cfg, self.factory, NOW), 0)
        async with self.factory() as db:
            rows = list(await db.scalars(select(RecruitmentDelivery)))
        self.assertEqual({row.chat_id for row in rows}, {901, 902})
        self.assertTrue(all(row.kind in r.allowed_kinds(self.cfg) for row in rows))
        button = r.markup(rows[0].payload, "", self.cfg.effective_miniapp_url).inline_keyboard[0][0]
        self.assertEqual(button.text, "Открыть ЭРА")
        self.assertTrue(button.web_app.url.startswith("https://era.test/"))


if __name__ == "__main__":
    unittest.main()
