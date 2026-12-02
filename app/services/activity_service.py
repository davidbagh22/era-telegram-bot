from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.event_experience import EventExperience
from app.database.models import (
    Event,
    EventRegistration,
    PointTransaction,
    PortfolioItem,
    Task,
    User,
    UserDepartment,
    UserDirection,
)
from app.services import task_service
from app.services.event_registration_service import ACTIVE_REGISTRATION_STATUSES
from app.services.event_service import EVENT_TIMEZONE, PUBLIC_EVENT_STATUSES, event_local_today
from app.utils.constants import EventStatus, RegistrationStatus, TaskStatus

EventScope = Literal["all", "for_me", "mine", "past"]
# DELTA ToR §8: restores "Для тебя" (deterministic recommendation, not AI
# ranking) and "Командные" (TEAM/SOLO_OR_TEAM claim-mode tasks) alongside
# the 4 scopes that already existed.
TaskScope = Literal["available", "for_you", "team", "mine", "review", "completed"]

# "for_me" is intentionally an alias of "all" for now: Event.access_type
# exists on the model but no audience-targeting rule reads it anywhere in
# the bot today. Personalizing this tab is real future work, not something
# to fake here — see docs/ERA_PLATFORM_PROGRESS.md.


def _same_geo_dictation(event: Event) -> bool:
    """Narrowly identify duplicate advertisements of the SAME partner session.

    Never generalize this to matching event titles or recurring sessions.
    """
    return (event.event_date == date(2026, 11, 22)
            and "географический диктант" in (event.title or "").casefold()
            and (event.event_time.hour, event.event_time.minute) == (12, 0))


def collapse_duplicate_geo_dictation(
    rows: list[tuple[Event, EventRegistration | None]],
) -> list[tuple[Event, EventRegistration | None]]:
    """Hide duplicate 22 Nov cards only; preserve registrations and database.

    Favor an event the *current user* registered for; otherwise the official
    marker. No rows are deleted, no associations are transferred.
    """
    matches = [(idx, row) for idx, row in enumerate(rows) if _same_geo_dictation(row[0])]
    if len(matches) < 2:
        return rows
    preferred_idx, _ = max(matches, key=lambda pair: (
        bool(pair[1][1] and pair[1][1].status not in (
            RegistrationStatus.CANCELLED, RegistrationStatus.NOT_COMING)),
        pair[1][0].additional_info == "geo-dictation-2026-russian-house",
        -pair[1][0].id,
    ))
    return [row for idx, row in enumerate(rows)
            if not (_same_geo_dictation(row[0]) and idx != preferred_idx)]


