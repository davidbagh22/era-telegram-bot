"""Activity proof admin notices must follow a durable commit (#529)."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

from app.handlers.participant.event_activities_block15 import proof_finish, proof_start
from app.utils.constants import ApplicationStatus


def _approved_user():
    return SimpleNamespace(
        id=7,
        first_name="Анна",
        last_name="ЭРА",
        application_status=ApplicationStatus.APPROVED,
        is_blocked=False,
        is_archived=False,
    )


class ActivityProofCommitBeforeNoticeTests(IsolatedAsyncioTestCase):
    async def test_proof_finish_commits_before_admin_notice(self):
        activity = SimpleNamespace(
            id=3,
            event_id=9,
            title="Фотоотчет",
            description="Сделайте фото",
            points=5,
            is_active=True,
            submission_type="text",
        )
        event = SimpleNamespace(id=9, title="Встреча")
        message = SimpleNamespace(text="Готово", caption=None, answer=AsyncMock())
        state = SimpleNamespace(
            get_data=AsyncMock(return_value={"activity_id": 3, "proof_type": "text"}),
            clear=AsyncMock(),
        )
        session = SimpleNamespace(
            get=AsyncMock(side_effect=[activity, event]),
            scalar=AsyncMock(side_effect=[SimpleNamespace(event_id=9), None]),
            add=MagicMock(),
            flush=AsyncMock(),
            commit=AsyncMock(),
        )
        order: list[str] = []

        async def track_flush():
            order.append("flush")

        async def track_commit():
            order.append("commit")

        session.flush = track_flush
        session.commit = track_commit

        async def track_notify(*_args, **_kwargs):
            order.append("notify")

        with patch(
            "app.handlers.participant.event_activities_block15._notify_proof",
            new=track_notify,
        ):
            await proof_finish(
                message,
                _approved_user(),
                session,
                state,
                SimpleNamespace(),
                SimpleNamespace(),
            )

        self.assertEqual(order, ["flush", "commit", "notify"])
        state.clear.assert_awaited_once()
        message.answer.assert_awaited_once()


    async def test_archived_user_cannot_finish_existing_proof_fsm(self):
        activity = SimpleNamespace(id=3, event_id=9, is_active=True, deadline=None)
        message = SimpleNamespace(text="Готово", caption=None, answer=AsyncMock())
        state = SimpleNamespace(
            get_data=AsyncMock(return_value={"activity_id": 3, "proof_type": "text"}),
            clear=AsyncMock(),
        )
        session = SimpleNamespace(
            get=AsyncMock(return_value=activity), scalar=AsyncMock(),
            add=MagicMock(), flush=AsyncMock(), commit=AsyncMock(),
        )
        user = SimpleNamespace(
            id=7, application_status=ApplicationStatus.APPROVED,
            is_blocked=False, is_archived=True,
        )
        with patch(
            "app.handlers.participant.event_activities_block15._notify_proof",
            new=AsyncMock(),
        ) as notify:
            await proof_finish(message, user, session, state, SimpleNamespace(), SimpleNamespace())
        session.get.assert_not_awaited()
        session.scalar.assert_not_awaited()
        session.add.assert_not_called()
        session.commit.assert_not_awaited()
        state.clear.assert_awaited_once()
        notify.assert_not_awaited()

    async def test_expired_activity_cannot_be_started_or_submitted(self):
        expired = datetime.now(timezone.utc) - timedelta(minutes=1)
        activity = SimpleNamespace(
            id=3, event_id=9, is_active=True, deadline=expired,
            title="Фотоотчет", description="Сделайте фото", points=5,
            submission_type="text",
        )
        call = SimpleNamespace(
            data="activity:do:3", answer=AsyncMock(),
            message=SimpleNamespace(answer=AsyncMock()),
        )
        state = SimpleNamespace(set_state=AsyncMock(), update_data=AsyncMock())
        session = SimpleNamespace(get=AsyncMock(return_value=activity), scalar=AsyncMock())
        await proof_start(call, _approved_user(), session, state, SimpleNamespace(), SimpleNamespace())
        session.get.assert_awaited_once()
        session.scalar.assert_not_awaited()
        state.set_state.assert_not_awaited()
        self.assertIn("закрыта", call.message.answer.await_args.args[0])

        message = SimpleNamespace(text="Готово", caption=None, answer=AsyncMock())
        finish_state = SimpleNamespace(
            get_data=AsyncMock(return_value={"activity_id": 3, "proof_type": "text"}),
            clear=AsyncMock(),
        )
        finish_session = SimpleNamespace(
            get=AsyncMock(return_value=activity), scalar=AsyncMock(),
            add=MagicMock(), flush=AsyncMock(), commit=AsyncMock(),
        )
        with patch(
            "app.handlers.participant.event_activities_block15._notify_proof",
            new=AsyncMock(),
        ) as notify:
            await proof_finish(message, _approved_user(), finish_session, finish_state, SimpleNamespace(), SimpleNamespace())
        finish_session.scalar.assert_not_awaited()
        finish_session.add.assert_not_called()
        finish_state.clear.assert_awaited_once()
        notify.assert_not_awaited()

    async def test_cancelled_registration_cannot_submit_proof(self):
        activity = SimpleNamespace(id=3, event_id=9, is_active=True, deadline=None)
        message = SimpleNamespace(text="Готово", caption=None, answer=AsyncMock())
        state = SimpleNamespace(
            get_data=AsyncMock(return_value={"activity_id": 3, "proof_type": "text"}),
            clear=AsyncMock(),
        )
        session = SimpleNamespace(
            get=AsyncMock(return_value=activity), scalar=AsyncMock(return_value=None),
            add=MagicMock(), flush=AsyncMock(), commit=AsyncMock(),
        )
        with patch(
            "app.handlers.participant.event_activities_block15._notify_proof",
            new=AsyncMock(),
        ) as notify:
            await proof_finish(message, _approved_user(), session, state, SimpleNamespace(), SimpleNamespace())
        session.scalar.assert_awaited_once()
        session.add.assert_not_called()
        session.commit.assert_not_awaited()
        state.clear.assert_awaited_once()
        notify.assert_not_awaited()
        self.assertIn("зарегистрированным", message.answer.await_args.args[0])

    async def test_pending_or_approved_proof_cannot_be_overwritten_after_fsm_start(self):
        for status in ("pending", "leader_approved", "approved"):
            with self.subTest(status=status):
                activity = SimpleNamespace(id=3, event_id=9, is_active=True, deadline=None)
                existing = SimpleNamespace(status=status, text="Оригинал")
                message = SimpleNamespace(text="Попытка замены", caption=None, answer=AsyncMock())
                state = SimpleNamespace(
                    get_data=AsyncMock(return_value={"activity_id": 3, "proof_type": "text"}),
                    clear=AsyncMock(),
                )
                session = SimpleNamespace(
                    get=AsyncMock(return_value=activity),
                    scalar=AsyncMock(side_effect=[SimpleNamespace(event_id=9), existing]),
                    add=MagicMock(), flush=AsyncMock(), commit=AsyncMock(),
                )
                with patch(
                    "app.handlers.participant.event_activities_block15._notify_proof",
                    new=AsyncMock(),
                ) as notify:
                    await proof_finish(message, _approved_user(), session, state, SimpleNamespace(), SimpleNamespace())
                self.assertEqual(session.scalar.await_count, 2)
                session.add.assert_not_called()
                session.commit.assert_not_awaited()
                state.clear.assert_awaited_once()
                notify.assert_not_awaited()
                self.assertIn("уже сохранён", message.answer.await_args.args[0])

