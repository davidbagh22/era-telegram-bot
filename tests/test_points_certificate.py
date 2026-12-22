from __future__ import annotations

import unittest

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.database.certificate_models  # noqa: F401 - registers the table
from app.database.base import Base
from app.database.certificate_models import CertificateIssue
from app.database.models import AppSetting, User
from app.services.certificate_pdf_service import build_certificate_pdf
from app.services.points_service import add_points
from app.utils.constants import ApplicationStatus


class PointsCertificateTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False)

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()

    async def test_crossing_1000_issues_one_certificate_once(self) -> None:
        async with self.factory() as session:
            user = User(telegram_id=7, first_name="Анна", last_name="Ли",
                        application_status=ApplicationStatus.APPROVED, is_blocked=False, is_archived=False)
            session.add(user)
            await session.flush()

            await add_points(session, user_id=user.id, points=900, reason="Задача", approved_by=None)
            self.assertEqual((await session.scalars(select(CertificateIssue))).all(), [])

            await add_points(session, user_id=user.id, points=150, reason="Событие", approved_by=None)
            await add_points(session, user_id=user.id, points=500, reason="Ещё", approved_by=None)
            issues = (await session.scalars(select(CertificateIssue))).all()
            self.assertEqual(len(issues), 1)
            self.assertIsNone(issues[0].event_id)
            self.assertEqual(issues[0].snapshot["full_name"], "Анна Ли")
            queued = (await session.scalars(select(AppSetting.key))).all()
            self.assertEqual(queued, [f"event-certificate:pending:{issues[0].id}"])
            pdf = build_certificate_pdf(issues[0].snapshot, number=issues[0].document_number,
                                        issued_at=issues[0].issued_at)
            self.assertTrue(pdf.startswith(b"%PDF"))

    async def test_unapproved_person_gets_no_certificate(self) -> None:
        async with self.factory() as session:
            user = User(telegram_id=8, first_name="Гость", application_status=ApplicationStatus.PENDING,
                        is_blocked=False, is_archived=False)
            session.add(user)
            await session.flush()
            await add_points(session, user_id=user.id, points=1200, reason="Тест", approved_by=None)
            self.assertEqual((await session.scalars(select(CertificateIssue))).all(), [])


class PointsCertificateBackfillTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False)

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()

    async def test_backfill_issues_once_to_people_already_over_1000(self) -> None:
        from app.database.models import PointTransaction
        from app.services.certificate_service import backfill_points_certificates

        async with self.factory() as session:
            rich = User(telegram_id=21, first_name="Ann", application_status=ApplicationStatus.APPROVED,
                        is_blocked=False, is_archived=False)
            poor = User(telegram_id=22, first_name="Bo", application_status=ApplicationStatus.APPROVED,
                        is_blocked=False, is_archived=False)
            session.add_all([rich, poor])
            await session.flush()
            # Ledger rows written before the feature existed (no hook ran).
            session.add_all([PointTransaction(user_id=rich.id, points=1200, reason="old", category="other"),
                             PointTransaction(user_id=poor.id, points=300, reason="old", category="other")])
            await session.commit()

        self.assertEqual(await backfill_points_certificates(self.factory), 1)
        self.assertEqual(await backfill_points_certificates(self.factory), 0)
        async with self.factory() as session:
            issues = (await session.scalars(select(CertificateIssue))).all()
            self.assertEqual([issue.user_id for issue in issues], [rich.id])
