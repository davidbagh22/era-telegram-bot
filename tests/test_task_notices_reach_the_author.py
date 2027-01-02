"""Authors of ordinary tasks hear about applications, and group buttons are allowed by Telegram."""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.services import leader_service as service

NOW = datetime(2027, 1, 10, 12, tzinfo=timezone.utc)


def person(uid, **extra):
    return SimpleNamespace(id=uid, telegram_id=900 + uid, first_name="Человек", last_name=str(uid),
                           is_blocked=False, is_archived=False, **extra)


def test_author_decides_on_an_application_in_the_chat():
    task, author = SimpleNamespace(id=7, title="Фото", creator_id=1), person(1)
    session = SimpleNamespace(get=AsyncMock(return_value=author))
    with patch.object(service, "safe_send", new_callable=AsyncMock) as send:
        asyncio.run(service.tell_application(session, object(), task, person(2)))
        asyncio.run(service.tell_application(session, object(), task, author))
    send.assert_awaited_once()
    assert send.await_args.args[1] == 901 and "Человек 2" in send.await_args.args[2]
    assert [b.callback_data for b in send.await_args.args[3].inline_keyboard[0]] == [
        "leader:taskapp:accept:7:2", "leader:taskapp:reject:7:2"]


def test_group_button_is_an_ordinary_link():
    button = service.group_task_button(SimpleNamespace(bot_username="era_bot"), 7).inline_keyboard[0][0]
    assert button.web_app is None and button.url == "https://t.me/era_bot?startapp=task_7"
    assert service.group_task_button(SimpleNamespace(bot_username=""), 7) is None


def test_reminder_time_never_fires_at_once():
    assert service.reminder_time(NOW + timedelta(days=3), NOW) == NOW + timedelta(days=2)
    assert service.reminder_time(NOW + timedelta(hours=10), NOW) == NOW + timedelta(hours=7)
    assert service.reminder_time(NOW + timedelta(hours=1), NOW) is None
    assert service.reminder_time(None, NOW) is None
