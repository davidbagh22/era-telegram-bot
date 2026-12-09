"""Tests for enriched 4-block analytics, Mini App visual editor, and broadcast drafts/history."""
from __future__ import annotations

import unittest
from datetime import date, datetime, time, timedelta, timezone

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.deps import get_current_user, get_session, get_settings
from app.api.v1.router import api_router
from app.config import Settings
from app.database.base import Base
from app.database.models import (
    Broadcast,
    Event,
    EventRegistration,
    Task,
    TaskDelivery,
    TaskParticipant,
    TaskSubmission,
    User,
)
from app.database.system_models import NotificationDelivery
from app.utils.constants import ApplicationStatus, EventStatus, RegistrationStatus, Role, TaskStatus


class EnrichedAnalyticsAndEditorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.settings = Settings(
            bot_token="0000000000:CITESTTOKEN",
            admin_ids=[1001],
            leaders_chat_id=-100777,
        )
        async with self.sessions() as session:
            admin = User(id=1, telegram_id=1001, first_name="Админ", role=Role.ADMIN, application_status=ApplicationStatus.APPROVED)
            member = User(id=2, telegram_id=1002, first_name="Участник", role=Role.PARTICIPANT, application_status=ApplicationStatus.APPROVED)
            leader = User(id=3, telegram_id=1003, first_name="Лидер", role=Role.LEADER, application_status=ApplicationStatus.APPROVED)
            session.add_all([admin, member, leader])
            await session.flush()

            ev = Event(
                id=10,
                title="Форум ЭРА",
                description="Описание",
                event_date=date.today(),
                event_time=time(18, 0),
                location="Ереван",
                format="offline",
                created_by=admin.id,
                status=EventStatus.COMPLETED,
            )
            session.add(ev)
            await session.flush()
            session.add_all([
                EventRegistration(event_id=ev.id, user_id=member.id, status=RegistrationStatus.ATTENDED),
                EventRegistration(event_id=ev.id, user_id=leader.id, status=RegistrationStatus.CANCELLED),
            ])
            task = Task(
                id=20,
                title="Поручение лидерам",
                description="Описание",
                creator_id=admin.id,
                assignee_id=leader.id,
                deadline=datetime.now(timezone.utc) + timedelta(days=1),
                status=TaskStatus.COMPLETED,
            )
            session.add(task)
            await session.flush()
            session.add(TaskDelivery(task_id=task.id, chat_key="leaders", chat_id=-100777, status="sent"))
            session.add(TaskParticipant(task_id=task.id, user_id=leader.id, status="joined"))
            session.add(TaskSubmission(task_id=task.id, user_id=leader.id, text="Готово", status="approved"))
            session.add(Broadcast(title="Тест", text="Привет", audience_type="all", author_id=admin.id, status="sent", audience_filter_json={"recipient_ids": [2, 3]}))
            await session.flush()
            session.add_all([
                NotificationDelivery(delivery_key="admin-campaign:1:user:2", chat_id=1002, notification_type="admin_broadcast", status="sent", payload_hash="a"),
                NotificationDelivery(delivery_key="admin-campaign:1:user:3", chat_id=1003, notification_type="admin_broadcast", status="failed", payload_hash="b"),
            ])
            await session.commit()
            self.admin, self.member = admin, member

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()

    def _client(self, viewer: User) -> TestClient:
        app = FastAPI()
        app.include_router(api_router)

        async def _session_override():
            async with self.sessions() as session:
                yield session

        async def _user_override(session=Depends(get_session)):
            return await session.get(User, viewer.id)

        app.dependency_overrides[get_current_user] = _user_override
        app.dependency_overrides[get_session] = _session_override
        app.dependency_overrides[get_settings] = lambda: self.settings
        return TestClient(app)

    def test_enriched_analytics_blocks_and_drilldowns(self) -> None:
        # Non-admin denied
        self.assertEqual(self._client(self.member).get("/api/v1/admin/analytics/blocks").status_code, 403)

        client = self._client(self.admin)
        res = client.get("/api/v1/admin/analytics/blocks", params={"period": "7d"})
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["period"]["kind"], "7d")
        self.assertEqual(body["period"]["timezone"], "Asia/Yerevan")
        self.assertGreaterEqual(body["community"]["confirmed_joins"], 1)
        self.assertEqual(body["events"]["confirmed_attendances"], 1)
        self.assertEqual(body["events"]["attendance_rate"]["numerator"], 1)
        self.assertEqual(body["events"]["attendance_rate"]["denominator"], 1)
        self.assertEqual(body["tasks_leaders"]["issued"], 1)
        self.assertEqual(body["tasks_leaders"]["leaders_active_count"], 1)
        self.assertEqual(body["tasks_leaders"]["on_time"], 1)
        self.assertEqual(body["broadcasts"]["campaigns_count"], 1)

        for block in ("community", "events", "tasks_leaders", "broadcasts"):
            drill = client.get(f"/api/v1/admin/analytics/blocks/{block}/items", params={"period": "30d"})
            self.assertEqual(drill.status_code, 200)
            self.assertIsInstance(drill.json()["items"], list)

    async def test_live_event_attendance_counts_without_inventing_rate(self) -> None:
        """Attended on a non-completed event must raise «Посещения», not hide behind 0."""
        async with self.sessions() as session:
            live = Event(
                id=11,
                title="Живой митап",
                description="Описание",
                event_date=date.today(),
                event_time=time(19, 0),
                location="Ереван",
                format="offline",
                created_by=self.admin.id,
                status=EventStatus.PUBLISHED,
            )
            session.add(live)
            await session.flush()
            session.add(
                EventRegistration(
                    event_id=live.id,
                    user_id=self.member.id,
                    status=RegistrationStatus.ATTENDED,
                )
            )
            await session.commit()

        body = self._client(self.admin).get("/api/v1/admin/analytics/blocks", params={"period": "7d"}).json()
        # Completed fixture (id=10) + live attended → 2 confirmed attendances.
        self.assertEqual(body["events"]["confirmed_attendances"], 2)
        # Rate still uses only completed events (1/1), never invents a percent from the live event.
        self.assertEqual(body["events"]["attendance_rate"]["status"], "ok")
        self.assertEqual(body["events"]["attendance_rate"]["numerator"], 1)
        self.assertEqual(body["events"]["attendance_rate"]["denominator"], 1)
        live_row = next(ev for ev in body["events"]["events"] if ev["event_id"] == 11)
        self.assertEqual(live_row["attendance_rate"]["status"], "incomplete_period")
        self.assertIsNone(live_row["attendance_rate"]["percent"])

    def test_empty_period_ratios_are_no_data_not_zero_percent(self) -> None:
        from app.api.v1.admin_analytics_enriched import _ratio

        empty = _ratio(0, 0)
        self.assertEqual(empty["status"], "no_data")
        self.assertIsNone(empty["percent"])
        ok = _ratio(1, 4)
        self.assertEqual(ok["status"], "ok")
        self.assertEqual(ok["percent"], 25.0)

    def test_miniapp_editor_draft_preview_publish_and_url_guard(self) -> None:
        self.assertEqual(self._client(self.member).get("/api/v1/admin/miniapp-editor").status_code, 403)
        client = self._client(self.admin)

        state = client.get("/api/v1/admin/miniapp-editor")
        self.assertEqual(state.status_code, 200)
        screens = state.json()["published"]
        self.assertGreaterEqual(len(screens), 8)
        self.assertFalse(state.json()["has_unpublished_changes"])

        # Reject javascript: URL
        bad = client.put(
            "/api/v1/admin/miniapp-editor/draft",
            json={
                "screen_key": "orbit",
                "blocks": [{"id": "orbit_hero", "title": "X", "cta_link": "javascript:alert(1)", "visible": True, "order": 1}],
            },
        )
        self.assertEqual(bad.status_code, 422)

        # Save draft -> still unpublished -> publish -> participant sees published config
        saved = client.put(
            "/api/v1/admin/miniapp-editor/draft",
            json={
                "screen_key": "orbit",
                "blocks": [{"id": "orbit_hero", "title": "Орбита ЭРА 2.0", "subtitle": "Новое описание", "cta_link": "#/events", "visible": True, "order": 1}],
            },
        )
        self.assertEqual(saved.status_code, 200)
        self.assertTrue(saved.json()["has_unpublished_changes"])

        before_pub = self._client(self.member).get("/api/v1/miniapp-config").json()
        orbit_before = next(s for s in before_pub["screens"] if s["key"] == "orbit")
        self.assertNotEqual(orbit_before["blocks"][0]["title"], "Орбита ЭРА 2.0")

        pub = client.post("/api/v1/admin/miniapp-editor/publish")
        self.assertEqual(pub.status_code, 200)
        self.assertFalse(pub.json()["has_unpublished_changes"])

        after_pub = self._client(self.member).get("/api/v1/miniapp-config").json()
        orbit_after = next(s for s in after_pub["screens"] if s["key"] == "orbit")
        self.assertEqual(orbit_after["blocks"][0]["title"], "Орбита ЭРА 2.0")

    def test_broadcast_draft_and_history(self) -> None:
        client = self._client(self.admin)
        self.assertIsNone(client.get("/api/v1/admin/broadcast/draft").json()["draft"])
        put_res = client.put(
            "/api/v1/admin/broadcast/draft",
            json={"mode": "personal", "audience": "all", "text": "Черновик анонса"},
        )
        self.assertEqual(put_res.status_code, 200)
        self.assertEqual(client.get("/api/v1/admin/broadcast/draft").json()["draft"]["text"], "Черновик анонса")

        hist = client.get("/api/v1/admin/broadcast/history")
        self.assertEqual(hist.status_code, 200)
        self.assertEqual(len(hist.json()), 1)
        self.assertEqual(hist.json()[0]["title"], "Тест")
        self.assertEqual(
            (hist.json()[0]["audience_count"], hist.json()[0]["sent"], hist.json()[0]["errors"]), (2, 1, 1)
        )

    def test_published_config_flags_customized_blocks_for_participants(self) -> None:
        client = self._client(self.admin)
        member = self._client(self.member)
        base = member.get("/api/v1/miniapp-config").json()["screens"]
        self.assertFalse(any(b["customized"] for s in base for b in s["blocks"]))
        client.put(
            "/api/v1/admin/miniapp-editor/draft",
            json={"screen_key": "tasks", "blocks": [{"id": "tasks_intro", "title": "Новое", "visible": True, "order": 1}]},
        )
        client.post("/api/v1/admin/miniapp-editor/publish")
        tasks = next(s for s in member.get("/api/v1/miniapp-config").json()["screens"] if s["key"] == "tasks")
        self.assertTrue(tasks["blocks"][0]["customized"])
        self.assertEqual(tasks["blocks"][0]["title"], "Новое")
