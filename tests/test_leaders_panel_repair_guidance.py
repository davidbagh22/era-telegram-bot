"""Unconfirmed Leaders panel receipts must fail closed with an actionable repair hint."""
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from app.services.leaders_topics_service import delivery_topic, panel_repair_guidance


class LeadersPanelRepairGuidanceTests(IsolatedAsyncioTestCase):
    def test_repair_guidance_names_topic_command_without_new_panel(self):
        hint = panel_repair_guidance("tasks")
        self.assertIn("/leaders_repair tasks", hint)
        self.assertIn("Задачи", hint)
        self.assertIn("Новую панель не создавайте", hint)

    async def test_delivery_blocks_with_tasks_repair_steps(self):
        session = SimpleNamespace(
            scalar=AsyncMock(
                return_value=SimpleNamespace(
                    value='{"mode":"forum","thread_id":7,"message_state":"uncertain","message_id":17}',
                )
            ),
            scalars=AsyncMock(),
        )
        with self.assertRaises(ValueError) as raised:
            await delivery_topic(session, -1001, "tasks")
        text = str(raised.exception)
        self.assertIn("Панель темы лидеров не подтверждена", text)
        self.assertIn("/leaders_repair tasks", text)
        self.assertIn("Mini App", text)
        session.scalars.assert_not_awaited()
