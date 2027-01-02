"""Plan load over isolated SQLite: all-or-nothing check, no repeats, one message per leader."""
import tempfile
from datetime import datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiogram.dispatcher.event.bases import SkipHandler

from openpyxl import Workbook
from sqlalchemy import select

from app.database.models import Task, User
from app.handlers.leader import plan_import
from app.services.goals_2027 import roster
from app.services.leader_space import act
from app.services.plan_import_2027 import COLUMNS, PlanError, load_plan, read_plan
from tests import test_leader_space as base

ROWS = [
    (1, "Департамент проектной деятельности", "Личная — руководитель", "Календарь", "Собрать", datetime(2027, 1, 22), 0, 1),
    (2, "Департамент проектной деятельности", "Личная — заместитель", "Стандарт", "Описать", datetime(2027, 1, 29), 0, 1),
    (3, "Департамент проектной деятельности", "Общая", "Маршрут", "Провести", datetime(2027, 1, 31), 150, 4),
    (4, "Правовая помощь", "Общая", "Аудит", "Проверить", datetime(2027, 1, 31), 150, 3),
]


class PlanTests(base.SpaceTests):
    def plan(self, rows):
        book = Workbook()
        book.active.title = "Задачи"
        for line in (COLUMNS, *rows):
            book.active.append(line)
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "plan.xlsx")
            book.save(path)
            return read_plan(path, self.now)

    async def load(self, rows, actor=base.CHAIR):
        people = await roster(self.db, self.cfg, self.now.date())
        result = await load_plan(self.db, await self.db.get(User, actor), people, self.now, "h1", self.plan(rows))
        await self.db.commit()
        return len(result[0]), result[1]

    async def test_load_assigns_once_and_sends_one_message_per_leader(self):
        self.assertEqual(await self.load(ROWS), (4, 2))
        tasks = {t.title: t for t in await self.db.scalars(select(Task))}
        self.assertEqual([tasks[n].assignee_id for n in ("Календарь", "Стандарт", "Маршрут", "Аудит")],
                         [base.PROJECTS, None, base.PROJECTS, base.CHAIR])
        self.assertEqual((tasks["Маршрут"].points, tasks["Маршрут"].max_participants), (150, 4))
        self.assertEqual(tasks["Маршрут"].deadline.replace(tzinfo=None), datetime(2027, 1, 31, 19, 59))
        notes = await self.notes(base.PROJECTS)
        self.assertEqual(len(notes), 1)
        self.assertIn("Вам переданы задачи: 2", notes[0])
        self.assertEqual(await self.notes(base.CHAIR), [])

        people = await roster(self.db, self.cfg, self.now.date())
        await act(self.db, tasks["Маршрут"].id, "cancel", await self.db.get(User, base.CHAIR), people, self.now)
        extra = (5, "Пресс-служба", "Общая", "Афиша", "Сделать", datetime(2027, 2, 1), 40, 1)
        self.assertEqual(await self.load(ROWS), (0, 0))
        self.assertEqual(await self.load([*ROWS, extra]), (1, 1))

    async def test_chair_sees_recipients_before_loading_with_a_button(self):
        book = Workbook()
        book.active.title = "Задачи"
        for line in (COLUMNS, *ROWS):
            book.active.append(line)
        buffer = BytesIO()
        book.save(buffer)
        bot = SimpleNamespace(download=AsyncMock(side_effect=lambda _: BytesIO(buffer.getvalue())))
        source = SimpleNamespace(document=SimpleNamespace(file_size=9000), reply=AsyncMock())
        call = SimpleNamespace(answer=AsyncMock(), data="", message=SimpleNamespace(
            reply_to_message=source, answer=AsyncMock(), edit_reply_markup=AsyncMock()))
        chair, other = [await self.db.get(User, uid) for uid in (base.CHAIR, base.DEPUTY)]
        with patch.object(plan_import, "datetime", SimpleNamespace(now=lambda _: self.now)):
            with self.assertRaises(SkipHandler):
                await plan_import.show_plan(source, other, self.db, self.cfg, bot)
            await plan_import.show_plan(source, chair, self.db, self.cfg, bot)
            text, markup = source.reply.await_args.args[0], source.reply.await_args.kwargs["reply_markup"]
            self.assertIn("• Человек 3: 2, первый срок 22.01", text)
            self.assertIn("Ваши задачи, без сообщения: 1", text)
            self.assertIn("• Заместитель руководителя департамента проектной деятельности: 1", text)
            self.assertEqual(list(await self.db.scalars(select(Task))), [])

            call.data = "plan27:go:" + "0" * 12
            await plan_import.decide(call, chair, self.db, self.cfg, bot)
            self.assertIn("что-то изменилось", call.message.answer.await_args.args[0])
            self.assertEqual(list(await self.db.scalars(select(Task))), [])
            chair, other = [await self.db.get(User, uid) for uid in (base.CHAIR, base.DEPUTY)]

            call.data = markup.inline_keyboard[0][0].callback_data
            await plan_import.decide(call, other, self.db, self.cfg, bot)
            self.assertEqual(list(await self.db.scalars(select(Task))), [])
            await plan_import.decide(call, chair, self.db, self.cfg, bot)
            self.assertIn("Загружено задач: 4. Уже у людей: 2", call.message.answer.await_args.args[0])
            self.assertEqual(len(await self.notes(base.PROJECTS)), 1)
            await plan_import.show_plan(source, chair, self.db, self.cfg, bot)
            self.assertIn("уже загружен", source.reply.await_args.args[0])

    async def test_one_wrong_row_stops_the_whole_plan(self):
        wrong = [(5, "Спорт", *ROWS[2][2:]), (6, *ROWS[0][1:6], 50, 1), (7, *ROWS[2][1:5], datetime(2027, 1, 1), 0, 1),
                 (8, "Пресс-служба", "Личная — заместитель", *ROWS[1][3:]), ROWS[0]]
        with self.assertRaises(PlanError) as caught:
            self.plan([*ROWS, *wrong])
        self.assertEqual([line.split(":")[0] for line in str(caught.exception).splitlines()],
                         ["№5", "№6", "№7", "№8", "№1"])
        with self.assertRaises(PlanError):
            await self.load(ROWS, actor=base.DEPUTY)

    async def test_task_already_set_by_hand_stops_the_load(self):
        await self.task(base.CHAIR, "projects", title="Маршрут")
        with self.assertRaisesRegex(PlanError, "Маршрут"):
            await self.load(ROWS)


# Only the shared setup is reused: the inherited cases already run in their own module.
for name in [n for n in dir(base.SpaceTests) if n.startswith("test_")]:
    setattr(PlanTests, name, None)
