"""Group /task must hit workcenter topic guards, not the private workspace wizard."""

from __future__ import annotations

import os
import unittest
from datetime import datetime

from aiogram import Bot
from aiogram.types import Chat, Message, User as TgUser

from app.config import Settings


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


async def _first_handler(dispatcher, *, chat_type: str, text: str = "/task") -> str | None:
    message = Message(
        message_id=1,
        date=datetime.now(),
        chat=Chat(id=-1001 if chat_type != "private" else 5, type=chat_type),
        from_user=TgUser(id=5, is_bot=False, first_name="x"),
        text=text,
    )
    bot = Bot("1234567890:test-token")
    try:
        for router in _walk(dispatcher):
            for handler in router.message.handlers:
                try:
                    matched, _ = await handler.check(
                        message,
                        raw_state=None,
                        bot=bot,
                        event_chat=message.chat,
                        event_from_user=message.from_user,
                    )
                except Exception:
                    matched = False
                if matched:
                    return f"{router.name}:{handler.callback.__name__}"
    finally:
        await bot.session.close()
    return None


class LeadersTaskHandlerRoutingTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def tearDownClass(cls):
        global _DISPATCHER
        if _DISPATCHER is not None:
            for sub in list(_DISPATCHER.sub_routers):
                sub._parent_router = None
            _DISPATCHER.sub_routers.clear()
            _DISPATCHER = None
        super().tearDownClass()

    async def test_private_task_uses_workspace_wizard(self):
        self.assertEqual(
            await _first_handler(_dispatcher(), chat_type="private"),
            "leaders_workspace:start_task",
        )

    async def test_group_task_uses_workcenter_thread_guards(self):
        for chat_type in ("group", "supergroup"):
            with self.subTest(chat_type=chat_type):
                self.assertEqual(
                    await _first_handler(_dispatcher(), chat_type=chat_type),
                    "leaders_chat_workcenter:begin_group_task",
                )


if __name__ == "__main__":
    unittest.main()
