"""Rejected (not blocked/archived) applicants may ask the team a question,
limited per week; pending/needs_info/blocked still cannot."""

from __future__ import annotations

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import Settings
from app.database.base import Base
from app.database.models import User
from app.handlers.participant.questions import _begin_question
from app.handlers.registration import answer_unapproved_status
from app.services.support_service import REJECTED_QUESTION_LIMIT, create_support_question
from app.utils import texts
from app.utils.constants import ApplicationStatus


def _callbacks(kwargs):
    markup = kwargs.get("reply_markup")
    return {b.callback_data for row in markup.inline_keyboard for b in row} if markup else set()


class RejectedSupportQuestionTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.settings = Settings(bot_token="1234567890:test")

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def _user(self, status, **kw):
        async with self.sessions() as session:
            user = User(telegram_id=hash(status) % 10_000 + len(kw), first_name="U", application_status=status, **kw)
            session.add(user)
            await session.commit()
            return user

    async def test_rejected_can_ask_until_weekly_limit(self):
        user = await self._user(ApplicationStatus.REJECTED)
        async with self.sessions() as session:
            for i in range(REJECTED_QUESTION_LIMIT):
                _, created = await create_support_question(
                    session, user_id=user.id, source_key=f"1:{i}", text="Почему отказ?")
                self.assertTrue(created)
            await session.commit()
            # Idempotent retry of an existing source is still allowed.
            _, created = await create_support_question(session, user_id=user.id, source_key="1:0", text="Почему отказ?")
            self.assertFalse(created)
            with self.assertRaisesRegex(PermissionError, "rejected_question_limit"):
                await create_support_question(session, user_id=user.id, source_key="1:99", text="Ещё")

    async def test_other_unapproved_statuses_still_denied(self):
        for status, kw in ((ApplicationStatus.PENDING, {}), (ApplicationStatus.NEEDS_INFO, {}),
                           (ApplicationStatus.REJECTED, {"is_blocked": True})):
            user = await self._user(status, **kw)
            async with self.sessions() as session:
                with self.assertRaises(PermissionError):
                    await create_support_question(session, user_id=user.id, source_key="2:1", text="Вопрос")

    async def test_rejected_gets_question_button_and_plain_question_flow(self):
        user = SimpleNamespace(application_status=ApplicationStatus.REJECTED, is_blocked=False,
                               is_archived=False, telegram_id=5)
        message = SimpleNamespace(answer=AsyncMock())
        await answer_unapproved_status(message, user, self.settings)
        self.assertIn("question:start", _callbacks(message.answer.await_args.kwargs))

        state = SimpleNamespace(clear=AsyncMock(), set_state=AsyncMock(), update_data=AsyncMock())
        message = SimpleNamespace(answer=AsyncMock())
        await _begin_question(message, state, user, settings=self.settings)
        self.assertEqual(message.answer.await_args.args[0], texts.QUESTION_START)

        needs_info = SimpleNamespace(**{**vars(user), "application_status": ApplicationStatus.NEEDS_INFO})
        message = SimpleNamespace(answer=AsyncMock())
        await answer_unapproved_status(message, needs_info, self.settings)
        self.assertNotIn("question:start", _callbacks(message.answer.await_args.kwargs))
        message = SimpleNamespace(answer=AsyncMock())
        await _begin_question(message, state, needs_info, settings=self.settings)
        self.assertEqual(message.answer.await_args.args[0], texts.APPLICATION_PENDING)


class RejectedOwnerAdminReplyPathTests(IsolatedAsyncioTestCase):
    async def test_admin_reply_to_rejected_owner_stays_plain_even_with_threads_on(self):
        from unittest.mock import patch

        from app.handlers.admin import support_bot

        settings = Settings(bot_token="1234567890:test", feature_support_threads="ALL")
        item = SimpleNamespace(id=7, user_id=2, category=None, status="new", thread_revision=0, admin_answer=None)
        owner = SimpleNamespace(telegram_id=5, application_status=ApplicationStatus.REJECTED)
        session = SimpleNamespace(get=AsyncMock(side_effect=lambda model, pk: item if pk == 7 else owner))
        state = SimpleNamespace(clear=AsyncMock(), set_state=AsyncMock(), update_data=AsyncMock())
        call = SimpleNamespace(data="admin:support:reply:7", answer=AsyncMock(),
                               from_user=SimpleNamespace(id=1), message=SimpleNamespace(answer=AsyncMock()))
        with patch.object(support_bot, "_guard", AsyncMock(return_value=True)), \
                patch.object(support_bot, "can_operate_support_category", AsyncMock(return_value=True)):
            await support_bot.support_item(call, SimpleNamespace(id=1), settings, session, state)
        state.update_data.assert_awaited_once_with(support_question_id=7)
