from __future__ import annotations

import unittest
from pathlib import Path
from datetime import date, datetime, time, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user, get_session, get_settings
from app.api.v1.router import api_router
from app.config import Settings
from app.database.base import Base
from app.database.models import Event, EventRegistration, User
from app.services.admin_dashboard_service import dashboard_metrics
from app.utils.constants import ApplicationStatus, RegistrationStatus, Role


def _user(telegram_id: int, **overrides) -> User:
    defaults = dict(
        telegram_id=telegram_id,
        first_name=f"User{telegram_id}",
        last_name=None,
        phone="+10000000000",
        city="City",
        education_work="Work",
        occupation="Occupation",
        motivation="Motivation",
        available_time="Evenings",
        desired_path="participant",
        personal_data_consent=True,
        is_channel_subscribed=True,
        application_status=ApplicationStatus.APPROVED,
    )
    defaults.update(overrides)
    return User(**defaults)


class AdminHomeShortMenuBackendTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine(
            "sqlite+aiosqlite:///:memory:", poolclass=StaticPool, connect_args={"check_same_thread": False}
        )
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False)

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()

    async def test_pending_count_counts_pending_and_needs_info_but_not_archived(self) -> None:
        async with self.factory() as session:
            session.add_all([
                _user(1, application_status=ApplicationStatus.PENDING),
                _user(2, application_status=ApplicationStatus.NEEDS_INFO),
                _user(3, application_status=ApplicationStatus.PENDING, is_archived=True),
                _user(4, application_status=ApplicationStatus.APPROVED),
            ])
            await session.flush()
            metrics = await dashboard_metrics(session)
            self.assertEqual(metrics.values["users_pending"], 2)

    async def _seed_registrations(self):
        now = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
        async with self.factory() as session:
            organizer = _user(10, role=Role.ADMIN)
            session.add(organizer)
            await session.flush()
            events = [
                Event(title=title, description="d", event_date=date(2026, 12, 1), event_time=time(18, 0),
                      location="Ереван", format="offline", status="published", created_by=organizer.id)
                for title in ("Встреча А", "Встреча Б")
            ]
            people = [_user(20 + i, first_name=name) for i, name in enumerate(["Анна", "Борис", "Вера", "Глеб"])]
            session.add_all(events + people)
            await session.flush()
            rows = [
                (events[0], people[0], RegistrationStatus.REGISTERED, 0, None),
                (events[1], people[1], RegistrationStatus.REGISTERED, 1, None),
                (events[0], people[2], RegistrationStatus.CANCELLED, 3, None),
                (events[1], people[3], RegistrationStatus.WAITLIST, 2, {"full_name": "Глеб Петров"}),
            ]
            for event, person, status, minutes, signup in rows:
                registration = EventRegistration(
                    event_id=event.id, user_id=person.id, status=str(status), signup=signup,
                    created_at=now + timedelta(minutes=minutes),
                )
                session.add(registration)
            await session.commit()

    def _client(self, user) -> TestClient:
        app = FastAPI()
        app.include_router(api_router)

        async def _session():
            async with self.factory() as session:
                yield session

        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_session] = _session
        app.dependency_overrides[get_settings] = lambda: Settings(bot_token="1234567890:test-token")
        return TestClient(app)

    async def test_latest_registrations_newest_first_skip_cancelled(self) -> None:
        await self._seed_registrations()
        admin = _user(555, role=Role.ADMIN)
        admin.permission_grants = []
        client = await self._in_thread(lambda: self._client(admin).get("/api/v1/admin/events/recent-registrations"))
        self.assertEqual(client.status_code, 200)
        body = client.json()
        self.assertEqual([row["participant_name"] for row in body], ["Глеб Петров", "Борис", "Анна"])
        self.assertEqual([row["event_title"] for row in body], ["Встреча Б", "Встреча Б", "Встреча А"])
        self.assertEqual(body[0]["status"], "waitlist")
        self.assertTrue(body[0]["registered_at"].startswith("2026-11-20T12:02"))

    async def test_latest_registrations_limit_and_admin_only(self) -> None:
        await self._seed_registrations()
        admin = _user(555, role=Role.ADMIN)
        admin.permission_grants = []
        limited = await self._in_thread(lambda: self._client(admin).get("/api/v1/admin/events/recent-registrations?limit=1"))
        self.assertEqual(len(limited.json()), 1)
        participant = _user(777, role=Role.PARTICIPANT)
        participant.permission_grants = []
        denied = await self._in_thread(lambda: self._client(participant).get("/api/v1/admin/events/recent-registrations"))
        self.assertEqual(denied.status_code, 403)

    @staticmethod
    async def _in_thread(fn):
        import asyncio

        return await asyncio.to_thread(fn)


