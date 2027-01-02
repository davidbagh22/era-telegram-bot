"""Isolated ASGI and SQLite coverage. No bot, scheduler or external connections."""
import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from datetime import date, datetime, timedelta, timezone

from fastapi import FastAPI
from pypdf import PdfReader
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_bot, get_current_user, get_session, get_settings
from app.api.v1.goals_2027 import clock, router
from app.config import Settings
from app.database import Base
from app.database.models import (
    AuditLog, Department, Office, PortfolioItem, Project, ProjectMember, Task, TaskDelivery, TaskSubmission, User, UserOffice,
)
from app.database.partners import Partner, PartnerInitiative
from app.database.system_models import NotificationDelivery
from app.services import department_chats as chats
from app.services import goals_2027_reminders as reminders
from app.services.goals_2027 import evaluate, team_progress
from app.services.goals_2027_calendar import agenda, task_reminders
from app.services.goals_2027_plan import END, POSITIONS, PROGRESS, START, WEIGHTS, YEREVAN

JAN = datetime(2027, 1, 1, tzinfo=YEREVAN).astimezone(timezone.utc)


def marks(value):
    return dict.fromkeys(WEIGHTS, value)


class PlanTests(unittest.TestCase):
    def test_weights_and_thresholds(self):
        self.assertEqual([w for _, w in WEIGHTS.values()], [40, 20, 15, 15, 10])
        self.assertEqual(evaluate(dict(marks(0), goals=100))["score"], 40)
        for value, status in [(90, "Высокая эффективность"), (89, "Хороший результат"),
                              (75, "Хороший результат"), (74, "Требуется улучшение"),
                              (60, "Требуется улучшение"), (59, "Индивидуальный разбор")]:
            self.assertEqual(evaluate(marks(value))["status"], status)
        self.assertEqual(team_progress(dict.fromkeys(PROGRESS, 0)), 0)
        self.assertEqual(team_progress(dict(dict.fromkeys(PROGRESS, 0), reach=10**7)), 14)
        self.assertEqual(team_progress(dict.fromkeys(PROGRESS, 10**7)), 100)

    def test_calendar_overlaps_and_boundaries(self):
        self.assertEqual(len(agenda(date(2027, 4, 30))), 3)  # Friday, month-end and evaluation
        self.assertIn("Итоги первого полугодия", agenda(END))
        self.assertIn("Отчёт и задачи недели", agenda(date(2027, 1, 4)))
        self.assertIn("Цели нового месяца", agenda(START))
        self.assertFalse(agenda(END + timedelta(days=1)))
        self.assertEqual(task_reminders(JAN)["assignee"], JAN - timedelta(hours=24))


class GoalsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.db = AsyncSession(self.engine, expire_on_commit=False)
        self.now = datetime(2027, 6, 15, 12, tzinfo=YEREVAN)
        self.cfg = Settings(bot_token="0000000000:TEST_ONLY", feature_goals_2027="ALL",
                            era_chair_user_id=1, goals_2027_appointments={"deputy": 21, "press": 31})
        self.users = {i: User(id=i, telegram_id=700+i, first_name=f"Человек {i}",
                              application_status="approved", role="admin" if i == 4 else "participant")
                      for i in range(1, 7)}
        self.actor = self.users[3]
        self.db.add_all(self.users.values())
        for i in (2, 3):
            self.db.add(Office(id=i, title=POSITIONS["deputy" if i == 2 else "press"][0]))
            self.db.add(UserOffice(id=i*10+1, office_id=i, user_id=i, starts_at=START, appointed_by=1))
        self.db.add(Project(id=1, author_id=3, title="Пример", short_description="Тест", status="completed"))
        self.db.add(Partner(id=1, name="Школа", description="Фиктивный партнёр"))
        self.db.add(PartnerInitiative(id=1, partner_id=1, title="Обмен", description="Обмен", category="international"))
        await self.db.commit()
        self.bot = SimpleNamespace(
            id=303, get_chat=AsyncMock(return_value=SimpleNamespace(
                type="supergroup", id=-1002222, title="ЭРА", is_forum=False, permissions=None,
            )), get_chat_member=AsyncMock(return_value=SimpleNamespace(status="administrator")),
            send_message=AsyncMock(side_effect=AssertionError("Unexpected outbound delivery")),
        )
        app = FastAPI()
        app.dependency_overrides[get_bot] = lambda: self.bot
        app.include_router(router)
        app.dependency_overrides[get_current_user] = lambda: self.actor
        app.dependency_overrides[get_settings] = lambda: self.cfg
        app.dependency_overrides[clock] = lambda: self.now

        async def isolated():
            yield self.db
            await self.db.commit()
        app.dependency_overrides[get_session] = isolated
        self.api = AsyncClient(transport=ASGITransport(app=app), base_url="http://test/goals-2027/")

    async def asyncTearDown(self):
        await self.api.aclose()
        await self.db.close()
        await self.engine.dispose()

    async def read(self, path="dashboard"):
        response = await self.api.get(path)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("no-store", response.headers["cache-control"])
        return response.json()

    async def test_bind_pause_and_unique_verified_destination(self):
        self.db.add_all([Department(id=1, name="А"), Department(id=2, name="Б")])
        await self.db.commit()
        self.cfg.bot_username = "@ERA_1bot"
        self.assertNotIn("picker_bot", await self.read())
        path = "departments/1/chat"
        body = {"target": "https://t.me/era_group"}
        self.assertEqual((await self.api.post(path, json=body)).status_code, 403)
        self.bot.get_chat.assert_not_awaited()
        self.actor = self.users[1]
        self.assertEqual((await self.read())["picker_bot"], "ERA_1bot")
        self.cfg.bot_username = "invalid/redirect"
        self.assertNotIn("picker_bot", await self.read())
        self.assertEqual((await self.api.post(path, json={"target": "https://t.me/+secret"})).status_code, 409)
        self.assertEqual((await self.api.post(path, json=body)).status_code, 200)
        result = (await self.read())["departments"][0]["chat"]
        self.assertFalse(result["enabled"])
        self.assertEqual((await self.api.post("departments/2/chat", json=body)).status_code, 409)
        toggle = {"revision": result["revision"], "action": "enable"}
        self.assertEqual((await self.api.patch(path, json=toggle)).status_code, 409)
        self.cfg.department_task_delivery_enabled = True
        self.assertEqual((await self.api.patch(path, json=toggle)).status_code, 200)
        self.assertEqual((await self.api.patch(path, json=toggle)).status_code, 409)
        row = (await self.read())["departments"][0]["chat"]
        self.assertTrue(row["enabled"])
        self.assertEqual((await self.api.patch(path, json={"revision": row["revision"], "action": "unbind"})).status_code, 200)
        self.assertIsNone((await self.read())["departments"][0]["chat"])
        self.bot.send_message.assert_not_awaited()

    async def test_topic_delivery_rechecks_content_private_exclusion_and_binding(self):
        self.actor = self.users[1]
        self.db.add(Department(id=1, name="Партнёры"))
        await self.db.flush()
        row = await chats.bind(self.db, self.actor, self.cfg, 1, -1009001, "Тест", 390)
        self.cfg.department_task_delivery_enabled = True
        await chats.change(self.db, self.actor, self.cfg, 1, row.revision, "enable")
        await self.db.commit()
        self.bot.get_chat.return_value = SimpleNamespace(
            type="supergroup", id=-1009001, title="Тест", is_forum=True,
        )
        tasks = []
        for i in range(6):
            task = Task(title=f"Задача {i}", description="А < Б", creator_id=1, department_id=1,
                        task_type="private" if i == 0 else "challenge", assignee_id=2 if i == 1 else None,
                        status="published")
            self.db.add(task)
            await self.db.flush()
            await chats.enqueue(self.db, self.cfg, task, self.actor)
            tasks.append(task)
        await self.db.commit()
        receipts = list(await self.db.scalars(select(TaskDelivery).order_by(TaskDelivery.id)))
        self.assertEqual(len(receipts), 4)
        self.assertEqual([r.task_id for r in receipts], [t.id for t in tasks[2:]])
        with patch.object(chats, "safe_send_once", new_callable=AsyncMock) as send:
            send.return_value = SimpleNamespace(status="sent", message_id=12, error_code=None)
            for _ in range(2):
                await chats.deliver_one(self.db, self.bot, self.cfg, receipts[0])
            send.assert_awaited_once()
            self.assertEqual(send.await_args.kwargs["message_thread_id"], 390)
            self.assertEqual(send.await_args.args[2], -1009001)
            self.assertIn("А &lt; Б", send.await_args.args[3])
            self.bot.get_chat.return_value.title = "Совет"
            await chats.deliver_one(self.db, self.bot, self.cfg, receipts[3])
            self.assertEqual((receipts[3].status, receipts[3].error), ("cancelled", "org_chat_reserved"))
            self.bot.get_chat.return_value.title = "Тест"
            tasks[3].title = "Содержимое изменено"
            await self.db.commit()
            await chats.deliver_one(self.db, self.bot, self.cfg, receipts[1])
            self.assertEqual(receipts[1].status, "cancelled")
            await chats.change(self.db, self.actor, self.cfg, 1, row.revision, "unbind")
            await self.db.commit()
            replacement = await chats.bind(self.db, self.actor, self.cfg, 1, -1009101, "Другая", 881)
            await chats.change(self.db, self.actor, self.cfg, 1, replacement.revision, "enable")
            await self.db.commit()
            await chats.deliver_one(self.db, self.bot, self.cfg, receipts[2])
            self.assertEqual(receipts[2].status, "cancelled")
            send.assert_awaited_once()

    async def test_chair_can_link_and_revoke_only_valid_appointments(self):
        path = "positions/community"
        self.db.add(Office(id=5, title="Развитие сообщества"))
        self.db.add(UserOffice(id=51, office_id=5, user_id=5, starts_at=START, appointed_by=1))
        self.db.add(UserOffice(id=52, office_id=5, user_id=6, starts_at=START, appointed_by=4))
        await self.db.commit()
        body = {"previous_id": None, "appointment_id": 51}
        self.assertEqual((await self.api.put(path, json=body)).status_code, 403)
        self.actor = self.users[1]
        self.assertEqual((await self.api.put("positions/chair", json=body)).status_code, 403)
        for bad in (31, 52, 111):
            self.assertEqual((await self.api.put(path, json=dict(body, appointment_id=bad))).status_code, 409)
        linked = await self.api.put(path, json=body)
        self.assertEqual(linked.status_code, 200)
        self.assertEqual(linked.json()["tasks_created"], len(POSITIONS["community"][1]))
        self.assertEqual((await self.api.put(path, json=body)).status_code, 409)
        from app.database.recruitment_2027 import RecruitmentDelivery
        welcome = await self.db.scalar(select(RecruitmentDelivery).where(RecruitmentDelivery.kind == "welcome"))
        self.assertEqual((welcome.user_id, welcome.status), (5, "queued"))
        self.actor = self.users[5]
        self.assertEqual((await self.read())["roles"], ["community"])
        self.assertNotIn("appointments", await self.read())
        self.actor = self.users[1]
        revoked = await self.api.put(path, json={"previous_id": 51, "appointment_id": None})
        self.assertEqual(revoked.json()["handed_over"], len(POSITIONS["community"][1]))
        moved = set(await self.db.scalars(select(Task.assignee_id).where(Task.assignee_id.in_((1, 5)))))
        self.assertEqual(moved, {1})
        self.actor = self.users[5]
        self.assertEqual((await self.api.get("dashboard")).status_code, 403)
        self.actor = self.users[1]
        relinked = await self.api.put(path, json={"previous_id": None, "appointment_id": 51})
        self.assertEqual(relinked.status_code, 200, relinked.text)  # the welcome card is not inserted twice

    async def test_calendar_digests_are_private_scoped_and_off_by_default(self):
        monday = datetime(2027, 1, 4, 10, 0, tzinfo=YEREVAN)
        await reminders.send_due(self.bot, self.cfg, None, now=monday)
        self.bot.send_message.assert_not_awaited()
        for uid, hours, status, label in [(3, 24, "in_progress", "Ещё сутки"), (3, -24, "new", "Задержка"),
                                          (3, 24, "completed", "Закрыто"), (4, 24, "new", "Чужое")]:
            self.db.add(Task(creator_id=1, title=label, description="Тест", assignee_id=uid, status=status,
                             deadline=(monday + timedelta(hours=hours)).astimezone(timezone.utc)))
        await self.db.commit()
        messages = await reminders.due(self.db, self.cfg, monday)
        self.assertEqual({uid for uid, _, text in messages if "Задержка" in text}, {702})
        self.assertEqual({uid for uid, _, text in messages if "Ещё сутки" in text}, {703})
        self.assertFalse(any("Чужое" in text or "Закрыто" in text for _, _, text in messages))
        self.assertEqual(len({key for _, key, _ in messages}), len(messages))
        self.cfg.feature_goals_2027 = "TESTERS"
        self.cfg.feature_tester_ids = [703]
        self.assertEqual({uid for uid, _, _ in await reminders.due(self.db, self.cfg, monday)}, {703})

    async def test_monday_draft_and_calendar_summary_are_personal(self):
        monday = datetime(2027, 2, 8, 10, tzinfo=YEREVAN)
        self.now = monday
        for days, owner, name in [(-3, 3, "Пятница"), (-9, 3, "До отчётной недели"), (3, 3, "Выпуск"),
                                  (4, 2, "Совещание"), (5, 4, "Чужая задача")]:
            at = (monday + timedelta(days=days)).astimezone(timezone.utc)
            self.db.add(Task(creator_id=1, title=name, description="Тест", assignee_id=owner,
                             status="completed" if days < 0 else "new", deadline=at, updated_at=at))
        await self.db.commit()
        work = (await self.read())["tasks"]["completed"]
        self.assertEqual([x["title"] for x in work if x["report_result"]], ["Пятница"])
        messages = await reminders.due(self.db, self.cfg, monday)
        self.assertEqual({uid for uid, _, text in messages if "Выпуск" in text}, {703})
        self.assertEqual({uid for uid, _, text in messages if "Совещание" in text}, {702})
        self.assertFalse(any("Чужая задача" in text for _, _, text in messages))
        self.assertTrue(any("выполнено задач — 1" in text and "Прогресс команды" in text
                            for uid, _, text in messages if uid == 703))
        self.assertFalse(any("эффективность" in text for _, _, text in messages))

    async def test_common_goals_and_own_part_for_the_feed(self):
        data = (await self.api.get("summary")).json()
        self.assertEqual(len(data["goals"]), 10)
        self.assertEqual([m["key"] for m in data["mine"]], ["press"])
        self.assertTrue(data["mine"][0]["goals"])
        self.actor = self.users[5]
        self.assertEqual((await self.api.get("summary")).status_code, 403)

    async def test_digest_survives_a_restart_and_goes_once(self):
        monday = datetime(2027, 2, 8, 10, tzinfo=YEREVAN)
        early = {key for _, key, _ in await reminders.due(self.db, self.cfg, monday)}
        late = {key for _, key, _ in await reminders.due(self.db, self.cfg, monday + timedelta(hours=2, minutes=40))}
        self.assertTrue(early)
        self.assertEqual(early, late)
        self.assertEqual(await reminders.due(self.db, self.cfg, monday + timedelta(hours=3, minutes=1)), [])
        self.cfg.goals_2027_reminders_enabled, self.cfg.dev_auth_enabled = True, False
        key = "goals-2027:" + min(early)
        self.db.add(NotificationDelivery(delivery_key=key, chat_id=703, notification_type="leadership_h1",
                                         status="sent", payload_hash="old text"))
        await self.db.commit()
        with patch.object(reminders, "safe_send_once", new_callable=AsyncMock,
                          side_effect=RuntimeError("one broken message")) as send:
            await reminders.send_due(self.bot, self.cfg, async_sessionmaker(self.engine), now=monday)
        self.assertEqual({c.kwargs["delivery_key"] for c in send.await_args_list},
                         {"goals-2027:" + k for k in early} - {key})

    async def test_private_links_and_final_day_overdue(self):
        self.cfg.miniapp_url = "https://example.invalid/app/"
        self.cfg.miniapp_auth_secret = "test"
        self.cfg.goals_2027_reminders_enabled = True
        self.cfg.dev_auth_enabled = False
        deadline = datetime(2027, 6, 30, 10, tzinfo=YEREVAN)
        self.db.add(Task(id=91, creator_id=1, title="Последний день", description="Тест", assignee_id=3,
                         status="in_progress", deadline=deadline.astimezone(timezone.utc)))
        await self.db.commit()
        factory = async_sessionmaker(self.engine)
        with patch.object(reminders, "safe_send_once", new_callable=AsyncMock) as send:
            await reminders.send_due(self.bot, self.cfg, factory, now=deadline - timedelta(days=1))
            self.assertEqual(send.await_count, 1)
            call = send.await_args
            self.assertEqual(call.args[2], 703)
            self.assertIn("eraPath=tasks%2F91", call.kwargs["reply_markup"].inline_keyboard[0][0].web_app.url)
            send.reset_mock()
            await reminders.send_due(self.bot, self.cfg, factory, now=deadline + timedelta(days=1))
            self.assertEqual(send.await_count, 1)
            call = send.await_args
            self.assertEqual(call.args[2], 702)
            self.assertIn("Просрочено", call.args[3])
            self.assertIn("eraPath=goals-2027", call.kwargs["reply_markup"].inline_keyboard[0][0].web_app.url)
            send.reset_mock()
            await reminders.send_due(self.bot, self.cfg, factory, now=deadline + timedelta(days=2))
            send.assert_not_awaited()
        self.bot.send_message.assert_not_awaited()

    async def test_protocol_access_pdf_and_idempotent_private_task(self):
        data = {"reference": "01 / 01", "meeting": "2027-06-12T15:00:00+04:00",
                "circulated": "2027-06-11T17:00:00+04:00", "participants": "Совет",
                "speaker": "Секретарь", "materials": "Повестка", "proposal": "Встреча <команды>",
                "votes": [5, 1, 0, 1]}
        self.assertEqual((await self.api.post("minutes", json=data)).status_code, 403)
        self.actor = self.users[1]
        self.assertEqual((await self.api.post("minutes", json=dict(data, votes=[5, 3, 0, 0]))).status_code, 422)
        first = (await self.api.post("minutes", json=data)).json()
        self.assertTrue(first["late"])
        self.assertEqual((await self.api.post("minutes", json=data)).json(), first)
        path = f"minutes/{first['id']}"
        self.assertEqual((await self.api.get(path + "/pdf")).status_code, 404)
        self.assertEqual((await self.api.post(path + "/decision", json={"approve": False})).status_code, 422)
        decision = {"approve": True, "title": "Встреча", "executor": 3, "result": "Подготовить программу",
                    "deadline": "2027-06-21T18:00:00+04:00"}
        for change in (True, False):
            response = await self.api.post(path + "/decision", json=decision)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["changed"], change)
        tasks = list(await self.db.scalars(select(Task)))
        self.assertEqual(len(tasks), 1)
        self.assertEqual((tasks[0].assignee_id, tasks[0].task_type), (3, "private"))
        from app.database.recruitment_2027 import RecruitmentDelivery
        notices = list(await self.db.scalars(select(RecruitmentDelivery).where(
            RecruitmentDelivery.kind == "council_task")))
        self.assertEqual([(n.user_id, n.status) for n in notices], [(3, "queued")])
        pdf = await self.api.get(path + "/pdf")
        self.assertEqual(pdf.status_code, 200)
        self.assertIn("Подготовить программу", PdfReader(BytesIO(pdf.content)).pages[0].extract_text())
        self.actor = self.users[3]
        self.assertEqual((await self.api.get(path + "/pdf")).status_code, 403)
        self.assertNotIn("minutes", await self.read())
        self.bot.send_message.assert_not_awaited()

    async def test_personal_report_updates_one_row_and_reaches_deputy(self):
        for result in ["Первый итог", "Готова программа"]:
            response = await self.api.post("week", json={"result": result, "next_step": "Репетиция"})
            self.assertEqual(response.status_code, 200, response.text)
        data = await self.read()
        self.assertEqual(len(data["reports"]), 1)
        self.assertNotIn("weekly", data)
        self.assertEqual([a["target"] for a in data["annual"]], [12, 12, 2, 3, 1])
        from app.database.recruitment_2027 import RecruitmentDelivery
        risky = {"result": "Готова программа", "next_step": "Ищем замену", "help": "Нужен зал", "risk": True}
        for _ in range(2):
            self.assertEqual((await self.api.post("week", json=risky)).status_code, 200)
        alerts = list(await self.db.scalars(select(RecruitmentDelivery).where(RecruitmentDelivery.kind == "risk")))
        self.assertEqual([a.user_id for a in alerts], [2])  # once, only to the deputy
        self.assertTrue(alerts[0].text.startswith("Серьёзный риск"))
        self.actor = self.users[2]
        self.assertIn("Готова программа", [r["result"] for r in (await self.read())["weekly"]])
        self.actor = self.users[5]
        self.assertEqual((await self.api.post("week", json={"result": "Тест", "next_step": "Цель"})).status_code, 403)

    async def test_explicit_department_preview_blocks_stale_wrong_routes(self):
        self.actor = self.users[1]
        self.db.add(Department(id=1, name="Проекты"))
        await self.db.flush()
        row = await chats.bind(self.db, self.actor, self.cfg, 1, -1009012, "Проекты", 7)
        self.cfg.department_task_delivery_enabled = True
        await chats.change(self.db, self.actor, self.cfg, 1, row.revision, "enable")
        await self.db.commit()
        route = (await self.read())["routes"][0]
        self.assertEqual(route["topic"], 7)
        path = "departments/1/task"
        payload = {"title": "Встреча", "description": "Помочь команде", "deadline": "2037-06-20T15:00:00+04:00",
                   "points": 80, "capacity": 5, "revision": route["revision"]}
        self.actor = self.users[3]
        self.assertFalse((await self.read())["routes"])
        self.assertEqual((await self.api.post(path, json=payload)).status_code, 403)
        self.actor = self.users[1]
        self.assertEqual((await self.api.post(path, json=dict(payload, revision="a"*32))).status_code, 409)
        res = await self.api.post(path, json=payload)
        self.assertEqual(res.status_code, 200, res.text)
        task = await self.db.get(Task, res.json()["id"])
        self.assertEqual(task.department_id, 1)
        self.assertEqual(task.task_type, "challenge")
        receipts = list(await self.db.scalars(select(TaskDelivery)))
        self.assertEqual([(d.status, d.chat_id, d.message_thread_id) for d in receipts], [("queued", -1009012, 7)])
        self.bot.send_message.assert_not_awaited()

    async def test_rollout_membership_and_no_implicit_admin(self):
        self.assertEqual(Settings(bot_token="0000000000:TEST_ONLY").feature_goals_2027, "OFF")
        self.cfg.feature_goals_2027 = "OFF"
        self.assertEqual((await self.api.get("community")).status_code, 404)
        self.cfg.feature_goals_2027 = "ALL"
        for uid in (4, 5):
            self.actor = self.users[uid]
            public = await self.read("community")
            self.assertEqual(set(public), {"totals", "can_open", "as_of"})
            self.assertFalse(public["can_open"])
            self.assertEqual((await self.api.get("dashboard")).status_code, 403)
        self.actor.is_archived = True
        self.assertEqual((await self.api.get("community")).status_code, 403)

    async def test_assignment_revocation_and_multiple_roles(self):
        self.db.add(Office(id=4, title="Секретарь"))
        self.db.add(UserOffice(id=41, office_id=4, user_id=3, starts_at=START, appointed_by=1))
        self.cfg.goals_2027_appointments["secretary"] = 41
        await self.db.commit()
        data = await self.read()
        self.assertCountEqual(data["roles"], ["press", "secretary"])
        self.assertEqual(len(data["goals"]), 10)
        self.assertEqual(len(data["indicators"]), 7)
        self.assertEqual(sum(len(p["goals"]) for p in data["positions"]), 60)
        self.assertIsNone(data["assessment"])
        self.assertIsNone(data["cohort"])
        self.assertFalse(data["reviewees"])
        (await self.db.get(UserOffice, 31)).is_active = False
        await self.db.commit()
        self.assertEqual((await self.read())["roles"], ["secretary"])
        (await self.db.get(UserOffice, 41)).ends_at = self.now.date() - timedelta(days=1)
        await self.db.commit()
        self.assertEqual((await self.api.get("dashboard")).status_code, 403)
        self.assertFalse((await self.read("community"))["can_open"])

    async def test_private_assessment_access_and_validation(self):
        path = "assessment/3"
        self.assertEqual((await self.api.put(path, json=marks(100))).status_code, 403)
        self.actor = self.users[2]
        self.assertEqual((await self.api.put("assessment/2", json=marks(99))).status_code, 403)
        for bad in [marks(101), marks(True), {}, dict(marks(80), extra=0)]:
            self.assertEqual((await self.api.put(path, json=bad)).status_code, 422)
        self.assertEqual((await self.api.put(path, json=marks(80))).status_code, 200)
        for uid in (1, 2, 3):
            self.actor = self.users[uid]
            self.assertEqual((await self.read(path))["assessment"]["score"], 80)
            self.assertNotIn("assessment", await self.read("community"))
        self.assertEqual((await self.read())["assessment"]["score"], 80)
        self.assertEqual((await self.api.get("assessment/2")).status_code, 403)
        self.actor = self.users[4]
        self.assertEqual((await self.api.get(path)).status_code, 403)

    async def test_idempotent_results_and_revocation(self):
        project, initiative = "outcomes/projects/1", "outcomes/initiatives/1"
        body = {"occurred_on": "2027-01-01"}
        self.assertEqual((await self.api.put(project, json=body)).status_code, 403)
        self.actor = self.users[1]
        for invalid in ("2026-12-31", "2027-06-16", "2027-07-01"):
            self.assertEqual((await self.api.put(project, json={"occurred_on": invalid})).status_code, 422)
        self.assertEqual((await self.api.put(project, json=dict(body, reach=100))).status_code, 422)
        for changed in (True, False):
            self.assertEqual((await self.api.put(project, json=body)).json(), {"changed": changed})
        self.assertEqual((await self.read("community"))["totals"]["projects"], 53)
        self.assertEqual((await self.api.put(initiative, json=body)).status_code, 200)
        self.assertEqual((await self.api.delete(project)).status_code, 200)
        self.assertEqual((await self.read("community"))["totals"],
                         {"members": 6, "leaders": 0, "initiatives": 146, "projects": 52})
        self.assertEqual((await self.api.delete(project)).json(), {"changed": False})
        self.assertEqual((await self.api.put("outcomes/projects/99", json=body)).status_code, 404)

    async def test_first_lead_is_a_person_not_a_project_or_its_author(self):
        for i in (2, 3, 4):
            self.db.add(Project(id=i, title=str(i), author_id=5, short_description="Тест", status="in_progress"))
        for uid, pid, hours in [(2, 1, -1), (2, 2, 5), (3, 2, 0), (3, 3, 50), (4, 4, 10)]:
            self.db.add(ProjectMember(project_id=pid, user_id=uid, contribution_status="confirmed",
                                      contribution_role_title="Наставник" if uid == 4 else "Руководитель проекта",
                                      contribution_confirmed_by=1, contribution_confirmed_at=JAN + timedelta(hours=hours)))
        await self.db.commit()
        self.assertEqual((await self.read("community"))["totals"]["leaders"], 1)
        for row in await self.db.scalars(select(ProjectMember).where(ProjectMember.user_id == 3)):
            row.contribution_status = "unconfirmed"
        await self.db.commit()
        self.assertEqual((await self.read("community"))["totals"]["leaders"], 0)

    async def test_ninety_day_window_and_user_scoped_views(self):
        for uid, days in [(3, 0), (4, 1), (5, 155)]:
            self.db.add(AuditLog(action="user.approved", entity_type="user", entity_id=uid,
                                 created_at=JAN+timedelta(days=days)))
        for i, uid, day in [(1, 3, 2), (2, 3, 89), (3, 4, 2), (4, 4, 91)]:
            stamp = JAN + timedelta(days=day)
            self.db.add(Task(id=i, title=str(i), creator_id=1, assignee_id=uid, status="completed",
                             description="Тест", updated_at=stamp, deadline=stamp))
            self.db.add(TaskSubmission(user_id=uid, task_id=i, reviewed_by=1, status="approved", updated_at=stamp))
        self.db.add(Task(title="Моя задача", creator_id=1, assignee_id=3, status="in_progress",
                         description="Тест", deadline=self.now.astimezone(timezone.utc)-timedelta(hours=2)))
        self.db.add(PortfolioItem(title="Чужая запись", item_type="task", user_id=4))
        await self.db.commit()
        data = await self.read()
        self.assertEqual(data["cohort"], {"size": 2, "first": 2, "second": 1, "led": 0})
        self.assertEqual(data["goals"][-1]["value"], 50)
        self.assertEqual(data["goals"][-2]["value"], 80)
        self.assertEqual(len(data["tasks"]["completed"]), 2)
        self.assertEqual(len(data["tasks"]["week"]), 1)
        self.assertEqual(len(data["tasks"]["late"]), 1)
        self.assertEqual(data["portfolio"], [])

    async def test_export_goes_only_to_own_private_chat_with_own_tasks(self):
        self.db.add_all([
            Task(creator_id=1, title="Моя задача", description="x", assignee_id=3, status="completed",
                 deadline=datetime(2027, 6, 1, 12, tzinfo=timezone.utc)),
            Task(creator_id=1, title="Незавершённая", description="x", assignee_id=3, status="in_progress",
                 deadline=datetime(2027, 6, 2, 12, tzinfo=timezone.utc)),
            Task(creator_id=1, title="Чужая", description="x", assignee_id=4, status="completed",
                 deadline=datetime(2027, 6, 1, 12, tzinfo=timezone.utc)),
        ])
        await self.db.commit()
        self.bot.send_document = AsyncMock()
        response = await self.api.post("export", json={"start": "2027-05-01", "end": "2027-06-30"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["tasks"], 2)
        chats = {call.args[0] for call in self.bot.send_document.await_args_list}
        self.assertEqual(chats, {703})
        bad = await self.api.post("export", json={"start": "2027-06-30", "end": "2027-01-01"})
        self.assertEqual(bad.status_code, 422)


class LeaderWorkspaceTests(unittest.IsolatedAsyncioTestCase):
    """Measured assessment hints, chair summary and the head–deputy link (reuses the GoalsTests fixture)."""
    read = GoalsTests.read
    asyncTearDown = GoalsTests.asyncTearDown

    async def asyncSetUp(self):
        await GoalsTests.asyncSetUp(self)
        for i, key in ((5, "external"), (6, "external_dep")):
            self.db.add(Office(id=i, title=POSITIONS[key][0]))
            self.db.add(UserOffice(id=i*10+1, office_id=i, user_id=i, starts_at=START, appointed_by=1))
            self.cfg.goals_2027_appointments[key] = i*10+1
        due = datetime(2027, 3, 1, 12, tzinfo=YEREVAN)
        self.db.add_all([
            Task(id=901, title="В срок", description="", creator_id=1, assignee_id=3, deadline=due,
                 status="completed", updated_at=due - timedelta(days=1), points=0),
            Task(id=902, title="Просрочена", description="", creator_id=1, assignee_id=3, deadline=due,
                 status="new", points=0),
            Task(id=903, title="Минимум", description="", creator_id=1, assignee_id=3, deadline=None,
                 status="completed", points=0, audience_filter_json={"position": "press", "goal": 0}),
            Task(id=904, title="Будущая", description="", creator_id=1, assignee_id=3,
                 deadline=self.now + timedelta(days=3), status="new", points=0),
            # Accepted before the deadline, task record edited later: still on time.
            Task(id=905, title="Принята, потом правка", description="", creator_id=1, assignee_id=3, deadline=due,
                 status="completed", updated_at=due + timedelta(days=5), points=0),
            TaskSubmission(task_id=905, user_id=3, status="approved", reviewed_by=1, updated_at=due - timedelta(hours=2)),
            # Second half of the year never counts for the H1 figures.
            Task(id=906, title="Июль", description="", creator_id=1, assignee_id=3,
                 deadline=datetime(2027, 7, 5, 12, tzinfo=YEREVAN), status="new", points=0),
        ])
        await self.db.commit()

    async def test_chair_summary_and_measured_hints(self):
        self.actor = self.users[1]
        rows = {r["id"]: r for r in (await self.read())["leaders"]}
        press = rows[3]
        self.assertEqual((press["due"], press["on_time"], press["overdue"]), (3, 2, 1))
        self.assertEqual(press["hints"], {"timing": 67, "reports": 0, "goals": 100})
        self.assertGreater(press["weeks"], 20)
        self.assertEqual(rows[6]["hints"], {"timing": None, "reports": 0, "goals": None})
        self.assertEqual(next(iter(rows)), 3)  # the one with overdue work comes first
        self.assertEqual((await self.read("assessment/3"))["hints"]["timing"], 67)
        self.now = datetime(2027, 7, 20, 12, tzinfo=YEREVAN)
        later = {r["id"]: r for r in (await self.read())["leaders"]}[3]
        self.assertEqual((later["due"], later["overdue"]), (4, 2))  # June task now due, July one excluded
        self.now = datetime(2027, 6, 15, 12, tzinfo=YEREVAN)
        self.actor = self.users[3]
        self.assertNotIn("hints", await self.read("assessment/3"))
        self.assertNotIn("leaders", await self.read())

    async def test_head_sees_and_tasks_only_own_deputy(self):
        self.actor = self.users[5]
        team = (await self.read())["team"]
        self.assertEqual([(t["id"], t["position"]) for t in team], [(6, "external_dep")])
        body = {"title": "Подготовить встречу с вузом", "deadline": (self.now + timedelta(days=2)).isoformat()}
        created = await self.api.post("team/6/task", json=body)
        self.assertEqual(created.status_code, 200, created.text)
        task = await self.db.get(Task, created.json()["id"])
        self.assertEqual((task.assignee_id, task.creator_id, task.audience_filter_json), (6, 5, {"from_head": "external"}))
        from app.database.recruitment_2027 import RecruitmentDelivery
        notice = await self.db.scalar(select(RecruitmentDelivery).where(
            RecruitmentDelivery.delivery_key == f"r27:headtask:{task.id}"))
        self.assertEqual((notice.chat_id, notice.kind), (706, "council_task"))
        self.assertEqual((await self.read())["team"][0]["tasks"]["week"][0]["title"], "Подготовить встречу с вузом")
        past = dict(body, deadline=(self.now - timedelta(hours=1)).isoformat())
        self.assertEqual((await self.api.post("team/6/task", json=past)).status_code, 422)
        self.assertEqual((await self.api.post("team/3/task", json=body)).status_code, 403)
        self.actor = self.users[3]
        self.assertEqual((await self.api.post("team/6/task", json=body)).status_code, 403)
        self.assertNotIn("team", await self.read())
