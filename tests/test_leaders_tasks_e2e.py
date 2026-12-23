"""End-to-end tests for Leaders tasks, reminders, working topics, HQ pin, and daily admin digest."""
from __future__ import annotations

import asyncio
import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import SendMessage
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.deps import get_bot, get_current_user, get_session, get_settings
from app.api.v1.router import api_router
from app.config import Settings
from app.database.base import Base
from app.database.models import AppSetting, LeadershipAttentionItem, Task, User
from app.services import leaders_workspace as work
from app.services.leaders_mobilization_service import (
    bind_existing_working_topic,
    close_task_working_topic,
    open_task_working_topic,
    run_leaders_task_reminders,
    send_daily_admin_action_digest,
    send_leaders_monday_summary,
    sync_leaders_hq_pin,
)
from app.services.leaders_workcenter_service import sync_one_card
from app.utils.constants import ApplicationStatus, Role, TaskStatus


class LeadersTasksEndToEndTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.settings = Settings(
            bot_token="0000000000:CITESTTOKEN",
            admin_ids=[1001],
            leaders_chat_id=-100777,
            general_chat_id=-100888,
            miniapp_auth_secret="test-secret",
            public_base_url="https://era.example",
            feature_leaders_mobilization=True,
            feature_management_reports="ALL",
        )
        async with self.sessions() as session:
            admin = User(id=1, telegram_id=1001, first_name="Админ", last_name="ЭРА", role=Role.ADMIN, application_status=ApplicationStatus.APPROVED)
            leader1 = User(id=2, telegram_id=1002, first_name="Анна", last_name="Лидер", username="anna_l", role=Role.LEADER, application_status=ApplicationStatus.APPROVED)
            leader2 = User(id=3, telegram_id=1003, first_name="Борис", last_name="Лидер", username="boris_l", role=Role.LEADER, application_status=ApplicationStatus.APPROVED)
            session.add_all([
                admin, leader1, leader2,
                AppSetting(key="leaders_forum:-100777:tasks", value=json.dumps({"mode": "forum", "thread_id": 501, "message_id": 55, "message_state": "sent"})),
                AppSetting(key="leaders_forum:-100777:important", value=json.dumps({"mode": "forum", "thread_id": 502, "message_id": 56, "message_state": "sent"})),
            ])
            await session.commit()
            self.admin, self.leader1, self.leader2 = admin, leader1, leader2

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()

    def _client(self, viewer: User, bot=None) -> TestClient:
        app = FastAPI()
        app.include_router(api_router)

        async def _session_override():
            async with self.sessions() as session:
                yield session

        async def _user_override(session=Depends(get_session)):
            return await session.get(User, viewer.id)

        app.dependency_overrides[get_current_user] = _user_override
        app.dependency_overrides[get_session] = _session_override
        app.dependency_overrides[get_bot] = lambda: bot
        app.dependency_overrides[get_settings] = lambda: self.settings
        return TestClient(app)

    async def test_full_leaders_task_lifecycle_concurrent_join_reminders_return_accept_and_topic_close(self) -> None:
        bot = SimpleNamespace(
            send_message=AsyncMock(return_value=SimpleNamespace(message_id=900)),
            edit_message_text=AsyncMock(),
            get_chat=AsyncMock(return_value=SimpleNamespace(is_forum=True)),
            create_forum_topic=AsyncMock(return_value=SimpleNamespace(message_thread_id=777)),
            close_forum_topic=AsyncMock(),
            pin_chat_message=AsyncMock(),
        )
        due = datetime.now(timezone.utc) + timedelta(hours=30)

        # 1. Admin creates an open leaders task via Mini App API.
        with patch("app.services.notification_service._session_factory", return_value=self.sessions):
            admin_client = self._client(self.admin, bot=None)
            res = admin_client.post(
                "/api/v1/workcenter/tasks",
                json={
                    "title": "Подготовить темы спикеров",
                    "description": "Собрать 5 предложений от лидеров",
                    "deadline": due.isoformat(),
                    "priority": "urgent",
                    "points": 20,
                },
            )
            self.assertEqual(res.status_code, 200)
            task_id = res.json()["id"]
            self.assertIsNone(res.json()["assignee_id"])
            self.assertEqual(res.json()["team_count"], 0)

            # Publish initial card to Leaders chat tasks topic.
            async with self.sessions() as session:
                task = await session.get(Task, task_id)
                await sync_one_card(session, bot, self.settings, task)
                await session.commit()

            # 2. Two leaders concurrently press «Беру» — both saved, neither auto-assigned responsible.
            async def _join(uid: int):
                async with self.sessions() as s:
                    t = await s.get(Task, task_id)
                    u = await s.get(User, uid)
                    part, already = await work.join_task_team(s, t, u)
                    await s.commit()
                    return part.user_id, already

            r1, r2 = await asyncio.gather(_join(self.leader1.id), _join(self.leader2.id))
            self.assertEqual({r1[0], r2[0]}, {self.leader1.id, self.leader2.id})
            self.assertFalse(r1[1])
            self.assertFalse(r2[1])

            # Repeat click by leader1 is idempotent and reports already=True.
            _, repeat = await _join(self.leader1.id)
            self.assertTrue(repeat)

            # Admin sees both leaders with joined_at and assignee_id still None.
            listed = admin_client.get("/api/v1/workcenter/tasks").json()
            card = next(t for t in listed if t["id"] == task_id)
            self.assertIsNone(card["assignee_id"])
            self.assertEqual(card["team_count"], 2)
            self.assertTrue(all(m["joined_at"] for m in card["team"]))

            # 3. Admin appoints leader1 as responsible + opens working topic.
            assign_res = admin_client.post(
                f"/api/v1/workcenter/tasks/{task_id}/action",
                json={"action": "assign", "assignee_id": self.leader1.id},
            )
            self.assertEqual(assign_res.status_code, 200)
            self.assertEqual(assign_res.json()["assignee_id"], self.leader1.id)
            self.assertEqual(assign_res.json()["team_count"], 2)

            async with self.sessions() as session:
                task = await session.get(Task, task_id)
                opened = await open_task_working_topic(session, bot, self.settings, task, actor_id=self.admin.id)
                self.assertEqual(opened["thread_id"], 777)

            # 4. Both leaders add materials; leader2 cannot submit final result.
            l2_client = self._client(self.leader2, bot=None)
            mat = l2_client.post(
                f"/api/v1/workcenter/tasks/{task_id}/action",
                json={"action": "add_material", "comment": "Черновик тем", "link": "https://example.org/doc"},
            )
            self.assertEqual(mat.status_code, 200)
            self.assertEqual(len(mat.json()["materials"]), 1)

            bad_submit = l2_client.post(
                f"/api/v1/workcenter/tasks/{task_id}/action",
                json={"action": "submit", "comment": "Сдаю за всех"},
            )
            self.assertEqual(bad_submit.status_code, 422)

            # 5. Reminder at 24h before deadline — DM fails -> falls back to replying to task card once.
            bot.send_message.reset_mock()

            async def _dm_blocked(chat_id, text, **kwargs):
                if chat_id > 0:
                    raise TelegramForbiddenError(method=SendMessage(chat_id=chat_id, text=text), message="blocked")
                return SimpleNamespace(message_id=901)

            bot.send_message.side_effect = _dm_blocked
            remind_moment = due - timedelta(hours=23, minutes=50)
            r_stats = await run_leaders_task_reminders(bot, self.settings, self.sessions, now=remind_moment)
            self.assertEqual(r_stats["deadline"], 1)
            # The task's author (admin) is also told about the deadline (2026-12).
            author_calls = [c for c in bot.send_message.await_args_list if c.args and c.args[0] == self.admin.telegram_id]
            author_calls += [c for c in bot.send_message.await_args_list if c.kwargs.get("chat_id") == self.admin.telegram_id]
            self.assertEqual(len(author_calls), 1)
            # Re-running same slot does not duplicate.
            r_stats2 = await run_leaders_task_reminders(bot, self.settings, self.sessions, now=remind_moment + timedelta(minutes=5))
            self.assertEqual(r_stats2["deadline"], 0)
            author_calls = [c for c in bot.send_message.await_args_list if c.args and c.args[0] == self.admin.telegram_id]
            author_calls += [c for c in bot.send_message.await_args_list if c.kwargs.get("chat_id") == self.admin.telegram_id]
            self.assertEqual(len(author_calls), 1)
            bot.send_message.side_effect = None
            bot.send_message.return_value = SimpleNamespace(message_id=902)

            # 6. Responsible submits result -> admin returns with comment -> responsible re-submits -> admin accepts -> topic closes.
            l1_client = self._client(self.leader1, bot=None)
            sub1 = l1_client.post(
                f"/api/v1/workcenter/tasks/{task_id}/action",
                json={"action": "submit", "comment": "Первая версия списка"},
            )
            self.assertEqual(sub1.status_code, 200)
            self.assertEqual(sub1.json()["status"], TaskStatus.REVIEW)
            self.assertIsNotNone(sub1.json()["submitted_at"])

            # >24h review SLA reminder fires once to author.
            review_stats = await run_leaders_task_reminders(
                bot, self.settings, self.sessions, now=datetime.now(timezone.utc) + timedelta(hours=25)
            )
            self.assertEqual(review_stats["review_sla"], 1)

            ret = admin_client.post(
                f"/api/v1/workcenter/tasks/{task_id}/action",
                json={"action": "return", "comment": "Добавьте тайминг"},
            )
            self.assertEqual(ret.status_code, 200)
            self.assertEqual(ret.json()["status"], TaskStatus.IN_PROGRESS)
            self.assertEqual(len(ret.json()["materials"]), 1)
            self.assertEqual(ret.json()["last_return_comment"], "Добавьте тайминг")

            sub2 = l1_client.post(
                f"/api/v1/workcenter/tasks/{task_id}/action",
                json={"action": "submit", "comment": "Финальная версия с таймингом"},
            )
            self.assertEqual(sub2.status_code, 200)
            self.assertEqual(len(sub2.json()["submissions"]), 2)

            acc = self._client(self.admin, bot=bot).post(
                f"/api/v1/workcenter/tasks/{task_id}/action",
                json={"action": "accept"},
            )
            self.assertEqual(acc.status_code, 200)
            self.assertEqual(acc.json()["status"], TaskStatus.COMPLETED)
            self.assertTrue(acc.json()["working_topic_closed"])
            bot.close_forum_topic.assert_awaited_once_with(chat_id=-100777, message_thread_id=777)

    async def test_exceptions_decline_leave_overdue_ambiguous_topic_hq_pin_and_daily_digest(self) -> None:
        bot = SimpleNamespace(
            send_message=AsyncMock(return_value=SimpleNamespace(message_id=950)),
            edit_message_text=AsyncMock(),
            get_chat=AsyncMock(return_value=SimpleNamespace(is_forum=True)),
            create_forum_topic=AsyncMock(side_effect=RuntimeError("timeout")),
            close_forum_topic=AsyncMock(),
            pin_chat_message=AsyncMock(),
        )
        due = datetime.now(timezone.utc) + timedelta(hours=4)

        with patch("app.services.notification_service._session_factory", return_value=self.sessions):
            # Empty daily digest is skipped.
            self.assertEqual(await send_daily_admin_action_digest(bot, self.settings, self.sessions, force=True), 0)

            # Create task with invited proposed responsible.
            async with self.sessions() as session:
                task = await work.create_task(
                    session,
                    self.settings,
                    self.admin,
                    title="Координировать волонтёров",
                    deadline=due,
                    invitee_ids=[self.leader1.id],
                    proposed_responsible_id=self.leader1.id,
                    source="admin",
                )
                await session.commit()
                task_id = task.id

            # Leader1 declines («Не смогу») -> opens attention item for admin.
            async with self.sessions() as session:
                task = await session.get(Task, task_id)
                l1 = await session.get(User, self.leader1.id)
                res = await work.respond_to_invite(session, self.settings, task, l1, accept=False)
                await session.commit()
                self.assertEqual(res["status"], "declined")
                self.assertTrue(res["need_reassign"])
                item = await session.scalar(
                    select(LeadershipAttentionItem).where(LeadershipAttentionItem.scope_id == task_id)
                )
                self.assertIsNotNone(item)

            # Ambiguous topic create leaves durable claim and blocks duplicate create until manual bind.
            async with self.sessions() as session:
                task = await session.get(Task, task_id)
                with self.assertRaises(ValueError):
                    await open_task_working_topic(session, bot, self.settings, task, actor_id=self.admin.id)
                with self.assertRaises(ValueError):
                    await open_task_working_topic(session, bot, self.settings, task, actor_id=self.admin.id)
                await bind_existing_working_topic(session, self.settings, task, thread_id=888, actor_id=self.admin.id)
                await session.commit()

            # Overdue task marks OVERDUE and keeps working topic OPEN.
            overdue_stats = await run_leaders_task_reminders(
                bot, self.settings, self.sessions, now=due + timedelta(minutes=10)
            )
            self.assertEqual(overdue_stats["overdue"], 1)
            async with self.sessions() as session:
                task = await session.get(Task, task_id)
                self.assertEqual(task.status, TaskStatus.OVERDUE)
                self.assertFalse(await close_task_working_topic(session, bot, self.settings, task))

            # Daily admin digest now sends 1 concise message («ЭРА · на сегодня») and deduplicates on repeat.
            bot.send_message.reset_mock()
            sent1 = await send_daily_admin_action_digest(bot, self.settings, self.sessions, force=True)
            sent2 = await send_daily_admin_action_digest(bot, self.settings, self.sessions, force=True)
            self.assertEqual(sent1, 1)
            self.assertEqual(sent2, 0)
            self.assertIn("ЭРА · на сегодня", bot.send_message.call_args.args[1])

            # HQ pin creates once and updates in place on second call.
            hq1 = await sync_leaders_hq_pin(bot, self.settings, self.sessions)
            self.assertEqual(hq1["status"], "created")
            hq2 = await sync_leaders_hq_pin(bot, self.settings, self.sessions)
            self.assertEqual(hq2["status"], "unchanged")

            # Monday 09:00 summary sends once for the ISO week.
            monday = datetime(2026, 11, 30, 9, 5, tzinfo=ZoneInfo("Asia/Yerevan"))
            self.assertTrue(await send_leaders_monday_summary(bot, self.settings, self.sessions, now=monday))
            self.assertFalse(await send_leaders_monday_summary(bot, self.settings, self.sessions, now=monday))

    async def test_daily_digest_only_for_new_urgent_items_and_repeats_unresolved_on_monday(self) -> None:
        bot = SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(message_id=1)))
        tuesday = datetime(2026, 12, 1, 9, 5, tzinfo=ZoneInfo("Asia/Yerevan"))

        async def digest(days: int) -> int:
            return await send_daily_admin_action_digest(
                bot, self.settings, self.sessions, now=tuesday + timedelta(days=days), force=True)

        def task(title: str, status: str, **extra) -> Task:
            return Task(title=title, description="x", creator_id=self.admin.id, status=status, **extra)

        with patch("app.services.notification_service._session_factory", return_value=self.sessions):
            async with self.sessions() as session:
                session.add(task("Свежий результат", TaskStatus.REVIEW, updated_at=tuesday - timedelta(hours=2)))
                await session.commit()
            self.assertEqual(await digest(0), 0)  # nothing urgent yet
            self.assertEqual(await digest(1), 1)  # the result has waited for more than a day
            self.assertEqual(await digest(2), 0)  # same list, no repeat
            async with self.sessions() as session:
                session.add(task("Новая просрочка", TaskStatus.IN_PROGRESS, deadline=tuesday + timedelta(days=2)))
                await session.commit()
            self.assertEqual(await digest(3), 1)
            text = bot.send_message.call_args.args[1]
            self.assertLess(text.index("Новая просрочка"), text.index("Свежий результат"))
            self.assertEqual(await digest(4), 0)
            self.assertEqual(await digest(6), 1)  # Monday reminds about everything unresolved

    async def test_delivery_error_exposed_and_retry_respects_review_required(self) -> None:
        from app.database.models import TaskDelivery

        due = datetime.now(timezone.utc) + timedelta(hours=12)
        with patch("app.services.notification_service._session_factory", return_value=self.sessions):
            # Creating while bot is unavailable exposes explicit delivery_error instead of silent success.
            offline_client = self._client(self.admin, bot=None)
            created = offline_client.post(
                "/api/v1/workcenter/tasks",
                json={"title": "Проверить отправку", "deadline": due.isoformat()},
            )
            self.assertEqual(created.status_code, 200)
            body = created.json()
            self.assertEqual(body["delivery_status"], "pending")
            self.assertIsNone(body["telegram_url"])
            self.assertTrue(body["delivery_error"])
            task_id = body["id"]

            # Retrying once bot is online publishes the card to the leaders tasks topic.
            online_bot = SimpleNamespace(
                send_message=AsyncMock(return_value=SimpleNamespace(message_id=987)),
                edit_message_text=AsyncMock(),
            )
            online_client = self._client(self.admin, bot=online_bot)
            retried = online_client.post(
                f"/api/v1/workcenter/tasks/{task_id}/action",
                json={"action": "retry_delivery"},
            )
            self.assertEqual(retried.status_code, 200)
            self.assertEqual(retried.json()["delivery_status"], "sent")
            self.assertIsNone(retried.json()["delivery_error"])
            self.assertTrue(retried.json()["telegram_url"])

            # Uncertain (review_required) deliveries must never be retried automatically.
            created2 = offline_client.post(
                "/api/v1/workcenter/tasks",
                json={"title": "Неопределённая отправка", "deadline": due.isoformat()},
            )
            task2_id = created2.json()["id"]
            async with self.sessions() as session:
                delivery = await session.scalar(
                    select(TaskDelivery).where(TaskDelivery.task_id == task2_id, TaskDelivery.chat_key == "leaders")
                )
                delivery.status = "review_required"
                delivery.telegram_message_id = None
                await session.commit()

            blocked = online_client.post(
                f"/api/v1/workcenter/tasks/{task2_id}/action",
                json={"action": "retry_delivery"},
            )
            self.assertEqual(blocked.status_code, 422)
            self.assertIn("неопредел", blocked.json()["detail"].lower())
