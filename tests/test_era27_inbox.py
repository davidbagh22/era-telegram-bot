"""Offline tests. No Telegram client, network, application database or settings."""
import asyncio
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.services.era27_inbox import WebhookInbox, inbox


class InboxTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = create_async_engine("sqlite+aiosqlite:///" + tmp.name + "/test.db")
        self.addAsyncCleanup(self.db.dispose)
        self.key = Fernet.generate_key()
        self.dispatch = AsyncMock()
        self.now = 1_000_000
        self.queue = self.make_queue()
        await self.queue.prepare()
        self.payload = {"update_id": 12, "message": {"text": "synthetic-secret"}}

    def make_queue(self, bot_id=7, key=None):
        return WebhookInbox(self.db, bot_id, key or self.key, self.dispatch, clock=lambda: self.now)

    async def rows(self):
        async with self.db.connect() as conn:
            return (await conn.execute(select(inbox))).mappings().all()

    async def test_off_by_default_and_requires_dedicated_key(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(WebhookInbox.configured(self.db, 7, self.dispatch))
            os.environ["ERA_WEBHOOK_INBOX"] = "1"
            with self.assertRaises(RuntimeError):
                WebhookInbox.configured(self.db, 7, self.dispatch)

    async def test_restart_dedup_and_privacy(self):
        await self.queue.put(self.payload)
        await self.queue.put(self.payload)
        row, = await self.rows()
        self.assertNotIn("synthetic-secret", str(row))
        restarted = self.make_queue()
        self.assertTrue(await restarted.process_one())
        await restarted.put(self.payload)
        self.assertFalse(await restarted.process_one())
        self.dispatch.assert_awaited_once_with(self.payload)
        row, = await self.rows()
        self.assertEqual(row["status"], "done")
        self.assertIsNone(row["payload"])

    async def test_racing_workers_only_dispatch_once(self):
        await asyncio.gather(*(self.queue.put(self.payload) for _ in range(4)))
        await asyncio.gather(self.queue.process_one(), self.make_queue().process_one())
        self.dispatch.assert_awaited_once()

    async def test_bot_isolation(self):
        await self.queue.put(self.payload)
        other = self.make_queue(bot_id=8)
        self.assertFalse(await other.process_one())
        await other.put(self.payload)
        self.assertEqual(len(await self.rows()), 2)

    async def test_uncertain_delivery_never_retried_or_logged(self):
        self.dispatch.side_effect = RuntimeError("synthetic-secret")
        await self.queue.put(self.payload)
        with self.assertLogs("app.services.era27_inbox", level="ERROR") as logs:
            await self.queue.process_one()
        self.assertNotIn("synthetic-secret", str(logs.output))
        self.assertFalse(await self.make_queue().process_one())
        row, = await self.rows()
        self.assertEqual(row["status"], "uncertain")
        self.assertIsNone(row["payload"])

    async def test_interrupted_dispatch_never_replayed(self):
        self.dispatch.side_effect = asyncio.CancelledError()
        await self.queue.put(self.payload)
        with self.assertRaises(asyncio.CancelledError):
            await self.queue.process_one()
        self.now += 3600
        await self.queue.cleanup()
        self.assertFalse(await self.make_queue().process_one())
        row, = await self.rows()
        self.assertEqual(row["status"], "uncertain")
        self.assertIsNone(row["payload"])

    async def test_key_mismatch_preserves_ciphertext_for_recovery(self):
        await self.queue.put(self.payload)
        with self.assertRaises(RuntimeError):
            await self.make_queue(key=Fernet.generate_key()).prepare()
        self.assertTrue(await self.queue.process_one())

    async def test_expired_payload_not_sent_and_receipts_pruned(self):
        await self.queue.put(self.payload)
        self.now += 86401
        self.assertFalse(await self.queue.process_one())
        await self.queue.cleanup()
        row, = await self.rows()
        self.assertEqual(row["status"], "expired")
        self.assertIsNone(row["payload"])
        self.now += 8 * 86400
        await self.queue.cleanup()
        self.assertEqual(await self.rows(), [])

    async def test_bad_row_cannot_block_the_next_update(self):
        from sqlalchemy import update
        await self.queue.put(self.payload)
        async with self.db.begin() as conn:
            await conn.execute(update(inbox).values(payload=b"broken"))
        await self.make_queue().prepare()
        await self.queue.put({"update_id":13})
        self.assertTrue(await self.queue.process_one())
        self.assertTrue(await self.queue.process_one())
        self.dispatch.assert_awaited_once_with({"update_id":13})
        self.assertEqual({r["status"] for r in await self.rows()}, {"done","quarantined"})

    async def test_child_cancellation_does_not_stop_worker(self):
        self.dispatch.side_effect = [asyncio.CancelledError(), None]
        await self.queue.put(self.payload)
        await self.queue.put({"update_id":13})
        worker = asyncio.create_task(self.queue.run())
        try:
            async with asyncio.timeout(4):
                while self.dispatch.await_count < 2:
                    await asyncio.sleep(0.02)
        finally:
            self.queue.stop()
            await asyncio.wait_for(worker, 2)
        self.assertEqual({r["status"] for r in await self.rows()}, {"uncertain", "done"})

    async def test_failed_cleanup_does_not_starve_dispatch(self):
        await self.queue.put(self.payload)
        self.queue.cleanup = AsyncMock(side_effect=OSError("synthetic-secret"))
        self.queue.maintenance_at = 0
        self.dispatch.side_effect = lambda _: self.queue.stop()
        with self.assertLogs("app.services.era27_inbox", level="ERROR") as logs:
            await asyncio.wait_for(self.queue.run(), 2)
        self.dispatch.assert_awaited_once_with(self.payload)
        self.assertNotIn("synthetic-secret", str(logs.output))

    async def test_worker_wakes_and_stops(self):
        worker = asyncio.create_task(self.queue.run())
        try:
            await self.queue.put(self.payload)
            async with asyncio.timeout(4):
                while not self.dispatch.await_count:
                    await asyncio.sleep(0.02)
        finally:
            self.queue.stop()
            await asyncio.wait_for(worker, 2)


class WebhookRouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from fastapi import BackgroundTasks

        from app.webapp import telegram_webhook

        self.route = telegram_webhook
        self.state = SimpleNamespace(
            settings=SimpleNamespace(effective_webhook_secret="synthetic"),
            bot=Mock(), dispatcher=Mock(),
        )
        self.bg = BackgroundTasks()
        self.request = SimpleNamespace(
            app=SimpleNamespace(state=self.state),
            json=AsyncMock(return_value={"update_id": 8}),
        )

    async def test_disabled_preserves_background_dispatch(self):
        response = await self.route(self.request, self.bg, "synthetic")
        self.assertEqual(response, {"ok": True})
        self.assertEqual(len(self.bg.tasks), 1)

    async def test_authentication_precedes_storage(self):
        from fastapi import HTTPException

        self.state.webhook_inbox = AsyncMock()
        with self.assertRaises(HTTPException) as caught:
            await self.route(self.request, self.bg, "wrong")
        self.assertEqual(caught.exception.status_code, 403)
        self.request.json.assert_not_called()
        self.state.webhook_inbox.put.assert_not_called()

    async def test_enabled_waits_for_storage_without_double_dispatch(self):
        self.state.webhook_inbox = AsyncMock()
        response = await self.route(self.request, self.bg, "synthetic")
        self.assertEqual(response, {"ok": True})
        self.state.webhook_inbox.put.assert_awaited_once_with({"update_id": 8})
        self.assertFalse(self.bg.tasks)

    async def test_unavailable_storage_does_not_acknowledge(self):
        from fastapi import HTTPException

        self.state.webhook_inbox = AsyncMock()
        self.state.webhook_inbox.put.side_effect = RuntimeError("synthetic-secret")
        with self.assertRaises(HTTPException) as caught:
            await self.route(self.request, self.bg, "synthetic")
        self.assertEqual(caught.exception.status_code, 503)
        self.assertNotIn("synthetic-secret", caught.exception.detail)
        self.assertFalse(self.bg.tasks)

    async def test_invalid_json_is_sanitized(self):
        from fastapi import HTTPException
        self.request.json.side_effect = ValueError("synthetic-secret")
        with self.assertRaises(HTTPException) as caught:
            await self.route(self.request,self.bg,"synthetic")
        self.assertEqual(caught.exception.status_code,400)
        self.assertNotIn("synthetic-secret",caught.exception.detail)
