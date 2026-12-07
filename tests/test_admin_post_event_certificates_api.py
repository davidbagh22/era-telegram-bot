"""Mini App API for event-card certificate issuance (no mass-send)."""
from __future__ import annotations

from datetime import date, time, timedelta
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.database  # noqa: F401
from app.api.deps import get_current_user, get_session, get_settings
from app.api.v1 import admin_post_event_certificates
from app.config import Settings
from app.database.base import Base
from app.database.models import Event, EventRegistration, User
from app.services import post_event_certificate_service as pec_service
from app.utils.constants import ApplicationStatus, EventStatus, RegistrationStatus, Role


class AdminPostEventCertificatesApiTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.factory = async_sessionmaker(engine, expire_on_commit=False)

        today = date.today()
        past_day = today - timedelta(days=2)
        future_day = today + timedelta(days=3)

        async with self.factory() as session:
            admin = User(
                telegram_id=9001,
                first_name="Админ",
                application_status=ApplicationStatus.APPROVED,
                role=Role.ADMIN,
            )
            outsider = User(
                telegram_id=9003,
                first_name="Чужой",
                application_status=ApplicationStatus.APPROVED,
                role=Role.PARTICIPANT,
            )
            ann = User(
                telegram_id=9101,
                first_name="Анна",
                last_name="Был",
                application_status=ApplicationStatus.APPROVED,
            )
            boris = User(
                telegram_id=9102,
                first_name="Борис",
                last_name="Записан",
                application_status=ApplicationStatus.APPROVED,
            )
            session.add_all([admin, outsider, ann, boris])
            await session.flush()
            event = Event(
                title="Форум лидеров",
                description="Тест",
                event_date=past_day,
                event_time=time(10),
                location="Ереван",
                format="offline",
                created_by=admin.id,
                responsible_id=admin.id,
                status=EventStatus.PUBLISHED,
            )
            upcoming = Event(
                title="Вечерняя встреча",
                description="Тест",
                event_date=future_day,
                event_time=time(18),
                location="Ереван",
                format="offline",
                created_by=admin.id,
                responsible_id=admin.id,
                status=EventStatus.PUBLISHED,
            )
            session.add_all([event, upcoming])
            await session.flush()
            session.add_all(
                [
                    EventRegistration(event_id=event.id, user_id=ann.id, status=RegistrationStatus.ATTENDED),
                    EventRegistration(event_id=event.id, user_id=boris.id, status=RegistrationStatus.REGISTERED),
                    EventRegistration(event_id=upcoming.id, user_id=ann.id, status=RegistrationStatus.REGISTERED),
                ]
            )
            await session.commit()
            self.admin_id = admin.id
            self.outsider_id = outsider.id
            self.ann_id = ann.id
            self.boris_id = boris.id
            self.event_id = event.id
            self.upcoming_id = upcoming.id

        self.settings = Settings(
            bot_token="0000000000:TEST",
            timezone="Asia/Yerevan",
            era_chair_user_id=self.admin_id,
        )

        async def session_override():
            async with self.factory() as session:
                yield session
                await session.commit()

        self.actor_id = self.admin_id

        async def user_override(session=Depends(get_session)):
            return await session.get(User, self.actor_id)

        app = FastAPI()
        app.include_router(admin_post_event_certificates.router, prefix="/api/v1")
        app.dependency_overrides[get_session] = session_override
        app.dependency_overrides[get_current_user] = user_override
        app.dependency_overrides[get_settings] = lambda: self.settings
        self.client = await self.enterAsyncContext(
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        )

    async def test_event_card_opens_review_without_bot_dead_end(self):
        path = f"/api/v1/admin/events/{self.event_id}/post-event-certificates"
        response = await self.client.get(path)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertTrue(body["ready"])
        self.assertEqual(body["event_title"], "Форум лидеров")
        self.assertIn("Отметьте", body["helper"])
        names = {row["name"] for row in body["candidates"]}
        self.assertIn("Анна Был", names)
        self.assertIn("Борис Записан", names)
        attended = next(row for row in body["candidates"] if row["user_id"] == self.ann_id)
        self.assertTrue(attended["attended"])
        self.assertTrue(attended["selected"])

    async def test_upcoming_event_is_not_ready(self):
        response = await self.client.get(
            f"/api/v1/admin/events/{self.upcoming_id}/post-event-certificates"
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertFalse(body["ready"])
        self.assertIn("не закончилось", body["reason"])

    async def test_outsider_forbidden(self):
        self.actor_id = self.outsider_id
        response = await self.client.get(
            f"/api/v1/admin/events/{self.event_id}/post-event-certificates"
        )
        self.assertEqual(response.status_code, 403)

    async def test_selection_and_confirm_issue_without_mass_tool(self):
        path = f"/api/v1/admin/events/{self.event_id}/post-event-certificates"
        opened = await self.client.get(path)
        self.assertEqual(opened.status_code, 200, opened.text)

        toggled = await self.client.post(f"{path}/selection", json={"mode": "none"})
        self.assertEqual(toggled.status_code, 200, toggled.text)
        self.assertEqual(toggled.json()["selected_count"], 0)

        only_ann = await self.client.post(
            f"{path}/selection",
            json={"mode": "toggle", "user_id": self.ann_id},
        )
        self.assertEqual(only_ann.status_code, 200, only_ann.text)
        self.assertEqual(only_ann.json()["selected_count"], 1)
        rev = only_ann.json()["rev"]

        with patch.object(
            pec_service.certificate_service,
            "issue_post_event_certificate",
            new=AsyncMock(return_value=(SimpleNamespace(id=1, document_number="ERA-1"), True)),
        ) as issue:
            confirmed = await self.client.post(f"{path}/confirm", json={"rev": rev})
        self.assertEqual(confirmed.status_code, 200, confirmed.text)
        body = confirmed.json()
        self.assertEqual(body["issued"], ["Анна Был"])
        self.assertEqual(body["already"], [])
        self.assertEqual(issue.await_count, 1)

        delivery = await self.client.get(f"{path}/delivery")
        self.assertEqual(delivery.status_code, 200, delivery.text)
        self.assertIn("sent", delivery.json())
