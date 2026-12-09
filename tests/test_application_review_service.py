from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database.base import Base
from app.database.models import User
from app.services.application_review_service import (
    approve_application,
    reject_application,
    request_more_info,
    resolved_general_chat_url,
    send_approval_general_chat_invite,
)
from app.utils import texts
from app.utils.constants import ApplicationStatus, ParticipationStatus, Role


class ApplicationReviewServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.session_factory = async_sessionmaker(self.engine, expire_on_commit=False)

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()

    async def _make_user(self, session, **overrides) -> User:
        defaults = dict(
            telegram_id=1,
            first_name="Dev",
            last_name=None,
            phone="+10000000000",
            city="City",
            education_work="Work",
            occupation="Occupation",
            motivation="Motivation",
            available_time="Evenings",
            desired_path="participant",
            personal_data_consent=True,
            is_channel_subscribed=True,
            application_status=ApplicationStatus.PENDING,
        )
        defaults.update(overrides)
        user = User(**defaults)
        session.add(user)
        await session.flush()
        return user

    async def test_approve_sets_role_and_awards_points(self) -> None:
        async with self.session_factory() as session:
            user = await self._make_user(session)
            result = await approve_application(session, user, actor_id=user.id)
            self.assertTrue(result.changed)
            self.assertEqual(user.application_status, ApplicationStatus.APPROVED)
            self.assertEqual(user.role, Role.PARTICIPANT)
            self.assertEqual(user.participation_status, ParticipationStatus.NEW_MEMBER)

    async def test_approve_twice_is_a_no_op(self) -> None:
        async with self.session_factory() as session:
            user = await self._make_user(session, application_status=ApplicationStatus.APPROVED)
            result = await approve_application(session, user, actor_id=user.id)
            self.assertFalse(result.changed)
            self.assertEqual(result.code, "already_approved")

    async def test_cannot_approve_rejected_application(self) -> None:
        async with self.session_factory() as session:
            user = await self._make_user(session, application_status=ApplicationStatus.REJECTED)
            result = await approve_application(session, user, actor_id=user.id)
            self.assertFalse(result.changed)
            self.assertEqual(result.code, "already_rejected")

    async def test_reject_sets_status(self) -> None:
        async with self.session_factory() as session:
            user = await self._make_user(session)
            result = await reject_application(session, user, actor_id=user.id, comment="no")
            self.assertTrue(result.changed)
            self.assertEqual(user.application_status, ApplicationStatus.REJECTED)

    async def test_cannot_reject_approved_application(self) -> None:
        async with self.session_factory() as session:
            user = await self._make_user(session, application_status=ApplicationStatus.APPROVED)
            result = await reject_application(session, user, actor_id=user.id, comment="no")
            self.assertFalse(result.changed)
            self.assertEqual(result.code, "already_approved")

    async def test_request_more_info_sets_needs_info(self) -> None:
        async with self.session_factory() as session:
            user = await self._make_user(session)
            result = await request_more_info(session, user, actor_id=user.id, comment="add phone")
            self.assertTrue(result.changed)
            self.assertEqual(user.application_status, ApplicationStatus.NEEDS_INFO)

    async def test_request_more_info_on_approved_is_a_no_op(self) -> None:
        async with self.session_factory() as session:
            user = await self._make_user(session, application_status=ApplicationStatus.APPROVED)
            result = await request_more_info(session, user, actor_id=user.id, comment="x")
            self.assertFalse(result.changed)
            self.assertEqual(result.code, "already_approved")

    def test_resolved_general_chat_url_uses_setting_not_invented_link(self) -> None:
        self.assertEqual(
            resolved_general_chat_url(SimpleNamespace(general_chat_url=" https://t.me/+era ")),
            "https://t.me/+era",
        )
        self.assertIsNone(resolved_general_chat_url(SimpleNamespace(general_chat_url="")))
        self.assertIsNone(resolved_general_chat_url(SimpleNamespace()))

    def test_application_general_chat_invite_is_plain_russian_with_url(self) -> None:
        body = texts.application_general_chat_invite("https://t.me/+era")
        self.assertIn("Вступите в общий чат ЭРА", body)
        self.assertIn("https://t.me/+era", body)
        self.assertNotIn("<a ", body)

    async def test_send_approval_general_chat_invite_is_idempotent_and_skips_without_url(self) -> None:
        bot = object()
        with patch(
            "app.services.notification_service.safe_send_once",
            new=AsyncMock(return_value=SimpleNamespace(sent=True, status="sent")),
        ) as send_once:
            ok = await send_approval_general_chat_invite(
                bot,
                SimpleNamespace(general_chat_url="https://t.me/+era"),
                42,
                user_id=7,
                revision=3,
            )
            self.assertTrue(ok)
            self.assertEqual(send_once.await_count, 1)
            kwargs = send_once.await_args
            self.assertEqual(kwargs.args[2], 42)
            self.assertIn("https://t.me/+era", kwargs.args[3])
            self.assertEqual(kwargs.kwargs["delivery_key"], "application-general-chat:7:3")
            self.assertEqual(kwargs.kwargs["reply_markup"].inline_keyboard[0][0].url, "https://t.me/+era")

            skipped = await send_approval_general_chat_invite(
                bot, SimpleNamespace(general_chat_url=""), 42, user_id=7, revision=3
            )
            self.assertFalse(skipped)
            self.assertEqual(send_once.await_count, 1)


if __name__ == "__main__":
    unittest.main()
