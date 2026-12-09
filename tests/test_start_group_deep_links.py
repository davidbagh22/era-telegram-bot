"""Group-chat deep links (?start=events / ?start=project) must land on the
intended private surface — not a silent fall-through to the bare home menu."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiogram.filters import CommandObject
from aiogram.types import InlineKeyboardMarkup

from app.config import Settings
from app.handlers.emergency import rescue_start
from app.keyboards.participant import project_menu_keyboard
from app.utils import texts
from app.utils.constants import ApplicationStatus, Role


def _approved(**kwargs):
    base = dict(
        telegram_id=1,
        role=Role.PARTICIPANT,
        application_status=ApplicationStatus.APPROVED,
        is_blocked=False,
        is_archived=False,
        office_assignments=[],
        permission_grants=[],
    )
    base.update(kwargs)
    return SimpleNamespace(**base)


class GroupDeepLinkRoutingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = Settings(
            bot_token="1234567890:test-token",
            miniapp_url="https://era.example/app/",
            miniapp_auth_secret="secret",
        )
        self.state = SimpleNamespace(clear=AsyncMock())
        self.session = SimpleNamespace()
        self.bot = SimpleNamespace()
        self.message = SimpleNamespace(
            from_user=SimpleNamespace(id=1),
            answer=AsyncMock(),
        )

    async def _run(self, payload: str, user):
        with patch(
            "app.handlers.emergency._subscription_ok",
            AsyncMock(return_value=True),
        ), patch(
            "app.handlers.registration.offer_registration_resume",
            AsyncMock(return_value=False),
        ):
            await rescue_start(
                self.message,
                self.bot,
                user,
                self.settings,
                self.state,
                self.session,
                CommandObject(command="start", args=payload),
            )

    async def test_events_deep_link_opens_miniapp_afisha(self):
        await self._run("events", _approved())
        self.state.clear.assert_awaited_once()
        (text,), kwargs = self.message.answer.await_args
        self.assertEqual(text, texts.EVENTS_MOVED)
        markup = kwargs["reply_markup"]
        self.assertIsInstance(markup, InlineKeyboardMarkup)
        button = markup.inline_keyboard[0][0]
        self.assertEqual(button.text, "📅 Открыть афишу")
        self.assertIsNotNone(button.web_app)
        self.assertIn("eraPath=events", button.web_app.url)

    async def test_project_deep_link_opens_projects_menu(self):
        await self._run("project", _approved())
        (text,), kwargs = self.message.answer.await_args
        self.assertIn("Проекты", text)
        expected = project_menu_keyboard()
        actual = kwargs["reply_markup"]
        self.assertEqual(
            [[b.callback_data for b in row] for row in actual.inline_keyboard],
            [[b.callback_data for b in row] for row in expected.inline_keyboard],
        )

    async def test_events_deep_link_rejects_pending(self):
        await self._run(
            "events",
            _approved(application_status=ApplicationStatus.PENDING),
        )
        self.assertEqual(
            self.message.answer.await_args.args[0], texts.APPLICATION_PENDING
        )
        self.assertNotIn("reply_markup", self.message.answer.await_args.kwargs)

    async def test_invalid_spy_payload_falls_through_to_home(self):
        with patch(
            "app.handlers.emergency._subscription_ok",
            AsyncMock(return_value=True),
        ), patch(
            "app.handlers.registration.offer_registration_resume",
            AsyncMock(return_value=False),
        ), patch(
            "app.handlers.era_spyfall.activate_private",
            AsyncMock(return_value=False),
        ), patch(
            "app.handlers.emergency._send_main_menu",
            AsyncMock(),
        ) as home:
            await rescue_start(
                self.message,
                self.bot,
                _approved(),
                self.settings,
                self.state,
                self.session,
                CommandObject(command="start", args="spy_missing"),
            )
            home.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
