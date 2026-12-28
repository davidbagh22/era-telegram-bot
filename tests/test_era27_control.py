import asyncio
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from app.services.era27_control import dashboard_sql, flags, private_chair, readiness, stage


class ControlTests(unittest.TestCase):
    def test_disabled_and_independent(self):
        self.assertFalse(flags({}))
        self.assertEqual(flags({"ERA27_DIAGNOSTICS":"1", "ERA27_CHAIR":"0"}), {"diagnostics"})
        self.assertFalse(flags({"ERA27_CHAIR":"true"}))

    def test_chair_only(self):
        user = NS(id=9, telegram_id=11, is_blocked=False, is_archived=False, application_status="approved")
        self.assertTrue(private_chair(user, 9, 11, 11))
        for args in [(None,9,11,11), (user,None,11,11), (user,9,12,12), (user,9,11,-2), (user,8,11,11)]:
            self.assertFalse(private_chair(*args))
        user.is_archived = True
        self.assertFalse(private_chair(user,9,11,11))

    def test_onboarding_boundaries(self):
        self.assertIsNone(stage(-1))
        self.assertIsNone(stage(91))
        self.assertEqual(len({stage(i) for i in (1,3,7,14,30,60,90)}), 7)

    def test_counts_are_unique_and_private(self):
        from scripts.era27_load import database
        db = database(500)
        try:
            row = db.execute(dashboard_sql(), {"now":100,"recent":70,"prior":40}).fetchone()
            self.assertEqual(row, (500,250,125,50,25))
            db.execute("UPDATE users SET is_archived=true")
            self.assertEqual(db.execute(dashboard_sql(), {"now":100,"recent":70,"prior":40}).fetchone()[:3], (0,0,0))
        finally:
            db.close()

    def test_health_checks(self):
        state = NS(settings=NS(effective_webhook_secret="ok", effective_base_url="url"),
                   scheduler=NS(running=True), dispatcher=NS(storage=NS(redis=NS(ping=AsyncMock(return_value=True)))))
        self.assertFalse(asyncio.run(readiness(state)))
        state.settings.effective_webhook_secret = ""
        state.scheduler.running = False
        state.dispatcher.storage.redis.ping.side_effect = ConnectionError("sensitive")
        self.assertEqual(set(asyncio.run(readiness(state))), {"webhook","scheduler","redis"})

    def test_pulse_rechecks_route_without_fallback(self):
        from app.services import leadership_weekly_service as service
        cycle = NS(announcement_message_id=99)
        with patch.object(service, "_pulse_delivery_topic", new=AsyncMock(side_effect=[ValueError("private"), 42])):
            with self.assertLogs(service.__name__, level="WARNING") as logs:
                self.assertFalse(asyncio.run(service._send_cycle_announcement(None,None,None,cycle,None)))
            self.assertIn("/leaders_diag",logs.output[0])
            self.assertNotIn("private",logs.output[0])
            self.assertTrue(asyncio.run(service._send_cycle_announcement(None,None,None,cycle,None)))

    def test_pause_before_reconnect_delay(self):
        from app import scheduler_leader as leader
        from unittest.mock import Mock
        scheduler = Mock(running=False)
        scheduler.start.side_effect = lambda: setattr(scheduler, "running", True)
        conn = NS(scalar=AsyncMock(side_effect=[True, OSError("offline")]),
                  commit=AsyncMock(), close=AsyncMock(), invalidate=AsyncMock())
        engine = NS(dialect=NS(name="postgresql"), connect=AsyncMock(return_value=conn))
        snapshot = []

        async def wait(_):
            snapshot.append(scheduler.pause.called)
            if len(snapshot) == 2:
                raise asyncio.CancelledError()

        with patch.object(leader.asyncio, "sleep", wait), self.assertRaises(asyncio.CancelledError):
            asyncio.run(leader.supervise_scheduler(scheduler, engine))
        self.assertEqual(snapshot, [False, True])
        conn.invalidate.assert_awaited_once()

    def test_telegram_controls_are_private_and_optional(self):
        import os
        from app.handlers_era27 import controls
        from unittest.mock import Mock
        user = NS(id=8, telegram_id=7, is_archived=False, is_blocked=False, application_status="approved")
        msg = NS(from_user=NS(id=7), chat=NS(type="private", id=7), answer=AsyncMock())
        db = AsyncMock()
        db.execute.return_value = Mock(one=lambda:(250, 30, 12, 3, 0))
        args = (msg, user, NS(era_chair_user_id=8), db, NS(command="chair_today"), {})
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(controls().message.handlers)
        db.execute.assert_not_awaited()
        with patch.dict(os.environ, {"ERA27_CHAIR":"1"}, clear=True):
            handler = controls().message.handlers[0].callback
        msg.chat.type = "group"
        asyncio.run(handler(*args))
        msg.answer.assert_not_awaited()
        msg.chat.type = "private"
        asyncio.run(handler(*args))
        msg.answer.assert_awaited_once()
        self.assertIn("250",msg.answer.await_args.args[0])
        self.assertNotIn("Просроч",msg.answer.await_args.args[0])

    def test_membership_review_does_not_approve_interested_users(self):
        from app.services.era27_control import membership_gaps
        wanted = {(12, 1), (12, 2), (14, 1)}
        actual = [(12, 1, "active"), (12, 2, "interested"), (15, 1, "active")]
        self.assertEqual(membership_gaps(wanted, actual), 2)
        self.assertEqual(actual[1][-1], "interested")

    def test_noop_storage_and_stalled_inbox(self):
        from app.services import era27_control as control
        state = NS(settings=NS(effective_base_url="url",effective_webhook_secret="ok"),
                   scheduler=NS(running=True), dispatcher=NS(storage=NS(redis=NS())),
                   inbox_task=NS(done=lambda:False),webhook_inbox=NS(last_progress=100))
        with patch.object(control.time,"monotonic",return_value=301):
            self.assertEqual(asyncio.run(readiness(state)), ["inbox"])

    def test_paused_scheduler_is_not_an_active_leader(self):
        state = NS(settings=NS(effective_base_url="url",effective_webhook_secret="key"),
                   scheduler=NS(running=True,state=2), dispatcher=NS(storage=NS()))
        self.assertEqual(asyncio.run(readiness(state)), ["scheduler"])
