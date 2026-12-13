"""needs_info/rejected profiles must see their real application status (not
"на рассмотрении") on menu, cancel, _send_main_menu and legacy show_home."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.config import Settings
from app.handlers.emergency import cancel_any, rescue_menu_button
from app.handlers.participant.navigation import _send_main_menu
from app.handlers.registration import application_status_message
from app.handlers.start import show_home
from app.utils import texts
from app.utils.constants import ApplicationStatus, Role


def _user(status, *, blocked=False, archived=False):
    return SimpleNamespace(
        id=1, telegram_id=1, role=Role.PARTICIPANT, application_status=status,
        is_blocked=blocked, is_archived=archived, office_assignments=[], permission_grants=[],
    )


def _callbacks(kwargs):
    markup = kwargs.get("reply_markup")
    return {b.callback_data for row in markup.inline_keyboard for b in row} if markup else set()


class UnapprovedStatusHonestyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = Settings(bot_token="1234567890:test-token", miniapp_url="https://era.example/app/")

    async def _surfaces(self, user):
        state = SimpleNamespace(clear=AsyncMock())
        out = []
        for name, call in (
            ("menu", lambda m: rescue_menu_button(m, user, self.settings, object(), state)),
            ("cancel", lambda m: cancel_any(m, user, self.settings, state)),
            ("main_menu", lambda m: _send_main_menu(m, user, self.settings)),
            ("show_home", lambda m: show_home(m, user, self.settings)),
        ):
            message = SimpleNamespace(text="🔥 Открыть ЭРА", answer=AsyncMock())
            await call(message)
            out.append((name, message.answer.await_args))
        return out

    async def test_needs_info_and_rejected_see_real_status_with_reapply(self):
        for status in (ApplicationStatus.NEEDS_INFO, ApplicationStatus.REJECTED):
            for name, (args, kwargs) in await self._surfaces(_user(status)):
                label = f"{status}/{name}"
                self.assertEqual(args[0], application_status_message(status), label)
                self.assertNotEqual(args[0], texts.APPLICATION_PENDING, label)
                self.assertIn("registration:reapply", _callbacks(kwargs), label)

    async def test_pending_keeps_pending_text(self):
        for name, (args, _) in await self._surfaces(_user(ApplicationStatus.PENDING)):
            self.assertEqual(args[0], texts.APPLICATION_PENDING, name)

    async def test_blocked_rejected_gets_no_reapply_button(self):
        user = _user(ApplicationStatus.REJECTED, blocked=True)
        message = SimpleNamespace(answer=AsyncMock())
        await _send_main_menu(message, user, self.settings)
        self.assertEqual(message.answer.await_args.args[0], texts.APPLICATION_PENDING)
        self.assertNotIn("registration:reapply", _callbacks(message.answer.await_args.kwargs))

    def test_rejected_text_does_not_promise_missing_question_button(self):
        self.assertNotIn("Задать вопрос", texts.APPLICATION_REJECTED)


if __name__ == "__main__":
    unittest.main()
