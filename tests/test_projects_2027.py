import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config import Settings
from app.database import Base
from app.database.models import Project, User
from app.services import projects_2027 as p


def cfg(flag="ALL"):
    return Settings(bot_token="0000000000:TEST_ONLY", feature_goals_2027=flag, era_chair_user_id=1)


class GovernanceTests(unittest.IsolatedAsyncioTestCase):
    async def check(self, roles, budget="", flag="ALL", action="venue_approve"):
        project = SimpleNamespace(form_data={"budget": budget})
        with patch.object(p, "roster", AsyncMock(return_value={7: roles})):
            await p.check_decision(None, cfg(flag), project, SimpleNamespace(id=7), action)

    async def test_deputy_or_chair_approves_and_costs_need_chair(self):
        await self.check(["deputy"])
        await self.check(["chair"], budget="Аренда 50 000 драм")
        with self.assertRaises(PermissionError):
            await self.check(["projects"])
        with self.assertRaises(PermissionError):
            await self.check(["deputy"], budget="Аренда 50 000 драм")
        with self.assertRaises(PermissionError):
            await self.check(["deputy"], budget="Нужен договор с площадкой")
        await self.check(["projects"], action="initial_accept")
        await self.check([], flag="OFF")  # unchanged flow until the 2027 interfaces are switched on

    async def test_ideas_older_than_seven_days_are_listed(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        now = datetime(2027, 3, 10, 10, tzinfo=timezone.utc)
        async with AsyncSession(engine) as db:
            db.add(User(id=1, telegram_id=1, first_name="А", application_status="approved"))
            for pid, days, status in [(1, 8, "initial_review"), (2, 6, "initial_review"), (3, 9, "approved")]:
                db.add(Project(id=pid, author_id=1, title=f"П{pid}", short_description="x", status=status,
                               submitted_at=now - timedelta(days=days)))
            await db.commit()
            notes = await p.overdue_reviews(db, now)
        await engine.dispose()
        self.assertEqual(len(notes), 1)
        self.assertIn("«П1»", notes[0])
