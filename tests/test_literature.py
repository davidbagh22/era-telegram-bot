from datetime import date, datetime
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch  # AsyncMock used by send_today / reflections
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import Settings
from app.content.literature_issues import ISSUES, get_issue, render_issue, validate_issue
from app.database.base import Base
from app.database.models import AppSetting, User
from app.handlers.book_club import change_subscription, navigate, show_home
from app.services import book_club_service as club
from app.services.book_club_service import daily_job, mark_progress, progress, start
from app.utils.constants import ApplicationStatus


def test_all_48_complete_distinct_and_telegram_sized():
    assert len(ISSUES) == 48
    for i, issue in enumerate(ISSUES, 1):
        validate_issue(issue)
        assert issue.number == i
        assert len(render_issue(i)) < 4096
    for field in ('title', 'summary', 'example', 'critical_view', 'reflection_question', 'practical_task'):
        assert len({getattr(issue, field) for issue in ISSUES}) == 48
    assert get_issue(24).title == 'Играй роль идеального придворного'
    assert get_issue(35).title == 'Овладей искусством выбирать момент'
    assert get_issue(48).title == 'Будь бесформенным'


class LiteratureTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine('sqlite+aiosqlite:///:memory:')
        async with self.engine.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.settings = Settings(bot_token='1234567890:test-token', general_chat_id=-100123)
        self.bot = SimpleNamespace(send_message=AsyncMock())
        async with self.sessions() as s:
            s.add_all([User(id=i, telegram_id=100+i, first_name='Test', book_club_subscribed=i != 4,
                           application_status=ApplicationStatus.PENDING if i == 5 else ApplicationStatus.APPROVED,
                           is_archived=i == 2, is_blocked=i == 3) for i in range(1, 6)])
            await s.commit()

    async def asyncTearDown(self):
        await self.engine.dispose()

    def callback(self, data):
        return SimpleNamespace(data=data, answer=AsyncMock(), message=SimpleNamespace(answer=AsyncMock()))

    async def approve_today(self):
        async with self.sessions() as session:
            await club.approve_series_issue(
                session,
                on_date=date(2026, 10, 10),
                chat_id=self.settings.general_chat_id,
                number=1,
                actor_id=1,
            )
            await session.commit()

    async def send_today(self):
        # Exact approval is stored in AppSetting (editor path) — no code redeploy.
        await self.approve_today()
        with patch('app.services.book_club_service.datetime') as clock, patch(
            'app.services.notification_service._session_factory', return_value=self.sessions
        ), patch('app.services.book_club_service.send_general_topic', new=AsyncMock(return_value=True)):
            clock.now.return_value = datetime(2026, 10, 10, 19, tzinfo=ZoneInfo('Asia/Yerevan'))
            await daily_job(self.bot, self.settings, self.sessions)

    async def test_unapproved_daily_issue_never_publishes_or_initializes_program(self):
        with patch('app.services.book_club_service.datetime') as clock:
            clock.now.return_value = datetime(2026, 10, 10, 19, tzinfo=ZoneInfo('Asia/Yerevan'))
            await daily_job(self.bot, self.settings, self.sessions)
        self.bot.send_message.assert_not_awaited()
        async with self.sessions() as session:
            assert await session.scalar(select(AppSetting).where(
                AppSetting.key == 'book_club_start_date'
            )) is None

    def test_issue_approval_binds_day_chat_text_and_topic(self):
        key = club.scheduled_literature_issue_approval_key(date(2026, 10, 10), -100123, 1)
        assert key != club.scheduled_literature_issue_approval_key(date(2026, 10, 11), -100123, 1)
        assert key != club.scheduled_literature_issue_approval_key(date(2026, 10, 10), -100124, 1)
        assert key != club.scheduled_literature_issue_approval_key(date(2026, 10, 10), -100123, 2)

    async def test_delivery_only_eligible_opted_in_no_group_and_no_duplicates(self):
        await self.send_today()
        await self.send_today()
        self.bot.send_message.assert_awaited_once()
        args, kwargs = self.bot.send_message.call_args
        assert args[0] == 101
        assert 'Выпуск 1/48' in args[1]
        assert kwargs['parse_mode'] == 'HTML'

    async def test_subscription_repeat_and_progress_survive_optout(self):
        async with self.sessions() as s:
            user = await s.get(User, 1)
            await mark_progress(s, user, 1, 'read')
            await mark_progress(s, user, 1, 'read')
            await mark_progress(s, user, 2, 'task')
            await change_subscription(self.callback('bookclub:unsubscribe'), user, s)
            await change_subscription(self.callback('bookclub:unsubscribe'), user, s)
        await self.send_today()
        self.bot.send_message.assert_not_awaited()
        async with self.sessions() as s:
            user = await s.get(User, 1)
            assert not user.book_club_subscribed
            assert await progress(s, user) == {'read': 1, 'task': 1}
            other = await s.get(User, 4)
            assert await progress(s, other) == {'read': 0, 'task': 0}
            await change_subscription(self.callback('bookclub:subscribe'), user, s)
            await change_subscription(self.callback('bookclub:subscribe'), user, s)
        await self.send_today()
        self.bot.send_message.assert_awaited_once()

    async def test_archived_user_cannot_subscribe_but_can_opt_out(self):
        async with self.sessions() as s:
            user = await s.get(User, 2)
            user.book_club_subscribed = False
            await s.commit()
            call = self.callback('bookclub:subscribe')
            await change_subscription(call, user, s)
            assert call.answer.call_args.kwargs['show_alert']
            assert not user.book_club_subscribed

    async def test_bad_callback_rejected_without_progress_write(self):
        async with self.sessions() as s:
            user = await s.get(User, 1)
            for data in ['bookclub:read:49', 'bookclub:task:-1', 'bookclub:list:7', 'bookclub:issue:no', 'bookclub:issue']:
                call = self.callback(data)
                await navigate(call, user, s)
                assert call.answer.call_args.kwargs['show_alert']
            assert await progress(s, user) == {'read': 0, 'task': 0}

    async def test_start_idempotent_and_completed_program_silent(self):
        async with self.sessions() as s:
            first = await start(s)
            assert first == await start(s)
            await s.commit()
            rows = (await s.scalars(select(AppSetting).where(AppSetting.key == 'book_club_start_date'))).all()
            assert len(rows) == 1
        with patch('app.services.book_club_service.datetime') as clock:
            clock.now.return_value = datetime(2026, 11, 27, 19, tzinfo=ZoneInfo('Asia/Yerevan'))
            await daily_job(self.bot, self.settings, self.sessions)
        self.bot.send_message.assert_not_awaited()

    async def test_revoke_blocks_send_and_missed_days_are_not_caught_up(self):
        await self.approve_today()
        async with self.sessions() as session:
            await club.revoke_series_issue(
                session, on_date=date(2026, 10, 10),
                chat_id=self.settings.general_chat_id, actor_id=1,
            )
            await session.commit()
        with patch('app.services.book_club_service.datetime') as clock, patch(
            'app.services.book_club_service.send_general_topic', new=AsyncMock()
        ) as topic:
            clock.now.return_value = datetime(2026, 10, 10, 19, tzinfo=ZoneInfo('Asia/Yerevan'))
            await daily_job(self.bot, self.settings, self.sessions)
        topic.assert_not_awaited()
        self.bot.send_message.assert_not_awaited()
        # Approving only day 1 must not publish day 2 after downtime.
        async with self.sessions() as session:
            await club.approve_series_issue(
                session, on_date=date(2026, 10, 10),
                chat_id=self.settings.general_chat_id, number=1, actor_id=1,
            )
            await session.commit()
        with patch('app.services.book_club_service.datetime') as clock, patch(
            'app.services.book_club_service.send_general_topic', new=AsyncMock()
        ) as topic:
            clock.now.return_value = datetime(2026, 10, 12, 19, tzinfo=ZoneInfo('Asia/Yerevan'))
            await daily_job(self.bot, self.settings, self.sessions)
        topic.assert_not_awaited()

    async def test_daily_job_skips_subscriber_dms_when_topic_delivery_fails(self):
        await self.approve_today()
        with patch('app.services.book_club_service.datetime') as clock, patch(
            'app.services.notification_service._session_factory', return_value=self.sessions
        ), patch('app.services.book_club_service.send_general_topic', new=AsyncMock(return_value=False)):
            clock.now.return_value = datetime(2026, 10, 10, 19, tzinfo=ZoneInfo('Asia/Yerevan'))
            await daily_job(self.bot, self.settings, self.sessions)
        self.bot.send_message.assert_not_awaited()

    async def test_series_status_warns_when_forum_topic_needs_reconciliation(self):
        await self.approve_today()
        async with self.sessions() as session:
            session.add(AppSetting(
                key=f'general_forum:{self.settings.general_chat_id}:literature',
                value={'state': 'creating'},
            ))
            await session.commit()
            status = await club.series_status(
                session, self.settings, on_date=date(2026, 10, 10),
            )
            assert status['label'] == 'Нужна проверка'
            assert status['topic_state'] == 'needs_reconciliation'
            assert status['would_public_send'] is False
            assert 'тема' in status['reason'].lower()

    async def test_configured_start_date_drives_series_status_approval_and_daily_job(self):
        custom_start = date(2026, 11, 27)
        async with self.sessions() as session:
            session.add(AppSetting(key='book_club_start_date', value={'date': custom_start.isoformat()}))
            await session.commit()
            status_before = await club.series_status(session, self.settings, on_date=custom_start)
            assert status_before['number'] == 1
            assert status_before['would_public_send'] is False
            await club.approve_series_issue(
                session, on_date=custom_start, chat_id=self.settings.general_chat_id,
                number=1, actor_id=1,
            )
            await session.commit()
            status_after = await club.series_status(session, self.settings, on_date=custom_start)
            assert status_after['label'] == 'Запланирован'
            assert status_after['would_public_send'] is True
        with patch('app.services.book_club_service.datetime') as clock, patch(
            'app.services.notification_service._session_factory', return_value=self.sessions
        ), patch('app.services.book_club_service.send_general_topic', new=AsyncMock(return_value=True)):
            clock.now.return_value = datetime(2026, 11, 27, 19, tzinfo=ZoneInfo('Asia/Yerevan'))
            await daily_job(self.bot, self.settings, self.sessions)
        self.bot.send_message.assert_awaited_once()
        assert 'Выпуск 1/48' in self.bot.send_message.call_args.args[1]

    async def test_bookclub_issue_respects_readable_window_and_rejects_future_issue(self):
        custom_start = date(2026, 11, 27)
        async with self.sessions() as session:
            session.add(AppSetting(key='book_club_start_date', value={'date': custom_start.isoformat()}))
            await session.commit()
            user = await session.get(User, 1)
            with patch('app.handlers.book_club.yerevan_today', return_value=custom_start):
                ok_call = self.callback('bookclub:issue:1')
                await navigate(ok_call, user, session)
                ok_call.message.answer.assert_awaited_once()
                markup = ok_call.message.answer.call_args.kwargs['reply_markup']
                callbacks = [b.callback_data for row in markup.inline_keyboard for b in row if b.callback_data]
                assert 'bookclub:issue:2' not in callbacks

                blocked_call = self.callback('bookclub:issue:2')
                await navigate(blocked_call, user, session)
                assert blocked_call.answer.call_args.kwargs['show_alert'] is True
                blocked_call.message.answer.assert_not_awaited()

    async def test_series_status_warns_when_editorial_queue_blocks_delivery(self):
        """Enabled editorial queue skips series in daily_job — status must not say «Запланирован»."""
        await self.approve_today()
        async with self.sessions() as session:
            status = await club.series_status(
                session, self.settings, on_date=date(2026, 10, 10),
            )
            assert status['label'] == 'Запланирован'
            assert status['editorial_blocks_series'] is False
            await club.save_editorial_settings(session, actor_id=1, enabled=True, paused=True)
            await session.commit()
            status = await club.series_status(
                session, self.settings, on_date=date(2026, 10, 10),
            )
            assert status['label'] == 'Нужна проверка'
            assert status['editorial_blocks_series'] is True
            assert 'редакцион' in status['reason'].lower()
            assert status['action'] == 'revoke'
        with patch('app.services.book_club_service.datetime') as clock, patch(
            'app.services.book_club_service.send_general_topic', new=AsyncMock()
        ) as topic:
            clock.now.return_value = datetime(2026, 10, 10, 19, tzinfo=ZoneInfo('Asia/Yerevan'))
            await daily_job(self.bot, self.settings, self.sessions)
        topic.assert_not_awaited()
        self.bot.send_message.assert_not_awaited()

    async def test_participant_home_does_not_call_blocked_approved_issue_scheduled(self):
        status = {
            'label': 'Нужна проверка',
            'reason': 'Редакционная очередь включена',
            'number': 41,
            'date': '2026-11-19',
            'chat_id': self.settings.general_chat_id,
            'approved': True,
            'published': False,
            'would_public_send': False,
            'editorial_blocks_series': True,
            'topic_state': 'ready',
            'topic_thread_id': 123,
            'subscribed_count': 3,
            'title': 'Тестовый выпуск',
            'preview': 'Предпросмотр',
        }
        message = SimpleNamespace(answer=AsyncMock())
        async with self.sessions() as session:
            user = await session.get(User, 1)
            with (
                patch('app.handlers.book_club.yerevan_today', return_value=date(2026, 11, 19)),
                patch('app.handlers.book_club.configured_start_date', new=AsyncMock(return_value=date(2026, 10, 10))),
                patch('app.handlers.book_club.publication_number', return_value=41),
                patch('app.handlers.book_club.last_readable_issue_number', return_value=41),
                patch('app.handlers.book_club.series_status', new=AsyncMock(return_value=status)),
            ):
                await show_home(message, user, self.settings, session)
        rendered = message.answer.await_args.args[0]
        assert 'запланирован на 19:00' not in rendered
        assert 'Нужна проверка' in rendered
        assert 'Редакционная очередь включена' in rendered
        assert 'Доступен архив' in rendered

class ReflectionTests(LiteratureTests):
    async def test_private_answers_update_and_do_not_mix_users(self):
        from app.services.book_club_service import save_reflection, reflection_summary
        from app.handlers.book_club import my_reflections
        async with self.sessions() as session:
            user = await session.get(User, 1)
            other = await session.get(User, 4)
            await save_reflection(session, user, 1, 'First thought')
            await save_reflection(session, user, 1, 'Changed thought')
            await save_reflection(session, other, 1, 'Other participant')
            assert await reflection_summary(session, user) == [(1, 'Changed thought')]
            call = self.callback('bookclub:delete_confirm')
            await my_reflections(call, user, session, SimpleNamespace(clear=AsyncMock()))
            assert await reflection_summary(session, user) == []
            assert await reflection_summary(session, other) == [(1, 'Other participant')]
