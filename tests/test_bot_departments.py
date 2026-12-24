"""Three departments instead of directions in the registration form and the bot menu."""
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config import Settings
from app.database import Base
from app.database.models import Department, Direction, User, UserDepartment, UserDirection
from app.handlers.participant.directions_block7 import department_view, departments_menu
from app.handlers.registration import _registration_review_text, registration_directions
from app.repositories.users import assign_interests
from app.services.seed_service import seed_reference_data
from app.states.registration import RegistrationStates
from app.utils.constants import CURRENT_DEPARTMENTS

NAMES = list(CURRENT_DEPARTMENTS.values())


def press(data):
    return NS(data=data, answer=AsyncMock(), message=NS(answer=AsyncMock(), edit_reply_markup=AsyncMock()))


def buttons(markup):
    return [b.text for row in markup.inline_keyboard for b in row]


class BotDepartmentsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.db = AsyncSession(engine, expire_on_commit=False)
        self.addAsyncCleanup(self.db.close)
        self.cfg = Settings(bot_token="0000000000:LOCAL_TEST_ONLY",
                            internal_department_chat_url="https://t.me/internal_test",
                            external_department_chat_url="https://t.me/external_test")
        await seed_reference_data(self.db, self.cfg)
        self.db.add_all([User(id=1, telegram_id=1, first_name="Старый", application_status="approved"),
                         User(id=2, telegram_id=2, first_name="Новый", application_status="approved")])
        old = await self.db.scalar(select(Department).where(Department.name == "Внутренние связи"))
        culture = await self.db.scalar(select(Direction).where(Direction.name == "Культура"))
        self.db.add_all([UserDepartment(user_id=1, department_id=old.id, status="member"),
                         UserDirection(user_id=1, direction_id=culture.id, status="member")])
        await self.db.commit()

    async def user(self, uid):
        self.db.expire_all()
        user = await self.db.get(User, uid)
        await self.db.refresh(user, ["departments", "directions"])
        for link in user.departments:
            await self.db.refresh(link, ["department"])
        return user

    async def test_form_offers_departments_and_survives_an_old_draft(self):
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=1, user_id=1))
        await state.set_state(RegistrationStates.directions)
        await state.update_data(selected_directions=["culture"])
        done = press("reg:dir:done")
        await registration_directions(done, state)
        self.assertEqual(await state.get_state(), RegistrationStates.directions.state)  # old option alone is not an answer
        for key in ("community", "projects"):
            call = press(f"reg:dir:{key}")
            await registration_directions(call, state)
        shown = buttons(call.message.edit_reply_markup.await_args.kwargs["reply_markup"])
        self.assertEqual([x.removeprefix("✓ ") for x in shown[:3]], NAMES)
        self.assertNotIn("Культура", " ".join(shown))
        await registration_directions(press("reg:dir:done"), state)
        data = await state.get_data()
        self.assertEqual(data["departments"], ["Проектная деятельность", "Развитие сообщества"])
        self.assertIn("Интересы: Проектная деятельность, Развитие сообщества", _registration_review_text(data))
        self.assertIn("Интересы: Культура", _registration_review_text({"directions": ["Культура"]}))

        user = await self.user(1)
        await assign_interests(self.db, user, data["departments"], data["directions"])
        await self.db.commit()
        user = await self.user(1)
        self.assertEqual({x.department.name for x in user.departments}, set(data["departments"]))
        self.assertEqual(len(user.directions), 1)

    async def test_menu_lets_choose_and_keeps_earlier_membership(self):
        user = await self.user(1)
        call = press("departments:menu")
        await departments_menu(call, user, self.cfg)
        shown = buttons(call.message.answer.await_args.kwargs["reply_markup"])
        self.assertEqual(shown[:3], NAMES)
        self.assertIn("💬 Чат внутренних связей", shown)

        for _ in range(2):  # a second tap adds nothing
            await department_view(press("department:choose:projects"), user, self.cfg, self.db)
        await self.db.commit()
        user = await self.user(1)
        self.assertEqual({(x.department.name, x.status) for x in user.departments},
                         {("Внутренние связи", "member"), ("Проектная деятельность", "interested")})
        self.assertEqual(len(user.directions), 1)

        newcomer = await self.user(2)
        call = press("departments:menu")
        await departments_menu(call, newcomer, self.cfg)
        self.assertNotIn("💬 Чат внутренних связей", buttons(call.message.answer.await_args.kwargs["reply_markup"]))

    async def test_old_buttons_open_the_new_menu(self):
        user = await self.user(2)
        for data in ("department:view:internal", "department:select_direction:1"):
            call = press(data)
            await department_view(call, user, self.cfg, self.db)
            self.assertEqual(buttons(call.message.answer.await_args.kwargs["reply_markup"])[:3], NAMES)
        self.assertEqual((await self.user(2)).departments, [])


if __name__ == "__main__":
    unittest.main()
