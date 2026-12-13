"""Audit items 2/3/15/23: failed DMs must be surfaced, not swallowed."""
from __future__ import annotations

import unittest
from importlib import import_module
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.handlers.leader_chat_workcenter import _notify_assignee
from tests.test_admin_api import _admin, _build_app, _target_user


class LeadersChatNotifyAssigneeTests(IsolatedAsyncioTestCase):
    async def test_failed_dm_warns_leaders_chat_and_audits(self) -> None:
        task = SimpleNamespace(id=9)
        assignee = SimpleNamespace(id=2, telegram_id=777)
        reply_to = SimpleNamespace(reply=AsyncMock())
        with (
            patch(
                "app.handlers.leader_chat_workcenter.safe_send",
                new=AsyncMock(return_value=False),
            ),
            patch("app.handlers.leader_chat_workcenter.audit", new=AsyncMock()) as audit_mock,
        ):
            delivered = await _notify_assignee(
                SimpleNamespace(), SimpleNamespace(), task, assignee, "ok",
                actor_id=3, decision="approved", reply_to=reply_to,
            )
        self.assertFalse(delivered)
        self.assertEqual(audit_mock.await_args.kwargs["action"], "task.participant_notify_failed")
        self.assertEqual(audit_mock.await_args.kwargs["entity_id"], 9)
        self.assertIn("не доставлено", reply_to.reply.await_args.args[0])

    async def test_delivered_dm_is_silent(self) -> None:
        reply_to = SimpleNamespace(reply=AsyncMock())
        with (
            patch(
                "app.handlers.leader_chat_workcenter.safe_send",
                new=AsyncMock(return_value=True),
            ),
            patch("app.handlers.leader_chat_workcenter.audit", new=AsyncMock()) as audit_mock,
        ):
            delivered = await _notify_assignee(
                SimpleNamespace(), SimpleNamespace(), SimpleNamespace(id=9),
                SimpleNamespace(id=2, telegram_id=777), "ok",
                actor_id=3, decision="revision", reply_to=reply_to,
            )
        self.assertTrue(delivered)
        audit_mock.assert_not_awaited()
        reply_to.reply.assert_not_awaited()


class ApplicationDecisionDeliveryFlagTests(unittest.TestCase):
    def _post(self, path, module, service, json=None, extra_patches=(), send_ok=False):
        target = _target_user()
        session = SimpleNamespace(get=AsyncMock(return_value=target))
        client = TestClient(_build_app(_admin(), session, bot=SimpleNamespace()))
        decision = SimpleNamespace(changed=True, code="x")
        patches = [
            patch(f"{module}.{service}", new=AsyncMock(return_value=decision)),
            patch(f"{module}.safe_send", new=AsyncMock(return_value=send_ok)),
            patch(f"{module}.audit", new=AsyncMock()),
            *[patch(f"{module}.{name}", new=AsyncMock()) for name in extra_patches],
        ]
        for p in patches:
            p.start()
        try:
            response = client.post(path, json=json)
            audit_calls = import_module(module).audit.await_args_list
        finally:
            for p in patches:
                p.stop()
        return response, audit_calls

    def test_approve_reports_undelivered(self) -> None:
        response, audit_calls = self._post(
            "/api/v1/admin/applications/10/approve", "app.api.v1.admin", "approve_application",
            extra_patches=("send_approval_general_chat_invite", "sync_user_chat_access"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIs(response.json()["notified"], False)
        self.assertEqual(audit_calls[0].kwargs["action"], "application.notify_failed")

    def test_approve_reports_delivered(self) -> None:
        response, audit_calls = self._post(
            "/api/v1/admin/applications/10/approve", "app.api.v1.admin", "approve_application",
            extra_patches=("send_approval_general_chat_invite", "sync_user_chat_access"),
            send_ok=True,
        )
        self.assertIs(response.json()["notified"], True)
        self.assertEqual(audit_calls, [])

    def test_request_info_reports_undelivered(self) -> None:
        response, audit_calls = self._post(
            "/api/v1/admin/applications/10/request-info", "app.api.v1.admin", "request_more_info",
            json={"comment": "add phone"},
        )
        self.assertIs(response.json()["notified"], False)
        self.assertEqual(audit_calls[0].kwargs["new_value"], {"decision": "needs_info"})

    def test_reject_reports_undelivered(self) -> None:
        response, audit_calls = self._post(
            "/api/v1/admin/applications/10/reject",
            "app.api.v1.admin_application_decisions", "reject_application",
            json={"comment": "no fit"}, extra_patches=("sync_user_chat_access",),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIs(response.json()["notified"], False)
        self.assertEqual(audit_calls[0].kwargs["new_value"], {"decision": "rejected"})
