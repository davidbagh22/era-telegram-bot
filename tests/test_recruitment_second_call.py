"""The approved second invitation is queued once and only while its text is true."""
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import Settings
from app.database import Base
from app.database.models import User
from app.database.recruitment_2027 import RecruitmentApplication, RecruitmentCampaign, RecruitmentDelivery
from app.services import recruitment_second_call as call

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)


class SecondCallTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False)
        self.cfg = Settings(bot_token="0000000000:TEST_ONLY", feature_goals_2027="ALL", era_chair_user_id=1,
                            general_chat_id=-100500, recruitment_2027_delivery_enabled=True)
        async with self.factory() as db:
            db.add_all([User(id=i, telegram_id=900 + i, first_name=name, application_status=state)
                        for i, name, state in ((1, "Анна", "approved"), (2, "Б<", "approved"), (3, "", "approved"),
                                               (4, "Г", "approved"), (5, "Д", "rejected"))])
            db.add(RecruitmentCampaign(id=1, created_by=1, preview_key="k", status="active",
                                       positions=sorted(call.POSITIONS),
                                       opens=datetime(2026, 12, 21, 8, tzinfo=timezone.utc),
                                       closes=datetime(2026, 12, 30, 16, tzinfo=timezone.utc),
                                       review_until=datetime(2027, 1, 10, tzinfo=timezone.utc)))
            db.add(RecruitmentApplication(campaign_id=1, user_id=4, position="press", status="submitted", answers=[]))
            db.add(RecruitmentApplication(campaign_id=1, user_id=2, position="press", status="draft", answers=[]))
            await db.commit()

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def rows(self):
        async with self.factory() as db:
            return list(await db.scalars(select(RecruitmentDelivery).order_by(RecruitmentDelivery.id)))

    async def test_queues_once_without_applicants(self):
        self.assertEqual(await call.queue_second_call(self.cfg, self.factory, NOW), 3)
        self.assertEqual(await call.queue_second_call(self.cfg, self.factory, NOW), 0)
        rows = await self.rows()
        self.assertEqual({row.user_id for row in rows}, {None, 1, 2, 3})
        texts = {row.user_id: row.text for row in rows}
        self.assertTrue(texts[None].startswith("<b>Какая роль"))
        self.assertTrue(texts[1].startswith("<b>Анна, какая роль"))
        self.assertTrue(texts[2].startswith("<b>Б&lt;, какая"))
        self.assertTrue(texts[3].startswith("<b>Какая роль"))
        for row in rows:
            self.assertNotIn("{name}", row.text)
            self.assertEqual([line[0]["text"] for line in row.payload["buttons"]],
                             ["Выбрать должность", "Подать заявку"])
        self.assertTrue(all("url" in line[0] for line in rows[0].payload["buttons"]))

    async def test_holds_when_untrue_or_late(self):
        with patch.object(call.r, "occupied", AsyncMock(return_value={"press"})):
            self.assertEqual(await call.queue_second_call(self.cfg, self.factory, NOW), 0)
        for moment in (NOW.replace(hour=20), datetime(2026, 12, 30, 16, 1, tzinfo=timezone.utc)):
            self.assertEqual(await call.queue_second_call(self.cfg, self.factory, moment), 0)
        self.assertEqual(await self.rows(), [])


if __name__ == "__main__":
    unittest.main()
