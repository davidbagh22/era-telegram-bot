"""Audit r2 #11/#12: no endless callback spinner after an error, and /cancel
in the leaders chat leaves a half-finished /task flow."""

from __future__ import annotations

import os
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiogram import Bot
from aiogram.types import Chat, Message, User as TgUser

from app.config import Settings
from app.handlers.leader_chat_workcenter import cancel_group_task_flow
from app.states.task import LeadersChatTaskStates

_DISPATCHER = None


def _dispatcher():
    global _DISPATCHER
    if _DISPATCHER is None:
        os.environ["FSM_STORAGE_MODE"] = "memory"
        from app.bot import create_dispatcher

        _DISPATCHER = create_dispatcher(Settings(bot_token="1234567890:test-token"), None)
    return _DISPATCHER


def _walk(router):
    yield router
    for sub in router.sub_routers:
        yield from _walk(sub)


async def _first_handler(text: str, raw_state: str | None) -> str | None:
    message = Message(
        message_id=1,
        date=datetime.now(),
        chat=Chat(id=-1001, type="supergroup"),
        from_user=TgUser(id=5, is_bot=False, first_name="x"),
        text=text,
    )
    bot = Bot("1234567890:test-token")
    try:
        for router in _walk(_dispatcher()):
            for handler in router.message.handlers:
                try:
                    matched, _ = await handler.check(
                        message, raw_state=raw_state, bot=bot,
                        event_chat=message.chat, event_from_user=message.from_user,
                    )
                except Exception:  # noqa: BLE001 — filters may need missing context
                    matched = False
                if matched:
                    return handler.callback.__name__
    finally:
        await bot.session.close()
    return None


class BotCancelAndCallbackErrorTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def tearDownClass(cls):
        global _DISPATCHER
        if _DISPATCHER is not None:
            for sub in list(_DISPATCHER.sub_routers):
                sub._parent_router = None
            _DISPATCHER.sub_routers.clear()
            _DISPATCHER = None
        super().tearDownClass()

    async def test_group_cancel_beats_assignee_step(self):
        for st in (LeadersChatTaskStates.assignee, LeadersChatTaskStates.result):
            self.assertEqual(
                await _first_handler("/cancel", st.state), "cancel_group_task_flow"
            )

    async def test_cancel_clears_state(self):
        message = SimpleNamespace(reply=AsyncMock())
        state = SimpleNamespace(clear=AsyncMock())
        await cancel_group_task_flow(message, state)
        state.clear.assert_awaited_once()
        message.reply.assert_awaited_once()

    async def test_error_handler_answers_callback(self):
        handler = _dispatcher().errors.handlers[0].callback
        callback = SimpleNamespace(answer=AsyncMock(), message=None)
        event = SimpleNamespace(
            exception=RuntimeError("boom"),
            update=SimpleNamespace(message=None, callback_query=callback),
        )
        self.assertTrue(await handler(event))
        callback.answer.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