async def list_events(
    session: AsyncSession, user: User, scope: EventScope
) -> list[tuple[Event, EventRegistration | None]]:
    if scope in ("all", "for_me"):
        public_events = list(
            (
                await session.scalars(
                    select(Event)
                    .outerjoin(EventExperience, EventExperience.event_id == Event.id)
                    .where(
                        Event.status.in_(PUBLIC_EVENT_STATUSES),
                        Event.event_date >= event_local_today(),
                        or_(EventExperience.event_id.is_(None), EventExperience.show_in_public_listing.is_(True)),
                    )
                    .order_by(Event.event_date, Event.event_time)
                )
            ).all()
        )
        # Completed events stay actionable only while attendance is still open:
        # REGISTERED/WILL_COME within a short post-event window. Attended rows
        # and older leftovers belong in history / past, not the active feed.
        # Keep only *recent* completed events (14 days) so months-old programs
        # (e.g. «Проектный акселератор») stay under «Прошедшие».
        attendance_open_statuses = (
            RegistrationStatus.REGISTERED,
            RegistrationStatus.WILL_COME,
        )
        # Organizer self-service attendance window is 7 days after the event.
        attendance_horizon = event_local_today() - timedelta(days=7)
        registered_completed = list((await session.scalars(
            select(Event)
            .join(EventRegistration, EventRegistration.event_id == Event.id)
            .outerjoin(EventExperience, EventExperience.event_id == Event.id)
            .where(
                EventRegistration.user_id == user.id,
                EventRegistration.status.in_(attendance_open_statuses),
                Event.status.in_((EventStatus.COMPLETED, EventStatus.REPORT_SUBMITTED)),
                Event.event_date >= attendance_horizon,
                # Completed registrations stay available in "mine"/"past",
                # but a hidden event must not leak into the general Afisha
                # through this legacy completion exception.
                or_(EventExperience.event_id.is_(None), EventExperience.show_in_public_listing.is_(True)),
            )
        )).all())
        events_by_id = {event.id: event for event in [*public_events, *registered_completed]}
        events = sorted(events_by_id.values(), key=lambda item: (item.event_date, item.event_time))
        registrations = (
            await session.scalars(
                select(EventRegistration).where(
                    EventRegistration.user_id == user.id,
                    EventRegistration.event_id.in_([event.id for event in events] or [-1]),
                )
            )
        ).all()
        reg_by_event = {registration.event_id: registration for registration in registrations}
        return collapse_duplicate_geo_dictation([(event, reg_by_event.get(event.id)) for event in events])

    if scope == "mine":
        # Waitlist is an active personal seat claim: users must see and cancel it
        # under «Мои мероприятия», not only from the open afisha card.
        mine_registration_statuses = ACTIVE_REGISTRATION_STATUSES | {
            RegistrationStatus.WAITLIST,
        }
        rows = (
            await session.execute(
                select(Event, EventRegistration)
                .join(EventRegistration, EventRegistration.event_id == Event.id)
                .where(
                    EventRegistration.user_id == user.id,
                    EventRegistration.status.in_(mine_registration_statuses),
                    # A previously registered event may be returned to draft/review.
                    # Keep unpublished moderation content out of participant tabs.
                    Event.status.not_in((EventStatus.DRAFT, EventStatus.PENDING_APPROVAL, EventStatus.CANCELLED)),
                )
                .order_by(Event.event_date, Event.event_time)
            )
        ).all()
        return [(event, registration) for event, registration in rows]

    rows = (
        await session.execute(
            select(Event, EventRegistration)
            .join(EventRegistration, EventRegistration.event_id == Event.id)
            .where(
                EventRegistration.user_id == user.id,
                Event.status.not_in((EventStatus.DRAFT, EventStatus.PENDING_APPROVAL)),
                or_(
                    Event.event_date < event_local_today(),
                    Event.status.in_((EventStatus.COMPLETED, EventStatus.REPORT_SUBMITTED, EventStatus.CANCELLED)),
                ),
            )
            .order_by(Event.event_date.desc(), Event.event_time.desc())
        )
    ).all()
    return [(event, registration) for event, registration in rows]


async def _user_department_and_direction_ids(
    session: AsyncSession, user: User
) -> tuple[set[int], set[int]]:
    department_ids = set(
        (
            await session.scalars(
                select(UserDepartment.department_id).where(UserDepartment.user_id == user.id)
            )
        ).all()
    )
    direction_ids = set(
        (
            await session.scalars(
                select(UserDirection.direction_id).where(UserDirection.user_id == user.id)
            )
        ).all()
    )
    return department_ids, direction_ids


async def _for_you_tasks(
    session: AsyncSession, user: User, available: list[Task], *, limit: int = 12
) -> list[Task]:
    """Deterministic rules per DELTA ToR §9 (no AI ranking): prioritize a
    task that matches the participant's own department/direction, then
    break ties by nearest deadline (matches the "дедлайн" signal the ToR
    lists) -- the same shape as opportunity_service.recommended_offers's
    eligibility-first, deadline-second ordering, adapted for tasks."""
    department_ids, direction_ids = await _user_department_and_direction_ids(session, user)

    def score(task: Task) -> tuple[int, object]:
        matches = 0
        if task.direction_id is not None and task.direction_id in direction_ids:
            matches += 2
        if task.department_id is not None and task.department_id in department_ids:
            matches += 1
        return (-matches, task.deadline.isoformat() if task.deadline else "9999")

    return sorted(available, key=score)[:limit]


def _claim_mode(task: Task) -> str | None:
    reward = getattr(task, "reward_json", None) or {}
    return (reward.get("community_mission") or {}).get("claim_mode")


async def list_tasks(session: AsyncSession, user: User, scope: TaskScope) -> list[Task]:
    all_tasks = await task_service.list_for_user(session, user)
    joined_ids = await task_service.joined_task_ids(session, user, all_tasks)
    completed_ids = await task_service.completed_task_ids(session, user, all_tasks)
    participated_ids = joined_ids | completed_ids

    if scope == "available":
        return [
            task for task in all_tasks if task_service.is_open_public_task(task, participated_ids, user)
        ]
    if scope == "for_you":
        available = [
            task for task in all_tasks if task_service.is_open_public_task(task, participated_ids, user)
        ]
        return await _for_you_tasks(session, user, available)
    if scope == "team":
        available = [
            task for task in all_tasks if task_service.is_open_public_task(task, participated_ids, user)
        ]
        return [task for task in available if _claim_mode(task) in ("TEAM", "SOLO_OR_TEAM")]
    if scope == "mine":
        return [
            task
            for task in all_tasks
            if task.status not in task_service.ARCHIVE_STATUSES
            and task_service.is_joined_or_assigned(task, joined_ids, user)
        ]
    if scope == "review":
        return [
            task
            for task in all_tasks
            if task.status == TaskStatus.REVIEW
            and task_service.is_joined_or_assigned(task, joined_ids, user)
        ]
    return [
        task
        for task in all_tasks
        if (
            task.id in completed_ids
            or (
                task.status == TaskStatus.COMPLETED
                and task_service.is_joined_or_assigned(task, joined_ids, user)
            )
        )
    ]


