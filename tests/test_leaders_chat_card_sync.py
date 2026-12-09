"""Leaders chat lifecycle must refresh the Telegram card from the shared Task row."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from app.handlers.leader_chat_workcenter import (
    handle_leaders_task_card_action,
    save_leaders_task_result,
)
from app.utils.constants import ApplicationStatus, TaskStatus


class LeadersScopedCreateAccessTests(IsolatedAsyncioTestCase):
    async def test_scoped_head_can_create_without_full_admin(self) -> None:
        from app.handlers.leader_chat_workcenter import _can_create

        head = SimpleNamespace(
            id=5,
            telegram_id=5005,
            is_archived=False,
            is_blocked=False,
            role="head",
        )
        settings = SimpleNamespace(admin_ids=[1])
        with (
            patch(
                "app.services.authorization_service.is_full_admin",
                return_value=False,
            ),
            patch(
                "app.services.leaders_workspace.can_create_any",
                new=AsyncMock(return_value=True),
            ) as scopes,
        ):
            allowed = await _can_create(SimpleNamespace(), head, settings, head.telegram_id)
        self.assertTrue(allowed)
        scopes.assert_awaited_once()

    async def test_plain_member_without_scope_cannot_create(self) -> None:
        from app.handlers.leader_chat_workcenter import _can_create

        member = SimpleNamespace(
            id=6,
            telegram_id=6006,
            is_archived=False,
            is_blocked=False,
            role="leader",
        )
        settings = SimpleNamespace(admin_ids=[1])
        with (
            patch(
                "app.services.authorization_service.is_full_admin",
                return_value=False,
            ),
            patch(
                "app.services.leaders_workspace.can_create_any",
                new=AsyncMock(return_value=False),
            ),
        ):
            allowed = await _can_create(SimpleNamespace(), member, settings, member.telegram_id)
        self.assertFalse(allowed)

    async def test_begin_group_task_keeps_scoped_creator(self) -> None:
        from app.handlers.leader_chat_workcenter import begin_group_task

        head = SimpleNamespace(
            id=5,
            telegram_id=5005,
            is_archived=False,
            is_blocked=False,
            role="head",
        )
        source = SimpleNamespace(
            text="Подготовить отчёт",
            caption=None,
            message_id=101,
            message_thread_id=41,
        )
        message = SimpleNamespace(
            chat=SimpleNamespace(id=-1001),
            from_user=SimpleNamespace(id=5005),
            reply_to_message=source,
            message_thread_id=41,
            reply=AsyncMock(),
        )
        state = SimpleNamespace(
            clear=AsyncMock(),
            update_data=AsyncMock(),
            set_state=AsyncMock(),
        )
        settings = SimpleNamespace(leaders_chat_id=-1001, admin_ids=[1])
        with (
            patch(
                "app.handlers.leader_chat_workcenter._can_create",
                new=AsyncMock(return_value=True),
            ) as gate,
            patch(
                "app.handlers.leader_chat_workcenter.delivery_topic",
                new=AsyncMock(return_value=41),
            ),
        ):
            await begin_group_task(message, state, head, settings, SimpleNamespace())
        gate.assert_awaited()
        state.set_state.assert_awaited_once()
        self.assertEqual(state.update_data.await_args.kwargs["task_creator_id"], 5)


class LeadersTaskCommandRoutingTests(unittest.TestCase):
    def test_private_wizard_cannot_claim_group_task_command(self) -> None:
        from app.handlers.leader_chat_workcenter import router as workcenter_router
        from app.handlers.leaders_workspace import router as workspace_router

        private = next(
            handler
            for handler in workspace_router.message.handlers
            if getattr(handler.callback, "__name__", "") == "start_task"
        )
        group = next(
            handler
            for handler in workcenter_router.message.handlers
            if getattr(handler.callback, "__name__", "") == "begin_group_task"
        )
        private_magic = next(item.magic for item in private.filters if item.magic is not None)
        group_magic = next(item.magic for item in group.filters if item.magic is not None)

        def _chat(chat_type: str) -> SimpleNamespace:
            return SimpleNamespace(chat=SimpleNamespace(type=chat_type), text="/task")

        self.assertTrue(private_magic.resolve(_chat("private")))
        self.assertFalse(private_magic.resolve(_chat("group")))
        self.assertFalse(private_magic.resolve(_chat("supergroup")))
        self.assertFalse(group_magic.resolve(_chat("private")))
        self.assertTrue(group_magic.resolve(_chat("group")))
        self.assertTrue(group_magic.resolve(_chat("supergroup")))


class LeadersChatCardSyncTests(IsolatedAsyncioTestCase):
    async def test_start_refreshes_card_from_shared_task_row(self) -> None:
        task = SimpleNamespace(id=42, assignee_id=7, status=TaskStatus.NEW)
        assignee = SimpleNamespace(
            id=7,
            telegram_id=1002,
            application_status=ApplicationStatus.APPROVED,
            is_archived=False,
            is_blocked=False,
        )
        session = SimpleNamespace(commit=AsyncMock(), rollback=AsyncMock())
        bot = SimpleNamespace(send_message=AsyncMock())
        settings = SimpleNamespace(leaders_chat_id=-1001)
        call = SimpleNamespace(
            data="leaders_task:start:42",
            message=SimpleNamespace(chat=SimpleNamespace(id=-1001), reply=AsyncMock()),
            answer=AsyncMock(),
        )
        state = SimpleNamespace(clear=AsyncMock(), update_data=AsyncMock(), set_state=AsyncMock())

        with (
            patch(
                "app.handlers.leader_chat_workcenter._card_task",
                new=AsyncMock(return_value=task),
            ),
            patch("app.handlers.leader_chat_workcenter.audit", new=AsyncMock()),
            patch(
                "app.handlers.leader_chat_workcenter.sync_one_card",
                new=AsyncMock(),
            ) as sync_card,
        ):
            await handle_leaders_task_card_action(
                call,
                state,
                session,
                settings,
                assignee,
                SimpleNamespace(id=1002),
                bot,
            )

        self.assertEqual(task.status, TaskStatus.IN_PROGRESS)
        sync_card.assert_awaited_once_with(session, bot, settings, task)
        self.assertIn("Карточка обновлена", call.message.reply.await_args.args[0])

    async def test_submit_result_refreshes_card_to_review(self) -> None:
        task = SimpleNamespace(id=42, assignee_id=7, status=TaskStatus.IN_PROGRESS)
        assignee = SimpleNamespace(
            id=7,
            telegram_id=1002,
            application_status=ApplicationStatus.APPROVED,
            is_archived=False,
            is_blocked=False,
        )
        session = SimpleNamespace(
            get=AsyncMock(return_value=task),
            scalar=AsyncMock(return_value=None),
            add=AsyncMock(),
            commit=AsyncMock(),
            rollback=AsyncMock(),
        )
        bot = SimpleNamespace(send_message=AsyncMock())
        settings = SimpleNamespace(leaders_chat_id=-1001)
        state = SimpleNamespace(
            get_data=AsyncMock(
                return_value={"leaders_task_id": 42, "leaders_task_chat_id": -1001}
            ),
            clear=AsyncMock(),
        )
        message = SimpleNamespace(
            chat=SimpleNamespace(id=-1001),
            text="Готово: отчёт приложен",
            caption=None,
            reply=AsyncMock(),
            bot=bot,
        )

        with (
            patch("app.handlers.leader_chat_workcenter.audit", new=AsyncMock()),
            patch(
                "app.handlers.leader_chat_workcenter.sync_one_card",
                new=AsyncMock(),
            ) as sync_card,
        ):
            await save_leaders_task_result(message, state, session, settings, assignee, bot)

        self.assertEqual(task.status, TaskStatus.REVIEW)
        sync_card.assert_awaited_once_with(session, bot, settings, task)
        self.assertIn("на проверку", message.reply.await_args.args[0])
        self.assertIn("Карточка обновлена", message.reply.await_args.args[0])

    async def test_card_refresh_failure_keeps_task_status(self) -> None:
        task = SimpleNamespace(id=42, assignee_id=7, status=TaskStatus.NEW)
        assignee = SimpleNamespace(
            id=7,
            telegram_id=1002,
            application_status=ApplicationStatus.APPROVED,
            is_archived=False,
            is_blocked=False,
        )
        session = SimpleNamespace(commit=AsyncMock(), rollback=AsyncMock())
        bot = SimpleNamespace(send_message=AsyncMock())
        settings = SimpleNamespace(leaders_chat_id=-1001)
        call = SimpleNamespace(
            data="leaders_task:start:42",
            message=SimpleNamespace(chat=SimpleNamespace(id=-1001), reply=AsyncMock()),
            answer=AsyncMock(),
        )
        state = SimpleNamespace(clear=AsyncMock(), update_data=AsyncMock(), set_state=AsyncMock())

        with (
            patch(
                "app.handlers.leader_chat_workcenter._card_task",
                new=AsyncMock(return_value=task),
            ),
            patch("app.handlers.leader_chat_workcenter.audit", new=AsyncMock()),
            patch(
                "app.handlers.leader_chat_workcenter.sync_one_card",
                new=AsyncMock(side_effect=RuntimeError("telegram down")),
            ),
        ):
            await handle_leaders_task_card_action(
                call,
                state,
                session,
                settings,
                assignee,
                SimpleNamespace(id=1002),
                bot,
            )

        self.assertEqual(task.status, TaskStatus.IN_PROGRESS)
        self.assertIn("фоновая синхронизация", call.message.reply.await_args.args[0])
        session.rollback.assert_awaited()

    async def test_chat_create_applies_shared_creation_scope(self) -> None:
        from datetime import datetime, timedelta, timezone

        from app.handlers.leader_chat_workcenter import finish_group_task

        creator = SimpleNamespace(id=1, telegram_id=1001)
        assignee = SimpleNamespace(
            id=2,
            telegram_id=1002,
            first_name="Анна",
            last_name="Лидер",
            username="anna_l",
            application_status=ApplicationStatus.APPROVED,
            is_archived=False,
            is_blocked=False,
        )
        created = {}

        class _TaskStub:
            def __init__(self, **kwargs):
                created.update(kwargs)
                self.id = 99
                for key, value in kwargs.items():
                    setattr(self, key, value)

        session = SimpleNamespace(
            get=AsyncMock(side_effect=lambda model, obj_id: {
                1: creator,
                2: assignee,
            }.get(obj_id)),
            add=AsyncMock(),
            flush=AsyncMock(),
            commit=AsyncMock(),
            rollback=AsyncMock(),
        )
        state = SimpleNamespace(
            get_data=AsyncMock(
                return_value={
                    "task_creator_id": 1,
                    "task_assignee_id": 2,
                    "task_title": "Подготовить отчёт",
                    "task_description": "Краткий итог недели",
                    "task_chat_id": -1001,
                }
            ),
            clear=AsyncMock(),
        )
        future = (datetime.now(timezone.utc) + timedelta(days=3)).astimezone().strftime("%d.%m.%Y %H:%M")
        message = SimpleNamespace(
            chat=SimpleNamespace(id=-1001),
            from_user=SimpleNamespace(id=1001),
            text=future,
            reply=AsyncMock(),
        )
        bot = AsyncMock()
        settings = SimpleNamespace(
            leaders_chat_id=-1001,
            timezone="Asia/Yerevan",
            effective_miniapp_url="https://era.example/app",
            admin_ids=[1001],
        )

        with (
            patch(
                "app.handlers.leader_chat_workcenter.delivery_topic",
                new=AsyncMock(return_value=7),
            ),
            patch(
                "app.handlers.leader_chat_workcenter.leader_service._creation_scope",
                new=AsyncMock(return_value=(11, None)),
            ),
            patch("app.handlers.leader_chat_workcenter.Task", _TaskStub),
            patch(
                "app.handlers.leader_chat_workcenter.TaskDelivery",
                lambda **kwargs: SimpleNamespace(
                    id=5,
                    telegram_message_id=None,
                    **{"status": "pending", **kwargs},
                ),
            ),
            patch("app.handlers.leader_chat_workcenter.audit", new=AsyncMock()),
            patch("app.handlers.leader_chat_workcenter.safe_send", new=AsyncMock(return_value=True)) as dm,
            patch(
                "app.handlers.leader_chat_workcenter.sync_one_card",
                new=AsyncMock(),
            ),
            patch("app.handlers.leader_chat_workcenter.open_app_button", return_value=None),
            patch(
                "app.handlers.leader_chat_workcenter.miniapp_task_url",
                return_value="https://era.example/app?task=99",
            ),
            patch("app.handlers.leader_chat_workcenter._can_create", new=AsyncMock(return_value=True)),
            patch("app.handlers.leader_chat_workcenter._eligible_assignee", return_value=True),
        ):
            await finish_group_task(message, state, session, settings, creator, bot)

        self.assertEqual(created.get("department_id"), 11)
        self.assertIsNone(created.get("direction_id"))
        self.assertEqual(created.get("assignee_id"), 2)
        self.assertEqual(created.get("creator_id"), 1)
        dm.assert_awaited()
        self.assertIn("создана", message.reply.await_args.args[0])
