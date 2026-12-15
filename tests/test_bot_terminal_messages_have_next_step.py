"""Audit r2 #25: terminal bot messages must offer a next step."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.handlers.participant import point_transfer
from app.handlers.registration import no_consent


def _call():
    return SimpleNamespace(answer=AsyncMock(), message=SimpleNamespace(answer=AsyncMock()))


def _buttons(markup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row]


class TerminalMessagesTests(unittest.IsolatedAsyncioTestCase):
    async def test_declined_consent_offers_restart(self):
        call, state = _call(), SimpleNamespace(clear=AsyncMock())
        await no_consent(call, state)
        markup = call.message.answer.await_args.kwargs["reply_markup"]
        self.assertIn("registration:start", _buttons(markup))

    async def test_cancelled_transfer_offers_main_menu(self):
        call, state = _call(), SimpleNamespace(clear=AsyncMock())
        await point_transfer.cancel(call, state)
        markup = call.message.answer.await_args.kwargs["reply_markup"]
        self.assertEqual(_buttons(markup), ["menu:main"])


if __name__ == "__main__":
    unittest.main()
