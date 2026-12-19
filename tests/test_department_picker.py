"""Telegram events with a local in-memory database. No network or real chat IDs."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import AnswerCallbackQuery, SendMessage
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config import Settings
from app.database import Base
from app.database.goals_2027_models import DepartmentChat
from app.database.models import Department, User
from app.handlers import department_picker as picker
from app.services import department_chats as chats


class PickerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.db = AsyncSession(engine, expire_on_commit=False)
        self.addAsyncCleanup(self.db.close)
        self.actor = User(id=1, telegram_id=701, first_name="Тест", application_status="approved")
        self.db.add(self.actor)
        await self.db.commit()
        self.cfg = Settings(bot_token="0000000000:LOCAL_TEST_ONLY", era_chair_user_id=1, feature_goals_2027="ALL")
        self.state = FSMContext(MemoryStorage(), StorageKey(bot_id=51, chat_id=701, user_id=701))
        self.bot = AsyncMock()
        self.bot.id = 51
        self.bot.get_chat_member.return_value = SimpleNamespace(status="administrator")
        self.group = SimpleNamespace(id=-10070111, type="supergroup", title="Проектная деятельность", is_forum=False)
        self.bot.get_chat.return_value = self.group
        self.sender = dict(id=701, is_bot=False, first_name="Тест")

    async def fire(self, *, text=None, choice=None, callback=None, private=True, uid=701):
        raw = {"message_id": 1, "date": 1800000000, "from": dict(self.sender, id=uid),
               "chat": {"id": 701 if private else -1001234, "type": "private" if private else "supergroup"}}
        if text:
            raw["text"] = text
        if choice is not None:
            raw["chat_shared"] = {"request_id": choice, "chat_id": self.group.id, "title": "Подменённый заголовок"}
        kind, event = "message", Message.model_validate(raw, context={"bot": self.bot})
        if callback:
            kind = "callback_query"
            event = CallbackQuery.model_validate({
                "id": "c", "chat_instance": "test", "from": dict(self.sender, id=uid),
                "message": raw, "data": callback,
            }, context={"bot": self.bot})
        self.bot.reset_mock()
        await picker.router.propagate_event(
            kind, event, bot=self.bot, user=self.actor, settings=self.cfg,
            state=self.state, raw_state=None, session=self.db,
        )
        result = None
        for call in self.bot.await_args_list:
            method = call.args[0]
            self.assertIsInstance(method, (SendMessage, AnswerCallbackQuery))
            if isinstance(method, SendMessage):
                self.assertEqual(method.chat_id, 701)
                result = method
        return result

    async def select(self, index=0):
        prompt = await self.fire(text="/era_chats")
        rows = prompt.reply_markup.keyboard
        self.assertEqual([row[0].text for row in rows[:-1]], list(chats.PRIVATE_TEAMS))
        request = rows[index][0].request_chat
        self.assertTrue(request.bot_is_member and request.chat_is_created)
        self.assertFalse(request.chat_is_channel or request.chat_has_username or request.chat_is_forum)
        self.assertIsNone(request.bot_administrator_rights)
        return await self.fire(choice=request.request_id)

    async def test_private_confirm_and_replay(self):
        self.db.add(Department(name="Внутренние связи"))
        await self.db.commit()
        for index, name in enumerate(chats.PRIVATE_TEAMS):
            self.group.title = name
            self.group.id -= 1
            preview = await self.select(index)
            self.assertIn("новый департамент", preview.text)
            self.assertNotIn("Подменённый", preview.text)
            self.assertEqual(len(list(await self.db.scalars(select(DepartmentChat)))), index)
            yes = preview.reply_markup.inline_keyboard[0][0].callback_data
            self.assertIn("на паузе", (await self.fire(callback=yes)).text)
            self.assertIsNone(await self.fire(callback=yes))
            did = await self.db.scalar(select(Department.id).where(Department.name == name))
            bound = await self.db.get(DepartmentChat, did)
            self.assertEqual((bound.enabled, bound.chat_id, bound.topic_id), (False, self.group.id, 0))
        self.assertEqual(len(list(await self.db.scalars(select(Department)))), 3)

    async def test_reserved_or_wrong_group(self):
        for title in ("Совет", "ЭРА | Совет", "Развитие сообщества", "Другая группа"):
            self.group.title = title
            self.assertIn("Повторите", (await self.select()).text)
        self.group.title = chats.PRIVATE_TEAMS[0]
        self.group.username = "unexpected"
        self.assertIn("Повторите", (await self.select()).text)
        self.group.username = None
        self.group.is_forum = True
        self.assertIn("Повторите", (await self.select()).text)
        self.assertIsNone(await self.db.scalar(select(DepartmentChat)))
        self.db.add(Department(id=1, name="Проектная деятельность"))
        await self.db.flush()
        for title in ("Совет", "Развитие сообщества"):
            with self.assertRaises(chats.BindingError):
                await chats.bind(self.db, self.actor, self.cfg, 1, self.group.id, title)

    async def test_cancel_change_and_access(self):
        self.assertIsNone(await self.fire(text="/era_chats", private=False))
        self.assertIsNone(await self.fire(text="/era_chats", uid=702))
        self.cfg.feature_goals_2027 = "OFF"
        self.assertIsNone(await self.fire(text="/era_chats"))
        self.cfg.feature_goals_2027 = "ALL"
        self.cfg.era_chair_user_id = 8
        self.assertIsNone(await self.fire(text="/era_chats"))
        self.cfg.era_chair_user_id = 1
        preview = await self.select()
        no = preview.reply_markup.inline_keyboard[1][0].callback_data
        self.assertIn("отменена", (await self.fire(callback=no)).text)
        preview = await self.select()
        yes = preview.reply_markup.inline_keyboard[0][0].callback_data
        self.cfg.era_chair_user_id = 8
        self.assertIsNone(await self.fire(callback=yes))
        self.cfg.era_chair_user_id = 1
        self.group.title = "Совет"
        self.assertIn("изменились", (await self.fire(callback=yes)).text)
        self.assertIsNone(await self.db.scalar(select(Department.id)))

    async def test_missing_permission_and_superseded_preview(self):
        self.bot.get_chat_member.return_value.status = "left"
        self.assertIn("доступ", (await self.select()).text)
        self.bot.get_chat_member.return_value.status = "administrator"
        first = await self.select()
        previous = first.reply_markup.inline_keyboard[0][0].callback_data
        second = await self.select()
        active = second.reply_markup.inline_keyboard[0][0].callback_data
        self.assertIsNone(await self.fire(callback=previous))
        self.assertIsNone(await self.db.scalar(select(Department.id)))
        self.bot.get_chat_member.return_value.status = "left"
        self.assertIn("изменились", (await self.fire(callback=active)).text)
        self.assertIsNone(await self.db.scalar(select(Department.id)))
        self.assertIsNone(await self.db.scalar(select(DepartmentChat)))

    async def test_concurrent_changes_and_rollback(self):
        preview = await self.select()
        yes = preview.reply_markup.inline_keyboard[0][0].callback_data
        self.db.add(Department(id=97, name=chats.PRIVATE_TEAMS[0]))
        await self.db.commit()
        self.assertIn("изменились", (await self.fire(callback=yes)).text)
        self.assertIsNone(await self.db.scalar(select(DepartmentChat)))
        # If the ID is already bound elsewhere a failed insert must roll back the new department.
        await chats.bind(self.db, self.actor, self.cfg, 97, self.group.id, self.group.title)
        await self.db.commit()
        self.group.title = chats.PRIVATE_TEAMS[1]
        preview = await self.select(1)
        yes = preview.reply_markup.inline_keyboard[0][0].callback_data
        self.assertIn("изменились", (await self.fire(callback=yes)).text)
        self.assertEqual(list(await self.db.scalars(select(Department.id))), [97])
        self.assertEqual(list(await self.db.scalars(select(DepartmentChat.department_id))), [97])

    async def test_existing_department_and_expired_request(self):
        self.db.add(Department(id=99, name="Департамент проектной деятельности"))
        await self.db.commit()
        prompt = await self.fire(text="/start era_chats")
        rid = prompt.reply_markup.keyboard[0][0].request_chat.request_id
        await self.state.update_data(**{picker.SLOT: {"until": 1, "uid": 1, "choices": {str(rid): self.group.title}}})
        self.assertIn("устарел", (await self.fire(choice=rid)).text)
        self.bot.get_chat.assert_not_awaited()
        preview = await self.select()
        self.assertNotIn("новый департамент", preview.text)
        await self.fire(callback=preview.reply_markup.inline_keyboard[0][0].callback_data)
        self.assertIsNotNone(await self.db.get(DepartmentChat, 99))
        self.assertIn("уже есть чат", (await self.select()).text)
