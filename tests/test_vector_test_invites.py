"""«Мой вектор» tests on the profile screen and the weekly bot invitation."""

import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import Settings
from app.database.base import Base
from app.database.development_models import AssessmentSession
from app.database.models import User
from app.database.participation_models import ParticipationLifecycle
from app.services import assessment_service as assessments
from app.services.development_notification_service import send_vector_test_invites

SEND = "app.services.development_notification_service.send_bot_notification"
NOW = datetime(2027, 1, 10, 15, 0, tzinfo=timezone.utc)
LIMIT = 3
ON = SimpleNamespace(vector_test_invite_limit=LIMIT, effective_miniapp_url="https://era.test/app/")


class VectorTestInviteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as session:
            await assessments.ensure_catalog(session)
            await session.commit()

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()

    async def add_user(self, telegram_id: int = 1, **fields) -> User:
        async with self.sessions() as session:
            user = User(telegram_id=telegram_id, first_name="Dev", **{"application_status": "approved", **fields})
            session.add(user)
            await session.commit()
            return user

    async def finish(self, user: User, code: str) -> None:
        async with self.sessions() as session:
            started = await assessments.start_assessment(session, user, code)
            (await session.get(AssessmentSession, started["id"])).status = "completed"
            await session.commit()

    async def run_invites(self, now=NOW, settings=ON) -> AsyncMock:
        with patch(SEND, new_callable=AsyncMock, return_value=True) as send:
            await send_vector_test_invites(None, settings, self.sessions, now=now)
        return send

    async def test_path_shows_the_next_question_without_creating_a_session(self) -> None:
        user = await self.add_user()
        async with self.sessions() as session:
            path = await assessments.core_test_path(session, user)
            self.assertEqual((path["done"], path["total"], path["next"]["code"]), (0, 5, "WHO5_RU"))
            self.assertTrue(path["next"]["question"]["options"])
            self.assertEqual(await session.scalar(select(func.count(AssessmentSession.id))), 0)
            started = await assessments.start_assessment(session, user, "WHO5_RU")
            first = started["questions"][0]
            await assessments.save_answer(session, user.id, started["id"], first["code"], first["options"][0]["value"])
            path = await assessments.core_test_path(session, user)
            self.assertEqual(path["next"]["answered_count"], 1)
            self.assertEqual(path["next"]["question"]["code"], started["questions"][1]["code"])
            await session.commit()
        await self.finish(user, "WHO5_RU")
        async with self.sessions() as session:
            path = await assessments.core_test_path(session, user)
            self.assertEqual((path["done"], path["next"]["code"]), (1, "ERA_RIASEC_RU"))

    async def test_age_limits_shorten_the_path(self) -> None:
        user = await self.add_user(age=13)
        self.assertEqual(assessments.core_tests_for(user), ["WHO5_RU", "GSE_RU"])

    async def test_interests_point_to_contributions_only_when_they_stand_out(self) -> None:
        fits = assessments.fitting_contributions
        self.assertEqual(fits({"riasec": {"R": 20, "I": 70, "A": 30, "S": 90, "E": 40, "C": 10}}), ["volunteer", "projects"])
        self.assertEqual(fits({"riasec": dict.fromkeys("RIASEC", 75)}), [])
        self.assertEqual(fits({"riasec": {"R": 30, "I": 5, "A": 5, "S": 5, "E": 5, "C": 5}}), [])
        self.assertEqual(fits(None), [])

    async def test_zero_switches_the_invitation_off(self) -> None:
        self.assertEqual(Settings.model_fields["vector_test_invite_limit"].default, 4)
        await self.add_user()
        off = SimpleNamespace(vector_test_invite_limit=0, effective_miniapp_url="https://era.test/app/")
        self.assertEqual((await self.run_invites(settings=off)).await_count, 0)

    async def test_invites_once_a_week_then_goes_quiet_until_progress(self) -> None:
        user = await self.add_user()
        first = await self.run_invites()
        self.assertEqual(first.await_count, 1)
        self.assertIn("profile", first.await_args.kwargs["action"].web_app_url)
        self.assertEqual((await self.run_invites(NOW + timedelta(days=6))).await_count, 0)
        for week in range(1, LIMIT):
            self.assertEqual((await self.run_invites(NOW + timedelta(days=7 * week))).await_count, 1)
        later = NOW + timedelta(days=7 * LIMIT)
        self.assertEqual((await self.run_invites(later)).await_count, 0)
        await self.finish(user, "WHO5_RU")
        resumed = await self.run_invites(later)
        self.assertEqual(resumed.await_args.kwargs["title"], "Пройдено 1 из 5")

    async def test_single_message_mode_never_repeats(self) -> None:
        user = await self.add_user()
        once = SimpleNamespace(vector_test_invite_limit=1, effective_miniapp_url="https://era.test/app/")
        self.assertEqual((await self.run_invites(settings=once)).await_count, 1)
        await self.finish(user, "WHO5_RU")
        self.assertEqual((await self.run_invites(NOW + timedelta(days=30), once)).await_count, 0)

    async def test_finished_paused_and_unapproved_people_are_left_alone(self) -> None:
        finished = await self.add_user(1)
        for code in assessments.CORE_TEST_CODES:
            await self.finish(finished, code)
        paused = await self.add_user(2)
        async with self.sessions() as session:
            session.add(ParticipationLifecycle(user_id=paused.id, participation_mode="PAUSED"))
            await session.commit()
        await self.add_user(3, application_status="pending")
        await self.add_user(4, is_archived=True)
        self.assertEqual((await self.run_invites()).await_count, 0)


if __name__ == "__main__":
    unittest.main()
