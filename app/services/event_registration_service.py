from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Event, EventRegistration, PointTransaction, User
from app.services.activity_scoring_service import score_event_attendance_and_role
from app.utils.constants import EventStatus, RegistrationStatus

# Events an admin can still run operations on after moderation — mirrors
# app/handlers/admin/event_registration_block14.py, which never gated this
# on status at all; excluding draft/pending/cancelled here just skips
# events that plainly have no attendance to manage yet or ever will.
OPERATIONAL_EVENT_STATUSES = (
    EventStatus.APPROVED,
    EventStatus.PUBLISHED,
    EventStatus.REGISTRATION_OPEN,
    EventStatus.REGISTRATION_CLOSED,
    EventStatus.ACTIVE,
    EventStatus.COMPLETED,
    EventStatus.REPORT_SUBMITTED,
)

ACTIVE_REGISTRATION_STATUSES = {
    RegistrationStatus.REGISTERED,
    RegistrationStatus.WILL_COME,
    RegistrationStatus.ATTENDED,
}

CHANGEABLE_EVENT_STATUSES_BLOCKED = {
    EventStatus.COMPLETED,
    EventStatus.CANCELLED,
    EventStatus.REPORT_SUBMITTED,
}


async def registration_count(session: AsyncSession, event_id: int) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(EventRegistration)
            .where(
                EventRegistration.event_id == event_id,
                EventRegistration.status.in_(ACTIVE_REGISTRATION_STATUSES),
            )
        )
        or 0
    )


async def registration_stats(session: AsyncSession, event: Event) -> dict[str, int | str]:
    registered = await registration_count(session, event.id)
    free: int | str
    if event.participant_limit is None:
        free = "без ограничений"
    else:
        free = max(0, event.participant_limit - registered)
    return {"registered": registered, "free": free}


# Only real attendance credit blocks a second visit award. Digital registration
# points, role bonuses and unrelated event ledger rows must not count here —
# otherwise a normal signup silently skips points_for_visit on confirmation.
ATTENDANCE_POINT_SOURCES = frozenset({"event_attendance", "attendance_proof"})


def event_points_lock_statement(*, event_id: int, user_id: int):
    return (
        select(EventRegistration.id)
        .where(
            EventRegistration.event_id == event_id,
            EventRegistration.user_id == user_id,
        )
        .with_for_update()
    )


async def lock_event_points(session: AsyncSession, *, event_id: int, user_id: int) -> None:
    """Serialize visit-point awards for one (event, user) until the transaction ends.

    Code confirmation, bulk attendance and photo-proof approval pay under
    different idempotency keys, so the UNIQUE key alone cannot stop two
    concurrent paths from both paying. Every path already writes this
    participant's registration row, so locking that same row (rather than a
    separate advisory lock) keeps one lock per participant and cannot form a
    row-vs-advisory deadlock: the second path waits, then sees the first
    path's ledger row.
    """
    await session.execute(event_points_lock_statement(event_id=event_id, user_id=user_id))


async def event_points_already_awarded(
    session: AsyncSession, *, event_id: int, user_id: int, lock: bool = False
) -> bool:
    if lock:
        await lock_event_points(session, event_id=event_id, user_id=user_id)
    transaction_id = await session.scalar(
        select(PointTransaction.id).where(
            PointTransaction.related_event_id == event_id,
            PointTransaction.user_id == user_id,
            PointTransaction.points > 0,
            PointTransaction.source_type.in_(ATTENDANCE_POINT_SOURCES),
        )
    )
    return transaction_id is not None


def can_change_registration_plans(registration: EventRegistration, event: Event) -> bool:
    """True if the participant can still tell us their plans changed.

    Shared by the Bot handler and the Mini App API so both enforce the same
    rule — see app/handlers/participant/event_plans_changed.py.
    """
    return (
        registration.status in {RegistrationStatus.REGISTERED, RegistrationStatus.WILL_COME}
        and event.status not in CHANGEABLE_EVENT_STATUSES_BLOCKED
    )


def mark_not_coming(registration: EventRegistration, event: Event) -> bool:
    """Cancel a registration if the rules allow it. Returns whether it changed."""
    if not can_change_registration_plans(registration, event):
        return False
    registration.status = RegistrationStatus.NOT_COMING
    return True


async def list_operational_events(session: AsyncSession) -> list[Event]:
    return list(
        (
            await session.scalars(
                select(Event)
                .where(Event.status.in_(OPERATIONAL_EVENT_STATUSES))
                .order_by(Event.event_date.desc())
            )
        ).all()
    )


async def list_participants(
    session: AsyncSession, event_id: int
) -> list[tuple[EventRegistration, User]]:
    result = await session.execute(
        select(EventRegistration, User)
        .join(User, User.id == EventRegistration.user_id)
        .where(EventRegistration.event_id == event_id)
        .order_by(EventRegistration.created_at, EventRegistration.id)
    )
    return list(result.all())


def set_attendance(registration: EventRegistration, attended: bool) -> None:
    registration.status = RegistrationStatus.ATTENDED if attended else RegistrationStatus.NO_SHOW


async def award_attendance_points(
    session: AsyncSession, event: Event, *, approved_by_id: int | None
) -> list[User]:
    """Awards event.points_for_visit to every ATTENDED registration that
    hasn't already been paid — mirrors
    app/handlers/admin/event_registration_block14.py::award_event_points
    exactly, including its idempotency key, so re-running this (e.g. after
    marking one more person attended) never double-pays anyone. Returns the
    participants newly awarded, so the caller can notify them."""
    rows = await list_participants(session, event.id)
    newly_awarded: list[User] = []
    for registration, participant in rows:
        if registration.status != RegistrationStatus.ATTENDED:
            continue
        if await event_points_already_awarded(
            session, event_id=event.id, user_id=participant.id, lock=True
        ):
            continue
        await score_event_attendance_and_role(
            session, event, registration, participant, approved_by_id=approved_by_id
        )
        newly_awarded.append(participant)
    return newly_awarded


RECENT_REGISTRATION_STATUSES = (
    RegistrationStatus.REGISTERED,
    RegistrationStatus.WILL_COME,
    RegistrationStatus.WAITLIST,
    RegistrationStatus.ATTENDED,
)


@dataclass(frozen=True)
class RecentRegistration:
    registration_id: int
    event_id: int
    event_title: str
    participant_id: int
    participant_name: str
    status: str
    registered_at: datetime | None


def _registrant_name(registration: EventRegistration, user: User) -> str:
    full_name = str((registration.signup or {}).get("full_name") or "").strip()
    if full_name:
        return full_name
    joined = " ".join(part for part in (user.first_name, user.last_name) if part).strip()
    return joined or "Участник"


async def recent_registrations(session: AsyncSession, limit: int = 5) -> list[RecentRegistration]:
    """Newest sign-ups first, across all events. Cancelled and declined
    registrations are skipped, so the first row is the last person who really
    signed up."""
    rows = await session.execute(
        select(EventRegistration, User, Event)
        .join(User, User.id == EventRegistration.user_id)
        .join(Event, Event.id == EventRegistration.event_id)
        .where(EventRegistration.status.in_([str(item) for item in RECENT_REGISTRATION_STATUSES]))
        .order_by(EventRegistration.created_at.desc(), EventRegistration.id.desc())
        .limit(limit)
    )
    return [
        RecentRegistration(
            registration_id=registration.id,
            event_id=event.id,
            event_title=event.title,
            participant_id=user.id,
            participant_name=_registrant_name(registration, user),
            status=str(registration.status),
            registered_at=registration.created_at,
        )
        for registration, user, event in rows.all()
    ]
