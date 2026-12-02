from datetime import date
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from app.handlers.book_club import show_home


class LiteratureHomeStatusTests(IsolatedAsyncioTestCase):
    async def test_participant_home_does_not_call_blocked_approved_issue_scheduled(self):
        status = {
            'label': 'Нужна проверка',
            'reason': 'Редакционная очередь включена',
            'number': 41,
            'date': '2026-11-19',
            'chat_id': -100123,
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
        settings = SimpleNamespace(general_chat_url='')

        with (
            patch('app.handlers.book_club.yerevan_today', return_value=date(2026, 11, 19)),
            patch('app.handlers.book_club.configured_start_date', new=AsyncMock(return_value=date(2026, 10, 10))),
            patch('app.handlers.book_club.publication_number', return_value=41),
            patch('app.handlers.book_club.last_readable_issue_number', return_value=41),
            patch('app.handlers.book_club.series_status', new=AsyncMock(return_value=status)),
        ):
            await show_home(message, None, settings, object())

        rendered = message.answer.await_args.args[0]
        assert 'запланирован на 19:00' not in rendered
        assert 'нужна проверка' in rendered.lower()
        assert 'Редакционная очередь включена' in rendered
        assert 'Доступен архив' in rendered