if __name__ == "__main__":
    unittest.main()


FRONTEND = Path(__file__).resolve().parents[1] / "frontend" / "src"


class AdminHomeContractTests(unittest.TestCase):
    """Source-level contract for the four-section Mini App admin."""

    def setUp(self) -> None:
        admin_dir = FRONTEND / "screens" / "admin"
        self.home = (admin_dir / "AdminAnalyticsHome.tsx").read_text(encoding="utf-8")
        self.attention = (admin_dir / "AdminAttentionCard.tsx").read_text(encoding="utf-8")
        self.people = (admin_dir / "AdminPeopleHub.tsx").read_text(encoding="utf-8")
        self.all_tools = (admin_dir / "AdminAllToolsScreen.tsx").read_text(encoding="utf-8")
        self.admin = (FRONTEND / "screens" / "AdminScreen.tsx").read_text(encoding="utf-8")
        self.events = (admin_dir / "AdminEventsScreen.tsx").read_text(encoding="utf-8")
        self.recent = (admin_dir / "AdminRecentRegistrations.tsx").read_text(encoding="utf-8")

    def test_analytics_start_page_leads_with_attention_then_summary(self) -> None:
        attention = self.home.index("<AdminAttentionCard")
        summary = self.home.index('data-testid="admin-analytics-summary"')
        hub = self.home.index("<AdminAnalyticsHubScreen")
        self.assertLess(attention, summary)
        self.assertLess(summary, hub)
        self.assertIn('aria-label="Нужно внимание"', self.attention)
        self.assertIn("Срочных решений нет", self.attention)
        self.assertEqual(self.home.count('title="Все инструменты"'), 1)
        self.assertIn('tab: "analytics"', self.admin)

    def test_people_hub_carries_pending_badge_and_task_entry(self) -> None:
        self.assertIn("badge={item.key === \"applications\" ? pendingApplications : null}", self.people)
        self.assertIn("metrics.users_pending", self.admin)
        team = (FRONTEND / "screens" / "admin" / "AdminTeamHub.tsx").read_text(encoding="utf-8")
        self.assertIn("Дать задачу", team)
        self.assertIn("Поручение лидеру", team)
        self.assertIn("Задание участнику", team)
        self.assertNotIn("Дать задачу", self.people)
        self.assertIn('openTool("tasks-leaders", { openCreate: true })', self.admin)
        self.assertIn('openTool("tasks-create", { openCreate: true })', self.admin)

    def test_all_tools_keeps_every_previous_tool(self) -> None:
        for key in (
            "participants", "applications", "verification", "development", "data-rights",
            "tasks-leaders", "tasks-create", "tasks-review", "tasks-missions", "leaders-chat",
            "appoint-leader", "offices", "team-structure", "team-goals", "team-contacts",
            "projects", "offers", "events-create", "events-operations", "events-moderation",
            "events-activities", "attendance-proofs", "career", "broadcast-compose", "broadcast-history",
            "comms-chats", "comms-greetings", "comms-channel", "comms-autocontent", "surveys", "miniapp-editor",
        ):
            self.assertIn(f'key: "{key}"', self.all_tools, key)

    def test_events_hub_links_create_operations_and_latest_registrations(self) -> None:
        self.assertIn("Последние записи", self.recent)
        self.assertIn("fetchRecentRegistrations", self.recent)
        self.assertIn("formatYerevanDateTime", self.recent)
        self.assertIn("<AdminRecentRegistrations", self.events)
        self.assertIn("Создать мероприятие", self.events)
        self.assertIn('"events-create": "create"', self.admin)
        self.assertIn('"events-operations": "operations"', self.admin)
        # List-first hub: default operations list + Создать / Ещё (moderation under Ещё).
        self.assertIn('initialSection ?? "operations"', self.events)
        self.assertIn("＋ Создать", self.events)
        self.assertLess(self.events.index('setSection("create")'), self.events.index('setSection("more")'))
        self.assertIn("На согласовании", self.events)
        self.assertIn('setSection("moderation")', self.events)

    def test_bot_admin_deep_links_keep_landing_on_the_same_function(self) -> None:
        for section in (
            "applications", "team-tasks", "offices", "appoint-leader", "people", "tasks",
            "create-task", "events", "create-event", "broadcast", "decisions",
        ):
            self.assertIn(f'"{section}"', self.admin, section)
        self.assertIn('section === "events") return { ...base, tab: "events" }', self.admin)
        self.assertIn('section === "broadcast") return { ...base, tab: "broadcasts", broadcastsView: "compose" }', self.admin)
