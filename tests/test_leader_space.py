"""Leadership space over isolated ASGI + SQLite: feed, requests, dates, projects and direction leads."""
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiogram.dispatcher.event.bases import UNHANDLED, SkipHandler
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.deps import get_bot, get_current_user, get_session, get_settings
from app.api.v1.goals_2027 import clock
from app.api.v1.leader_space import router
from app.api.v1.tasks import read_task
from app.config import Settings
from app.database import Base
from app.database.goals_2027_models import LeadershipSeat
from app.database.models import (
    AuditLog, Department, Direction, Event, Office, PointTransaction, Project, Task, TaskSubmission, User, UserOffice,
)
from app.database.recruitment_2027 import RecruitmentDelivery
from app.handlers.leader.space_buttons import quick_yes, send_reply, start_reply
from app.handlers.leader.space_buttons import router as reply_router
from app.handlers.leaders_native import leader_window
from app.services.leader_space import not_delivered
from app.services import leader_access_2027 as access
from app.services import leader_space as space
from app.services import space_reminders
from app.services.goals_2027 import roster
from app.services.recruitment_2027 import markup
from app.services.task_review_service import decide_submission
from app.services.goals_2027_plan import POSITIONS, YEREVAN
from app.states.task import SpaceReplyStates

CHAIR, DEPUTY, PROJECTS, PRESS, MEMBER, OTHER = 1, 2, 3, 4, 5, 6


def letter(**parts):
    """A private message with only the parts that Telegram would fill in."""
    return SimpleNamespace(**{"text": None, "caption": None, "photo": None, "document": None, "animation": None,
                              "media_group_id": None, **parts}, answer=AsyncMock())


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


class SpaceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.db = async_sessionmaker(self.engine, expire_on_commit=False)()
        self.now = datetime(2027, 1, 12, 12, tzinfo=YEREVAN)
        self.cfg = Settings(bot_token="0000000000:TEST_ONLY", feature_goals_2027="ALL", era_chair_user_id=CHAIR)
        self.db.add_all([User(id=i, telegram_id=900 + i, first_name=f"Человек {i}", application_status="approved",
                              role="participant") for i in range(1, 8)])
        self.db.add(Department(id=1, name="Внутренние связи"))
        self.db.add(Department(id=2, name="Проектная деятельность"))
        self.db.add_all([Direction(id=1, department_id=1, name="Культура"), Direction(id=2, department_id=1, name="Медиа")])
        for uid, seat in ((DEPUTY, "deputy"), (PROJECTS, "projects"), (PRESS, "press")):
            self.db.add(Office(id=uid, title=POSITIONS[seat][0]))
            self.db.add(UserOffice(id=uid * 10, office_id=uid, user_id=uid, starts_at=self.now.date(), appointed_by=CHAIR))
            self.db.add(LeadershipSeat(position=seat, appointment_id=uid * 10, chair_id=CHAIR))
        await self.db.commit()
        self.uid = CHAIR
        self.app = app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[clock] = lambda: self.now
        app.dependency_overrides[get_settings] = lambda: self.cfg

        async def actor():
            return await self.db.get(User, self.uid)

        async def isolated():
            try:
                yield self.db
                await self.db.commit()
            except Exception:
                await self.db.rollback()
                raise
        app.dependency_overrides[get_current_user] = actor
        app.dependency_overrides[get_session] = isolated
        self.api = AsyncClient(transport=ASGITransport(app=app), base_url="http://test/leader-space")

    async def asyncTearDown(self):
        await self.api.aclose()
        await self.db.close()
        await self.engine.dispose()

    def when(self, days):
        return (self.now + timedelta(days=days)).isoformat()

    async def post(self, uid, path, body=None, code=200):
        self.uid = uid
        response = await self.api.post(path, json=body or {})
        self.assertEqual(response.status_code, code, response.text)
        return response.json()

    async def feed(self, uid):
        self.uid = uid
        response = await self.api.get("http://test/leader-space")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def task(self, uid, unit, code=200, **extra):
        body = {"unit": unit, "title": "Афиша вечера", "deadline": self.when(5), **extra}
        return (await self.post(uid, "/tasks", body, code)).get("id")

    async def appoint(self, seat, uid):
        await access.appoint_person(self.db, self.cfg, seat, uid, await self.db.get(User, CHAIR), self.now.date())
        await self.db.commit()

    async def notes(self, uid):
        return [m.text for m in await self.db.scalars(select(RecruitmentDelivery).where(
            RecruitmentDelivery.kind == "space", RecruitmentDelivery.user_id == uid).order_by(RecruitmentDelivery.id))]

    async def row(self, uid, tid):
        return next((t for t in (await self.feed(uid))["tasks"] if t["id"] == tid), None)

    async def test_members_have_no_access_and_every_leader_sees_own_area(self):
        self.uid = MEMBER
        self.assertEqual((await self.api.get("http://test/leader-space")).status_code, 403)
        units = {u["key"]: u for u in (await self.feed(PRESS))["units"]}
        self.assertTrue(units["press"]["mine"])
        self.assertEqual((units["projects"]["mine"], units["projects"]["lead"]), (False, "Человек 3"))
        self.assertEqual(list(units), ["projects", "external", "community", "press", "people", "secretary", "legal",
                                       "deputy", "chair"])
        self.assertIsNone(units["external"]["lead"])

    async def test_leader_gives_a_task_to_another_area_and_author_accepts_the_result(self):
        tid = await self.task(PRESS, "projects")
        self.assertIn("Новая задача", (await self.notes(PROJECTS))[0])
        self.assertIsNotNone(await self.row(DEPUTY, tid))  # shared feed
        await self.post(PROJECTS, f"/tasks/{tid}", {"action": "approve"}, 403)
        await self.post(PROJECTS, f"/tasks/{tid}", {"action": "done"}, 409)  # a result is required
        await self.post(PROJECTS, f"/tasks/{tid}", {"action": "done", "text": "Готово, ссылка в чате"})
        self.assertIn("Проверьте результат", (await self.notes(PRESS))[-1])
        for _ in range(2):  # a second return is announced again
            await self.post(PRESS, f"/tasks/{tid}", {"action": "return", "text": "Нужен другой размер"})
            await self.post(PROJECTS, f"/tasks/{tid}", {"action": "done", "text": "Исправлено"})
        self.assertEqual(sum("доработать" in n for n in await self.notes(PROJECTS)), 2)
        await self.post(PRESS, f"/tasks/{tid}", {"action": "approve"})
        (await self.db.get(Task, tid)).updated_at = self.now  # the feed keeps finished work for two weeks
        await self.db.commit()
        self.assertEqual((await self.row(DEPUTY, tid))["status"], "Готово")

    async def test_request_can_be_declined_with_a_reason(self):
        tid = await self.task(PROJECTS, "press", kind="request", deadline=None)
        self.assertEqual((await self.row(PRESS, tid))["actions"][:2], ["accept", "decline"])
        await self.post(PRESS, f"/tasks/{tid}", {"action": "decline"}, 409)
        await self.post(PRESS, f"/tasks/{tid}", {"action": "decline", "text": "Заняты до марта"})
        self.assertIn("Заняты до марта", (await self.notes(PROJECTS))[-1])
        await self.task(PROJECTS, "press", code=409, deadline=None)  # a task always has a date

    async def test_date_change_is_asked_and_decided_by_the_author(self):
        tid = await self.task(DEPUTY, "press")
        await self.post(PRESS, f"/tasks/{tid}", {"action": "move", "deadline": self.when(9)}, 403)
        await self.post(PRESS, f"/tasks/{tid}", {"action": "ask_move", "deadline": self.when(9), "text": "Ждём фото"})
        await self.post(PRESS, f"/tasks/{tid}", {"action": "move_yes"}, 403)
        await self.post(PROJECTS, f"/tasks/{tid}", {"action": "move_yes"}, 403)
        self.assertIn("Ждём фото", (await self.notes(DEPUTY))[-1])
        await self.post(DEPUTY, f"/tasks/{tid}", {"action": "move_yes"})
        self.assertTrue((await self.row(PRESS, tid))["due"].startswith("2027-01-21"))
        self.assertIn("Новый срок", (await self.notes(PRESS))[-1])

    async def test_people_are_assigned_only_inside_own_area(self):
        await self.task(PROJECTS, "press", code=403, person_id=MEMBER)
        tid = await self.task(PRESS, "press", person_id=MEMBER)
        task = await self.db.get(Task, tid)
        self.assertEqual((task.assignee_id, task.task_type), (MEMBER, "private"))
        self.assertIsNotNone(task.remind_at)  # not in the leadership digest
        self.db.add(TaskSubmission(id=1, task_id=tid, user_id=MEMBER, text="Фото", status="pending"))
        task.status = "review"
        await self.db.commit()
        await self.post(PRESS, f"/tasks/{tid}", {"action": "approve"})
        self.assertEqual((await self.db.get(TaskSubmission, 1)).status, "approved")

    async def test_personal_task_waits_for_the_seat_and_stays_personal(self):
        await self.task(PROJECTS, "external", code=403, seat="external")
        tid = await self.task(CHAIR, "external", seat="external")
        self.assertIsNone((await self.db.get(Task, tid)).assignee_id)
        await self.appoint("external", MEMBER)
        self.assertTrue((await self.row(MEMBER, tid))["for_me"])
        self.assertIsNone(await self.row(PROJECTS, tid))
        self.assertIsNone(await self.row(DEPUTY, tid))
        await self.post(MEMBER, f"/tasks/{tid}", {"action": "done", "text": "Готово"})
        self.assertIn("approve", (await self.row(DEPUTY, tid))["actions"])

    async def give(self, uid, code=200, **extra):
        body = {"title": "Подготовить афишу", "deadline": self.when(5), **extra}
        return (await self.post(uid, "/give", body, code)).get("ids")

    async def test_one_form_gives_a_task_to_several_leaders_at_once(self):
        ids = await self.give(CHAIR, people=[PROJECTS, PRESS, DEPUTY], units=["external"])
        tasks = [await self.db.get(Task, tid) for tid in ids]
        self.assertEqual([(t.audience_filter_json["unit"], t.assignee_id) for t in tasks],
                         [("external", None), ("projects", PROJECTS), ("press", PRESS), ("deputy", DEPUTY)])
        asked = (await self.give(PRESS, people=[CHAIR], kind="request"))[0]
        self.assertEqual((await self.row(CHAIR, asked))["actions"][:2], ["accept", "decline"])
        # One wrong name cancels everything: nobody gets half of an order.
        before = len(list(await self.db.scalars(select(Task.id))))
        await self.give(CHAIR, 409, people=[PRESS, 999], unit="press")
        self.assertEqual(len(list(await self.db.scalars(select(Task.id)))), before)
        await self.give(CHAIR, 409)

    async def test_rights_decide_who_can_be_given_what(self):
        await self.appoint("projects_dep", OTHER)
        self.assertEqual(len(await self.give(PROJECTS, people=[OTHER])), 1)
        await self.give(PRESS, 403, people=[OTHER])  # through the head of that department
        await self.give(PRESS, 403, people=[PROJECTS], personal=True)
        private = (await self.give(CHAIR, people=[PROJECTS], personal=True))[0]
        self.assertIsNone(await self.row(PRESS, private))
        self.assertEqual((await self.db.get(Task, (await self.give(PRESS, people=[MEMBER]))[0])).assignee_id, MEMBER)
        await self.give(PRESS, 403, people=[MEMBER], unit="projects")
        seen = {row["id"]: row for row in (await self.feed(PRESS))["leaders"]}
        self.assertEqual([seen[OTHER]["can_give"], seen[PROJECTS]["can_give"], seen[PRESS]["me"]], [False, True, True])
        self.assertEqual(seen[PROJECTS]["open"], 0)  # the personal task is not even counted for others
        self.assertIn("Запускает проекты", seen[CHAIR]["rights"])
        self.assertIn("Предлагает проекты", seen[PROJECTS]["rights"])
        self.assertNotIn("Предлагает проекты", seen[PRESS]["rights"])
        self.assertIn("external", [v["unit"] for v in (await self.feed(PRESS))["vacant"]])

    async def last_button(self, uid):
        row = (await self.db.scalars(select(RecruitmentDelivery).where(RecruitmentDelivery.user_id == uid)
                                     .order_by(RecruitmentDelivery.id.desc()).limit(1))).one()
        return row.payload["buttons"][0][0]

    async def tap(self, uid, data):
        """A tap under the bot message, as the dispatcher would pass it."""
        call = SimpleNamespace(data=data, answer=AsyncMock(), message=None)
        await quick_yes(call, await self.db.get(User, uid), self.db, self.cfg)
        return call.answer.await_args.kwargs.get("show_alert", False)

    async def test_result_is_accepted_right_in_the_chat_and_an_old_button_is_refused(self):
        tid = (await self.give(CHAIR, people=[PRESS]))[0]
        for uid in (CHAIR, DEPUTY, PROJECTS, PRESS):
            (await self.db.get(User, uid)).role = "leader"
        await self.db.commit()
        await self.post(PRESS, f"/tasks/{tid}", {"action": "done", "text": "Первая версия"})
        old = (await self.last_button(CHAIR))["callback_data"]
        await self.post(CHAIR, f"/tasks/{tid}", {"action": "return", "text": "Крупнее"})
        await self.post(PRESS, f"/tasks/{tid}", {"action": "done", "text": "Вторая версия"})
        new = (await self.last_button(CHAIR))["callback_data"]
        self.assertTrue(await self.tap(CHAIR, old))
        self.assertTrue(await self.tap(PROJECTS, new))  # not their decision
        self.assertTrue(await self.tap(MEMBER, new))
        self.assertEqual((await self.db.get(Task, tid)).status, "review")
        self.assertFalse(await self.tap(CHAIR, new))
        self.assertEqual((await self.db.get(Task, tid)).status, "completed")
        self.assertTrue(await self.tap(CHAIR, new))

    async def test_result_sent_later_through_tasks_is_not_accepted_unseen(self):
        tid = (await self.give(CHAIR, people=[PRESS]))[0]
        (await self.db.get(User, CHAIR)).role = "admin"
        await self.post(PRESS, f"/tasks/{tid}", {"action": "done", "text": "Первая версия"})
        self.db.add(TaskSubmission(id=1, task_id=tid, user_id=PRESS, text="Другой файл", status="pending"))
        await self.db.commit()
        self.assertTrue(await self.tap(CHAIR, (await self.last_button(CHAIR))["callback_data"]))
        self.assertEqual((await self.db.get(Task, tid)).status, "review")

    async def test_work_stays_with_the_right_position_of_one_person(self):
        await self.appoint("people", PRESS)
        tid = (await self.give(CHAIR, people=[PRESS], unit="people"))[0]
        self.assertEqual((await self.db.get(Task, tid)).audience_filter_json["unit"], "people")
        mine = (await self.give(PRESS, people=[PRESS]))[0]
        self.assertTrue((await self.row(PRESS, mine))["for_me"])

    async def test_half_year_tasks_of_a_position_are_seen_by_the_holder_and_heads_only(self):
        await self.appoint("external", MEMBER)
        tid = await self.db.scalar(select(Task.id).where(space.POSITION == "external").limit(1))
        self.assertIsNotNone(tid)
        self.assertEqual([bool(await self.row(uid, tid)) for uid in (MEMBER, CHAIR, DEPUTY, PRESS)],
                         [True, True, True, False])
        mine = next(r for r in (await self.feed(MEMBER))["leaders"] if r["me"])
        self.assertGreater(mine["open"], 0)
        seen = next(r for r in (await self.feed(PRESS))["leaders"] if r["id"] == MEMBER)
        self.assertEqual(seen["open"], 0)

    async def test_bot_window_shows_rights_and_what_waits(self):
        tid = (await self.give(CHAIR, people=[PRESS]))[0]
        await self.post(PRESS, f"/tasks/{tid}", {"action": "done", "text": "Готово"})
        cfg = SimpleNamespace(**self.cfg.model_dump(), effective_miniapp_url="https://era.test/app/")
        with patch("app.handlers.leaders_native.datetime") as clock_mock:
            clock_mock.now.return_value = self.now
            text, keys = await leader_window(self.db, cfg, await self.db.get(User, CHAIR))
            self.assertIsNone(await leader_window(self.db, cfg, await self.db.get(User, MEMBER)))
        self.assertIn("Ждут вашего решения: 1", text)
        self.assertIn("• Запускает проекты", text)
        # What waits for a decision opens the task itself, then the usual buttons.
        self.assertIn(f"space%2F{tid}", keys.inline_keyboard[0][0].web_app.url)
        self.assertIn("space%2Fnew", keys.inline_keyboard[1][0].web_app.url)

    async def test_notice_opens_the_exact_task(self):
        tid = (await self.give(CHAIR, people=[PRESS]))[0]
        payload = (await self.db.scalars(select(RecruitmentDelivery).where(
            RecruitmentDelivery.user_id == PRESS))).one().payload
        self.assertIn(f"eraPath=tasks%2F{tid}", markup(payload, "", "https://era.test/app/").inline_keyboard[-1][0].web_app.url)
        # No address: only the buttons that work in the chat, not a failed message.
        self.assertEqual(len(markup(payload, "", "").inline_keyboard), 1)
        self.assertIsNone(markup({"buttons": payload["buttons"][-1:]}, "", ""))

    async def test_work_of_abolished_directions_goes_to_the_departments(self):
        for unit in ("culture", "media", "social"):
            self.db.add(Task(creator_id=CHAIR, title=unit, description="х", status="new", direction_id=1,
                             audience_filter_json={"unit": unit, "kind": "task", "via": "lead"}))
        self.db.add(Project(id=9, author_id=PROJECTS, title="Черновик", short_description="х", status="draft",
                            form_data={"space": {"rev": 1, "parts": [
            {"unit": "culture", "what": "Программа", "deadline": "2027-02-02T00:00:00+00:00"},
            {"unit": "projects", "what": "Смета", "deadline": "2027-02-01T00:00:00+00:00"}]}}))
        await self.db.commit()
        for _ in range(2):
            await access.reconcile(self.db, self.cfg, self.now.date())
        await self.db.commit()
        rows = {t.title: (t.audience_filter_json["unit"], t.assignee_id, t.direction_id)
                for t in await self.db.scalars(select(Task))}
        self.assertEqual(rows, {"culture": ("projects", PROJECTS, None), "media": ("press", PRESS, None),
                                "social": ("community", None, None)})
        self.assertEqual((await self.db.get(Project, 9)).form_data["space"]["parts"], [
            {"unit": "projects", "what": "Программа\nСмета", "deadline": "2027-02-01T00:00:00+00:00"}])

    async def test_many_waiting_tasks_come_in_one_message(self):
        for _ in range(3):
            await self.task(CHAIR, "external")
        await self.appoint("external", MEMBER)
        self.assertEqual(len(await self.notes(MEMBER)), 1)
        self.assertIn("Вам переданы задачи: 3", (await self.notes(MEMBER))[0])
        people = await roster(self.db, self.cfg, self.now.date())
        self.assertEqual(await space.route(self.db, people, CHAIR), 0)

    async def paid(self):
        return sorted([(p.user_id, p.points) for p in await self.db.scalars(select(PointTransaction))])

    async def test_team_is_limited_and_every_member_is_paid_once_after_approval(self):
        await self.task(PROJECTS, "press", code=409, points=150)  # only the chair and deputy set points
        await self.task(CHAIR, "press", code=409, points=150, seat="press")
        tid = await self.task(DEPUTY, "press", points=150, places=2)
        await self.post(PROJECTS, f"/tasks/{tid}", {"action": "team_add", "person_id": MEMBER}, 403)
        for uid in (MEMBER, OTHER):
            await self.post(PRESS, f"/tasks/{tid}", {"action": "team_add", "person_id": uid})
        await self.post(PRESS, f"/tasks/{tid}", {"action": "team_add", "person_id": 7}, 403)  # no place left
        await self.post(PRESS, f"/tasks/{tid}", {"action": "team_remove", "person_id": OTHER})
        await self.post(PRESS, f"/tasks/{tid}", {"action": "team_add", "person_id": MEMBER}, 409)
        await self.post(PRESS, f"/tasks/{tid}", {"action": "team_add", "person_id": 7})
        self.assertEqual([p["id"] for p in (await self.row(DEPUTY, tid))["team"]], [MEMBER, 7])
        self.assertIn("Баллы после проверки: 150", (await self.notes(MEMBER))[-1])
        await self.post(PRESS, f"/tasks/{tid}", {"action": "done", "text": "Готово"})
        self.assertEqual(await self.paid(), [])
        await self.post(DEPUTY, f"/tasks/{tid}", {"action": "approve"})
        await self.post(DEPUTY, f"/tasks/{tid}", {"action": "approve"}, 403)
        self.assertEqual(await self.paid(), [(MEMBER, 150), (7, 150)])

    async def test_result_accepted_in_the_bot_pays_the_team_too(self):
        tid = await self.task(DEPUTY, "press", points=80, places=2)
        for uid in (MEMBER, OTHER):
            await self.post(PRESS, f"/tasks/{tid}", {"action": "team_add", "person_id": uid})
        sent = TaskSubmission(id=1, task_id=tid, user_id=MEMBER, text="Фото", status="pending")
        self.db.add(sent)
        chair = await self.db.get(User, CHAIR)
        chair.role = "admin"
        await self.db.commit()
        await decide_submission(self.db, sent, await self.db.get(Task, tid), await self.db.get(User, MEMBER),
                                action="approve", comment="", actor=chair, settings=self.cfg)
        self.assertEqual(await self.paid(), [(MEMBER, 80), (OTHER, 80)])

    def project(self, **extra):
        return {"title": "Масленица", "description": "Праздник для 50 человек", "day": "2027-03-14", "at": "15:00",
                "place": "Дом Москвы", "parts": [{"unit": "press", "what": "Съёмка", "deadline": self.when(20)},
                                                 {"unit": "external", "what": "Партнёры", "deadline": self.when(9)}], **extra}

    async def test_project_sends_parts_only_after_launch_and_creates_an_event_draft(self):
        await self.post(PRESS, "/projects", self.project(), 403)
        pid = (await self.post(PROJECTS, "/projects", self.project()))["id"]
        self.assertFalse(list(await self.db.scalars(select(Task.id))))
        self.assertEqual(await self.notes(PRESS), [])
        await self.post(PROJECTS, f"/projects/{pid}/launch", code=403)
        await self.post(DEPUTY, f"/projects/{pid}/launch")
        tasks = {t.audience_filter_json["unit"]: t for t in await self.db.scalars(select(Task))}
        self.assertEqual((tasks["press"].assignee_id, tasks["external"].assignee_id), (PRESS, None))
        self.assertEqual({t.project_id for t in tasks.values()}, {pid})
        event = await self.db.scalar(select(Event))
        self.assertEqual((event.status, event.project_id, event.location), ("draft", pid, "Дом Москвы"))
        await self.post(DEPUTY, f"/projects/{pid}/launch", code=409)
        self.assertEqual((await self.db.get(Project, pid)).status, "in_progress")

    async def test_only_the_chair_launches_a_project_with_costs(self):
        pid = (await self.post(PROJECTS, "/projects", self.project(costs="50 000 драм")))["id"]
        self.assertEqual(await self.notes(DEPUTY), [])
        self.assertIn("50 000 драм", (await self.notes(CHAIR))[0])
        await self.post(DEPUTY, f"/projects/{pid}/launch", code=403)
        await self.post(CHAIR, f"/projects/{pid}/launch")

    async def test_area_tasks_are_shared_and_unmarked_personal_tasks_are_not(self):
        for title, area, status in (("Старая задача", 2, "in_progress"), ("Личная", None, "new")):
            self.db.add(Task(creator_id=CHAIR, assignee_id=DEPUTY, title=title, description="х", department_id=area,
                             status=status))
        await self.db.commit()
        rows = (await self.feed(PRESS))["tasks"]
        self.assertEqual([(t["title"], t["unit"], t["actions"]) for t in rows], [("Старая задача", "projects", [])])
        self.assertFalse(list(await self.db.scalars(select(AuditLog.id))))

    async def morning(self, now):
        people = await roster(self.db, self.cfg, now.date())
        await space_reminders.queue(self.db, self.cfg, now)
        await self.db.commit()
        rows = await self.db.scalars(select(RecruitmentDelivery).where(
            RecruitmentDelivery.delivery_key.like(f"space:daily:{now:%Y-%m-%d}:%")))
        self.assertTrue(people)
        return {row.user_id: row for row in rows}

    async def old(self, tid):
        """Tasks created by the test server get the real clock; the scenario lives in January."""
        (await self.db.get(Task, tid)).created_at = self.now
        await self.db.commit()

    async def test_reminders_repeat_every_day_until_the_result_is_sent(self):
        tid = (await self.give(CHAIR, people=[PRESS], deadline="2027-01-15T20:00"))[0]
        await self.old(tid)
        day = self.now.replace(hour=10)
        self.assertEqual(await self.morning(day), {})  # given today: no second message
        self.assertEqual(await self.morning(day + timedelta(days=1)), {})
        for shift, title in ((2, "Завтра"), (3, "Сегодня"), (4, "Просрочено"), (5, "Просрочено")):
            row = (await self.morning(day + timedelta(days=shift)))[PRESS]
            self.assertIn(title, row.text)
        # 16.01: the author learns once, 17.01 (Sunday) is quiet, Monday repeats it.
        self.assertIn("Просрочено у других", (await self.morning(day + timedelta(days=4)))[CHAIR].text)
        self.assertNotIn(CHAIR, await self.morning(day + timedelta(days=5)))
        self.assertIn(CHAIR, await self.morning(day + timedelta(days=6)))
        again = await self.morning(day + timedelta(days=6))
        self.assertEqual(len(again), 2)  # a second run adds nothing
        self.now = self.now + timedelta(days=6)
        await self.post(PRESS, f"/tasks/{tid}", {"action": "done", "text": "Сделано"})
        last = await self.morning(day + timedelta(days=7))
        self.assertEqual(set(last), {CHAIR})
        self.assertIn("Ждут вашего ответа", last[CHAIR].text)

    async def test_long_tasks_are_mentioned_long_before_the_deadline(self):
        near = (await self.give(CHAIR, people=[PRESS], title="Через две недели", deadline="2027-01-30T20:00"))[0]
        far = (await self.give(CHAIR, people=[PROJECTS], title="Далёкая", deadline="2027-06-20T20:00"))[0]
        await self.old(near)
        await self.old(far)
        monday = datetime(2027, 1, 18, 10, tzinfo=YEREVAN)
        sent = await self.morning(monday)
        self.assertIn("Впереди\n• Через две недели, до 30.01", sent[PRESS].text)
        self.assertIn("• Далёкая, до 20.06", sent[PROJECTS].text)  # the nearest one is named even if it is far
        self.assertEqual(await self.morning(monday + timedelta(days=1)), {})
        self.assertEqual(set(await self.morning(monday + timedelta(days=5))), {PRESS})  # a week before

    async def test_author_learns_that_a_message_was_refused(self):
        tid = (await self.give(CHAIR, people=[PRESS]))[0]
        row = (await self.db.scalars(select(RecruitmentDelivery).where(RecruitmentDelivery.user_id == PRESS))).one()
        row.status = "failed"
        await not_delivered(self.db, row)
        await not_delivered(self.db, row)
        await self.db.commit()
        told = (await self.db.scalars(select(RecruitmentDelivery).where(RecruitmentDelivery.user_id == CHAIR))).one()
        self.assertIn("Сообщение не дошло: Человек", told.text)
        self.assertNotIn("from", told.payload)  # a refused notice about a refusal starts nothing new
        self.assertTrue((await self.row(CHAIR, tid))["unreached"])
        feed = await self.feed(CHAIR)
        self.assertEqual([p["id"] for p in feed["leaders"] if p["unreached"]], [PRESS])
        row.status = "sent"
        await self.db.commit()
        self.assertFalse((await self.row(CHAIR, tid))["unreached"])

    async def test_unanswered_request_reaches_its_author_and_personal_work_stays_personal(self):
        asked = (await self.give(PROJECTS, units=["external"], kind="request", deadline="2027-01-13T11:00"))[0]
        secret = (await self.give(DEPUTY, people=[PRESS], personal=True, deadline="2027-01-13T11:00"))[0]
        await self.old(asked)
        await self.old(secret)
        # The author of the personal task leaves office: nobody else learns about it from a reminder.
        (await self.db.get(UserOffice, DEPUTY * 10)).ends_at = self.now.date()
        await self.db.delete(await self.db.scalar(select(LeadershipSeat).where(LeadershipSeat.position == "deputy")))
        await self.db.commit()
        sent = await self.morning(self.now.replace(hour=10) + timedelta(days=2))
        self.assertEqual(set(sent), {PROJECTS, PRESS})
        self.assertIn("никто не назначен", sent[PROJECTS].text)

    async def test_daily_reminder_and_remind_now(self):
        tid = (await self.give(CHAIR, people=[PRESS], deadline="2027-02-20T20:00", daily=True))[0]
        await self.old(tid)
        self.assertIn("В работе", (await self.morning(self.now.replace(hour=10) + timedelta(days=1)))[PRESS].text)
        await self.post(CHAIR, f"/tasks/{tid}", {"action": "daily"})
        self.assertEqual(await self.morning(self.now.replace(hour=10) + timedelta(days=2)), {})
        await self.post(CHAIR, f"/tasks/{tid}", {"action": "remind"})
        self.uid = CHAIR
        self.assertEqual((await self.api.post(f"/tasks/{tid}", json={"action": "remind"})).status_code, 409)
        self.uid = PROJECTS
        self.assertEqual((await self.api.post(f"/tasks/{tid}", json={"action": "remind"})).status_code, 403)
        self.now += timedelta(hours=4)
        await self.post(CHAIR, f"/tasks/{tid}", {"action": "remind"})
        sent = await self.db.scalars(select(RecruitmentDelivery).where(RecruitmentDelivery.delivery_key.like("space:remind:%")))
        self.assertEqual([r.user_id for r in sent], [PRESS, PRESS])

    async def test_conversation_keeps_everything_and_hides_personal_work(self):
        tid = (await self.give(CHAIR, people=[PRESS]))[0]
        await self.post(PRESS, f"/tasks/{tid}", {"action": "comment", "text": "Какой формат?"})
        await self.post(CHAIR, f"/tasks/{tid}", {"action": "comment", "text": "Вертикальный"})
        await self.post(PRESS, f"/tasks/{tid}", {"action": "done", "text": "Ссылка"})
        await self.post(CHAIR, f"/tasks/{tid}", {"action": "return", "text": "Крупнее"})
        self.uid = PRESS
        items = (await self.api.get(f"/tasks/{tid}")).json()["items"]
        self.assertEqual([i["kind"] for i in items], ["comment", "comment", "done", "return"])
        self.assertEqual([i["me"] for i in items], [True, False, True, False])
        secret = (await self.give(CHAIR, people=[PRESS], personal=True))[0]
        self.uid = PROJECTS
        self.assertEqual((await self.api.get(f"/tasks/{secret}")).status_code, 409)
        self.assertEqual((await self.api.post(f"/tasks/{secret}", json={"action": "comment", "text": "?"})).status_code, 409)

    async def answer(self, uid, data, text):
        """Button, then one message, as the dispatcher would pass them."""
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=uid, user_id=uid))
        user = await self.db.get(User, uid)
        call = SimpleNamespace(data=data, answer=AsyncMock(), message=SimpleNamespace(answer=AsyncMock()))
        await start_reply(call, user, self.db, self.cfg, state)
        if call.answer.await_args.kwargs.get("show_alert"):
            return None
        message = letter(text=text)
        await send_reply(message, user, self.db, self.cfg, state)
        return message.answer.await_args.args[0]

    async def test_answer_is_sent_from_the_chat(self):
        # The handler uses the real clock for the roster.
        for row in await self.db.scalars(select(UserOffice)):
            row.starts_at = datetime.now(YEREVAN).date()
        await self.db.commit()
        tid = (await self.give(CHAIR, people=[PRESS]))[0]
        # A command is not a result: the router lets it through to its own handler.
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=PRESS, user_id=PRESS))
        await state.set_state(SpaceReplyStates.text)
        command = SimpleNamespace(text="/tasks", chat=SimpleNamespace(type="private"), answer=AsyncMock())
        self.assertIs(await reply_router.message.trigger(
            command, state=state, raw_state=await state.get_state(), user=None, session=self.db, settings=self.cfg), UNHANDLED)
        self.assertIsNone(await state.get_state())
        self.assertIn("отправлено", await self.answer(PRESS, f"space:say:{tid}", "Вопрос"))
        self.assertIsNone(await self.answer(MEMBER, f"space:say:{tid}", "Чужое"))
        self.assertIn("Могу принять", await self.answer(PRESS, f"space:done:{tid}", None))
        self.assertIn("на проверку", await self.answer(PRESS, f"space:done:{tid}", "Ссылка"))
        self.assertIsNone(await self.answer(PRESS, f"space:done:{tid}", "Ещё раз"))
        self.assertEqual((await self.db.get(Task, tid)).status, "review")
        # A member outside the leadership answers the task that was given to them.
        own = (await self.give(CHAIR, people=[MEMBER], unit="press"))[0]
        self.assertIn("на проверку", await self.answer(MEMBER, f"space:done:{own}", "Готово"))

    async def test_album_from_the_chat_is_one_result(self):
        for row in await self.db.scalars(select(UserOffice)):
            row.starts_at = datetime.now(YEREVAN).date()
        await self.db.commit()
        tid = (await self.give(CHAIR, people=[PRESS]))[0]
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=PRESS, user_id=PRESS))
        user = await self.db.get(User, PRESS)
        await state.set_state(SpaceReplyStates.text)
        await state.set_data({"task_id": tid, "action": "done"})
        shots = [letter(photo=[SimpleNamespace(file_id=f"p{i}")], media_group_id="g", caption="Афиша" if i == 1 else None)
                 for i in (1, 2, 3)]
        await send_reply(shots[0], user, self.db, self.cfg, state)
        await send_reply(shots[1], user, self.db, self.cfg, state)
        # The third one was read before the first was saved, so it still asks to hand in the result.
        await state.set_data({"task_id": tid, "action": "done"})
        await send_reply(shots[2], user, self.db, self.cfg, state)
        self.assertEqual([m.answer.await_count for m in shots], [1, 0, 0])
        task = await self.db.get(Task, tid, populate_existing=True)
        self.assertEqual(task.status, "review")
        self.assertEqual([(e["kind"], e["file"]["id"]) for e in task.audience_filter_json["log"]],
                         [("done", "p1"), ("comment", "p2"), ("comment", "p3")])
        sent = list(await self.db.scalars(select(RecruitmentDelivery).where(RecruitmentDelivery.user_id == CHAIR)
                                          .order_by(RecruitmentDelivery.id)))
        self.assertEqual([r.payload["file"] for r in sent], [{"type": "photo", "id": f"p{i}"} for i in (1, 2, 3)])
        # The next ordinary message is not part of the album.
        with self.assertRaises(SkipHandler):
            await send_reply(letter(text="Другое"), user, self.db, self.cfg, state)
        self.assertIsNone(await state.get_state())

    async def test_album_is_kept_when_the_first_photo_closes_the_task_and_refused_as_a_whole(self):
        for row in await self.db.scalars(select(UserOffice)):
            row.starts_at = datetime.now(YEREVAN).date()
        await self.db.commit()
        tid = (await self.give(PRESS, people=[CHAIR]))[0]
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=CHAIR, user_id=CHAIR))
        user = await self.db.get(User, CHAIR)
        await state.set_state(SpaceReplyStates.text)
        await state.set_data({"task_id": tid, "action": "done"})
        bad = [letter(video=object(), media_group_id="bad", caption="Вот"), letter(photo=[SimpleNamespace(file_id="x")], media_group_id="bad")]
        for item in bad:
            await send_reply(item, user, self.db, self.cfg, state)
        self.assertEqual([m.answer.await_count for m in bad], [1, 0])
        self.assertEqual((await self.db.get(Task, tid, populate_existing=True)).status, "new")
        for i in (1, 2, 3):
            await send_reply(letter(photo=[SimpleNamespace(file_id=f"p{i}")], media_group_id="ok"), user, self.db, self.cfg, state)
        task = await self.db.get(Task, tid, populate_existing=True)
        self.assertEqual(task.status, "completed")
        self.assertEqual([e["file"]["id"] for e in task.audience_filter_json["log"]], ["p1", "p2", "p3"])
        # Nobody can write into the closed task later.
        self.assertEqual(space.actions(task, CHAIR, {CHAIR: ["chair"]}), [])

    async def test_file_from_the_mini_app_stays_inside_the_task(self):
        bot = SimpleNamespace(
            send_photo=AsyncMock(return_value=SimpleNamespace(photo=[SimpleNamespace(file_id="tg-photo")])),
            send_document=AsyncMock(return_value=SimpleNamespace(document=SimpleNamespace(file_id="tg-doc"))))

        async def download(file_id, destination):
            destination.write(PNG)
        bot.download = download
        self.app.dependency_overrides[get_bot] = lambda: bot
        tid = (await self.give(CHAIR, people=[PRESS], personal=True))[0]

        async def upload(uid, action, content, name, text=""):
            self.uid = uid
            return await self.api.post(f"/tasks/{tid}/file", data={"action": action, "text": text},
                                       files={"upload": (name, content, "application/octet-stream")})
        self.assertEqual((await upload(PROJECTS, "comment", PNG, "a.png")).status_code, 409)
        self.assertEqual((await upload(CHAIR, "done", PNG, "a.png")).status_code, 403)
        self.assertEqual((await upload(PRESS, "comment", b"", "a.png")).status_code, 409)
        bot.send_photo.assert_not_awaited()  # nothing is sent before the rights are checked
        self.assertEqual((await upload(PRESS, "comment", PNG, "../макет.png", "Макет")).status_code, 200)
        self.assertEqual((await upload(PRESS, "done", b"%PDF", "отчёт.pdf")).status_code, 200)
        body = await self.api.get(f"/tasks/{tid}")
        self.assertNotIn("tg-", body.text)
        photo, doc = (i["file"] for i in body.json()["items"])
        self.assertEqual((photo["name"], photo["image"], doc["name"], doc["image"]), ("макет.png", True, "отчёт.pdf", False))
        self.assertEqual((await self.api.get(f"/tasks/{tid}/file/{photo['key']}")).headers["content-type"], "image/png")
        self.assertEqual((await self.api.get(f"/tasks/{tid}/file/{doc['key']}")).status_code, 404)
        self.assertEqual((await self.api.post(f"/tasks/{tid}/file/{doc['key']}")).status_code, 200)
        self.assertEqual(bot.send_document.await_args.args, (900 + PRESS, "tg-doc"))
        self.uid = PROJECTS
        self.assertEqual((await self.api.get(f"/tasks/{tid}/file/{photo['key']}")).status_code, 409)
        self.assertEqual((await self.api.post(f"/tasks/{tid}/file/{doc['key']}")).status_code, 409)

    async def test_long_text_with_a_file_fits_the_caption(self):
        tid = (await self.give(CHAIR, people=[PRESS]))[0]
        people = await roster(self.db, self.cfg, self.now.date())
        await space.act(self.db, tid, "done", await self.db.get(User, PRESS), people, self.now, text="я" * 1900,
                        file={"type": "document", "id": "d", "name": "a"})
        full, attached = await self.db.scalars(select(RecruitmentDelivery).where(
            RecruitmentDelivery.user_id == CHAIR).order_by(RecruitmentDelivery.id))
        self.assertIn("я" * 1900, full.text)
        self.assertNotIn("file", full.payload)
        # The file keeps the task and its sender: if Telegram refuses it, the sender is told.
        self.assertEqual(attached.payload, {"file": {"type": "document", "id": "d"}, "task": tid, "from": PRESS})
        self.assertEqual(len((await self.db.get(Task, tid)).audience_filter_json["answer"]), 1900)

    async def test_only_a_leader_is_taken_from_tasks_to_the_space(self):
        for row in await self.db.scalars(select(UserOffice)):
            row.starts_at = datetime.now(YEREVAN).date()
        (await self.db.get(User, PRESS)).role = "leader"
        await self.db.commit()
        for uid, unit, expected in ((PRESS, None, True), (MEMBER, "press", False)):
            tid = (await self.give(CHAIR, people=[uid], unit=unit))[0]
            out = await read_task(tid, await self.db.get(User, uid), self.db, self.cfg)
            self.assertEqual(out.in_space, expected)
            task = await self.db.get(Task, tid)
            task.status, task.updated_at = "completed", datetime.now(YEREVAN) - timedelta(days=20)
            await self.db.flush()
            self.assertFalse((await read_task(tid, await self.db.get(User, uid), self.db, self.cfg)).in_space)