@dataclass(frozen=True)
class CalendarItem:
    kind: str
    id: int
    title: str
    date: str
    time: str | None


async def calendar_items(
    session: AsyncSession, user: User, *, days_ahead: int = 60
) -> list[CalendarItem]:
    horizon = event_local_today() + timedelta(days=days_ahead)
    items: list[CalendarItem] = []

    today = event_local_today()
    event_rows = await list_events(session, user, "mine")
    for event, _ in event_rows:
        # «Сейчас» shows only upcoming involvement — past registrations archive.
        if event.event_date < today or event.event_date > horizon:
            continue
        items.append(
            CalendarItem(
                kind="event",
                id=event.id,
                title=event.title,
                date=event.event_date.isoformat(),
                time=event.event_time.isoformat(timespec="minutes"),
            )
        )

    for task in await list_tasks(session, user, "mine"):
        if task.deadline is None:
            continue
        # Deadlines are UTC instants (naive legacy rows included); compare them on the Yerevan day.
        local_deadline = task_service._utc_deadline(task.deadline).astimezone(EVENT_TIMEZONE)
        deadline_date = local_deadline.date()
        if deadline_date < today or deadline_date > horizon:
            continue
        items.append(
            CalendarItem(
                kind="task",
                id=task.id,
                title=task.title,
                date=deadline_date.isoformat(),
                time=local_deadline.strftime("%H:%M"),
            )
        )

    items.sort(key=lambda item: (item.date, item.time or ""))
    return items


@dataclass(frozen=True)
class HistoryEntry:
    kind: str
    title: str
    date: str
    detail: str


async def history_entries(session: AsyncSession, user: User, limit: int = 50) -> list[HistoryEntry]:
    entries: list[HistoryEntry] = []

    attended_rows = (
        await session.execute(
            select(Event, EventRegistration)
            .join(EventRegistration, EventRegistration.event_id == Event.id)
            .where(
                EventRegistration.user_id == user.id,
                EventRegistration.status == RegistrationStatus.ATTENDED,
                # Moderation can return an attended event to draft/review while
                # retaining registrations. Personal history must not expose
                # its unpublished title or location through that old record.
                Event.status.not_in((EventStatus.DRAFT, EventStatus.PENDING_APPROVAL)),
            )
        )
    ).all()
    for event, _ in attended_rows:
        entries.append(
            HistoryEntry(
                kind="event_attended",
                title=event.title,
                date=event.event_date.isoformat(),
                detail=event.location,
            )
        )

    for task in await list_tasks(session, user, "completed"):
        # Same UTC → Yerevan day rule as calendar_items: a late-night UTC
        # deadline must not land on the previous local day in history.
        if task.deadline is None:
            deadline_date = ""
        else:
            deadline_date = (
                task_service._utc_deadline(task.deadline)
                .astimezone(EVENT_TIMEZONE)
                .date()
                .isoformat()
            )
        entries.append(
            HistoryEntry(
                kind="task_completed",
                title=task.title,
                date=deadline_date,
                detail=f"{task.points} баллов",
            )
        )

    portfolio_items = (
        await session.scalars(
            select(PortfolioItem).where(
                PortfolioItem.user_id == user.id, PortfolioItem.status == "verified"
            )
        )
    ).all()
    for item in portfolio_items:
        entry_date = item.issued_at.isoformat() if item.issued_at else item.created_at.date().isoformat()
        entries.append(
            HistoryEntry(kind="portfolio", title=item.title, date=entry_date, detail=item.item_type)
        )

    points_rows = (
        await session.scalars(
            select(PointTransaction)
            .where(PointTransaction.user_id == user.id)
            .order_by(PointTransaction.created_at.desc())
            .limit(limit)
        )
    ).all()
    for transaction in points_rows:
        sign = "+" if transaction.points >= 0 else ""
        entries.append(
            HistoryEntry(
                kind="points",
                title=transaction.reason,
                date=transaction.created_at.date().isoformat(),
                detail=f"{sign}{transaction.points} баллов",
            )
        )

    entries.sort(key=lambda entry: entry.date, reverse=True)
    return entries[:limit]
