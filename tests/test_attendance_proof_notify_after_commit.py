from __future__ import annotations

import asyncio
from datetime import date, time
from unittest.mock import patch

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.database  # noqa: F401
from app.database.base import Base
from app.database.models import AttendanceProof, Event, EventRegistration, PointTransaction, User
from app.services import attendance_proof_service
from app.utils.constants import ApplicationStatus, EventStatus, RegistrationStatus, Role


async def _run(tmp_path) -> list[tuple[str, int]]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/db.sqlite")
    seen: list[tuple[str, int]] = []
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            admin = User(telegram_id=1, first_name="A", role=Role.ADMIN,
                         application_status=ApplicationStatus.APPROVED)
            member = User(telegram_id=2, first_name="P", role=Role.PARTICIPANT,
                          application_status=ApplicationStatus.APPROVED)
            session.add_all([admin, member])
            await session.flush()
            event = Event(title="E", description="d", event_date=date.today(), event_time=time(18, 0),
                          location="L", format="offline", created_by=admin.id,
                          status=EventStatus.PUBLISHED, points_for_visit=10)
            session.add(event)
            await session.flush()
            session.add(EventRegistration(event_id=event.id, user_id=member.id,
                                          status=RegistrationStatus.REGISTERED))
            proof = AttendanceProof(event_id=event.id, user_id=member.id,
                                    photo_file_id="f", status="pending")
            session.add(proof)
            await session.commit()
            await session.refresh(proof)
            member_id = member.id

            async def fake_send(_bot, chat_id, text, **_kw):
                # A separate connection only sees committed rows.
                async with factory() as other:
                    status = await other.scalar(
                        select(AttendanceProof.status).where(AttendanceProof.id == proof.id))
                    paid = await other.scalar(
                        select(PointTransaction.id).where(PointTransaction.user_id == member_id))
                seen.append((status, 1 if paid else 0))
                return True

            with patch.object(attendance_proof_service, "safe_send", fake_send):
                await attendance_proof_service.approve_proof(
                    session, proof, reviewer=admin, bot=object())
    finally:
        await engine.dispose()
    return seen


def test_participant_is_notified_only_after_commit(tmp_path) -> None:
    seen = asyncio.run(_run(tmp_path))
    assert seen, "participant must be notified"
    assert all(item == ("approved", 1) for item in seen), seen
