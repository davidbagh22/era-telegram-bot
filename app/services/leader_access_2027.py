"""A 2027 leadership seat opens the working space; the end of the seat closes it.

The roster (LeadershipSeat + UserOffice) stays the only source of truth. This module brings the
account in line with it: the «Лидер» role and membership of the department the person runs. Whatever
was given here is remembered per person, so only that is taken back and earlier rights survive.
"""
from __future__ import annotations

import logging
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database.goals_2027_models import LeadershipSeat
from app.database.models import (
    AppSetting, Department, Direction, Office, User, UserDepartment, UserDirection, UserOffice,
)
from app.services import appointments_2027 as appointments
from app.services import office_management_service as offices
from app.services.audit_service import audit
from app.services.goals_2027 import eligible, roster, seat_links
from app.services.goals_2027_plan import POSITIONS, YEREVAN
from app.services.leadership_permission_service import is_assignment_active
from app.utils.constants import Role

logger = logging.getLogger(__name__)

STATE = "leader_access_2027:"
SEAT_DEPARTMENTS = {"projects": "Проектная деятельность", "external": "Внешние связи",
                    "community": "Развитие сообщества"}
SEAT_DIRECTIONS = {
    "press": ("Медиа",),
    "dir_culture": ("Культура", "Культура и искусство"),
    "dir_leadership": ("Лидерство", "Лидерство и развитие"),
    "dir_interactive": ("Интерактив",),
    "dir_social": ("Социальные инициативы",),
    "dir_international": ("Международное направление",),
}


class SeatError(ValueError):
    """The message is shown to the chair as is."""


async def seat_department_ids(session: AsyncSession, positions: list[str]) -> set[int]:
    """Departments run by these seats. A department connected later is picked up by its name."""
    from app.services.department_chats import team_name
    wanted = {team_name(SEAT_DEPARTMENTS[key]) for key in (p.removesuffix("_dep") for p in positions)
              if key in SEAT_DEPARTMENTS}
    if not wanted:
        return set()
    return {did for did, name in await session.execute(select(Department.id, Department.name))
            if team_name(name) in wanted}


async def seat_direction_ids(session: AsyncSession, positions: list[str]) -> set[int]:
    names = [name for p in positions for name in SEAT_DIRECTIONS.get(p, ())]
    return set(await session.scalars(select(Direction.id).where(Direction.name.in_(names)))) if names else set()


async def seat_scopes(session: AsyncSession, user: User, settings, today: date | None = None) -> set[tuple[str, int]]:
    """Where a seat holder may give tasks."""
    if not getattr(settings, "era_chair_user_id", None):
        return set()
    today = today or datetime.now(YEREVAN).date()
    positions = (await roster(session, settings, today)).get(user.id, [])
    result = {("department", did) for did in await seat_department_ids(session, positions)}
    return result | {("direction", did) for did in await seat_direction_ids(session, positions)}


async def release_ended(session: AsyncSession, settings: Settings, today: date) -> int:
    """Clear seats whose appointment is over. Open position tasks go to the chair until a successor comes."""
    released = 0
    for position, appointment_id in (await seat_links(session, settings)).items():
        row = await session.get(UserOffice, appointment_id, populate_existing=True)
        if row is None or (row.is_active and not (row.ends_at and row.ends_at < today)
                           and appointments.within_term(position, row.starts_at, today)):
            continue
        seat = await session.get(LeadershipSeat, position)
        if seat is None:
            seat = LeadershipSeat(position=position)
            session.add(seat)
        seat.appointment_id, seat.chair_id = None, settings.era_chair_user_id
        moved = await appointments.handover(session, position, row.user_id, None, settings.era_chair_user_id)
        await audit(session, actor_id=None, action="goals_2027.seat_released", entity_type="office_assignment",
                    entity_id=row.id, new_value={"position": position, "handed_over": moved})
        released += 1
    return released


async def appoint_person(session: AsyncSession, settings: Settings, position: str, user_id: int, chair: User,
                         today: date) -> dict:
    """One step for a vacant seat: appointment, seat, tasks, welcome, role and rights."""
    if position not in appointments.TERM_POSITIONS:
        raise SeatError("Для этой должности назначение оформляется отдельно.")
    await session.execute(select(User.id).where(User.id == chair.id).with_for_update())
    if user_id == chair.id or not await session.scalar(select(User.id).where(User.id == user_id, *eligible())):
        raise SeatError("Назначить можно только действующего участника ЭРА.")
    await release_ended(session, settings, today)
    await session.flush()
    links = await seat_links(session, settings)
    taken = "Должность занята. Сначала завершите полномочия прежнего руководителя."
    if position in links:
        raise SeatError(taken)
    label = POSITIONS[position][0]
    office = await session.scalar(select(Office).where(Office.title == label))
    if office is None:
        office = await offices.create_office(session, title=label, description=None,
                                             responsibilities=list(POSITIONS[position][1]))
    office.is_active = True
    try:
        assignment = await offices.assign_office(
            session, office_id=office.id, user_id=user_id, appointed_by_id=chair.id,
            starts_at=today, ends_at=appointments.term_end(position, today))
    except offices.OfficeCapacityReached as exc:
        raise SeatError(taken) from exc
    if assignment is None:  # already appointed by hand in «Должности»
        assignment = await session.scalar(select(UserOffice).where(
            UserOffice.office_id == office.id, UserOffice.user_id == user_id, UserOffice.is_active.is_(True)))
        if (assignment is None or assignment.appointed_by != chair.id or assignment.id in links.values()
                or not is_assignment_active(assignment, today=today)):
            raise SeatError("У человека уже есть другое назначение на эту должность. Проверьте «Должности».")
    result = await appointments.seat(session, position, None, assignment.id, chair.id, today)
    await reconcile(session, settings, today)
    needs_department = position.removesuffix("_dep") in SEAT_DEPARTMENTS
    return {**result, "user_office_id": assignment.id,
            "department_missing": needs_department and not await seat_department_ids(session, [position])}


async def end_seat(session: AsyncSession, settings: Settings, position: str, chair: User, today: date) -> None:
    from app.services.position_management_service import end_appointment
    row = await session.get(UserOffice, (await seat_links(session, settings)).get(position) or 0)
    if row is None or position not in appointments.TERM_POSITIONS:
        raise SeatError("На этой должности сейчас никого нет.")
    await end_appointment(session, row, ended_by_id=chair.id, reason="Завершено председателем")
    await session.flush()
    await reconcile(session, settings, today)


async def reconcile(session: AsyncSession, settings: Settings, today: date) -> dict[str, int]:
    """Idempotent. Never touches administrators, other roles or rights given by hand."""
    result = {"opened": 0, "closed": 0, "released": 0}
    chair = settings.era_chair_user_id
    if not chair:
        return result
    # One writer at a time: the chair's own changes take the same lock.
    await session.execute(select(User.id).where(User.id == chair).with_for_update())
    await session.flush()
    result["released"] = await release_ended(session, settings, today)
    await session.flush()
    people = {uid: keys for uid, keys in (await roster(session, settings, today)).items() if uid != chair}
    states = {int(row.key.removeprefix(STATE)): row for row in await session.scalars(
        select(AppSetting).where(AppSetting.key.startswith(STATE, autoescape=True)))}
    for uid in sorted(set(people) | set(states)):
        user = await session.scalar(select(User).where(User.id == uid).with_for_update())
        state = states.get(uid)
        if user is None:
            await session.delete(state)
            continue
        given = dict(state.value) if state else {"role": None}
        old_role = user.role
        if uid in people and state is None and user.role in (Role.PARTICIPANT, Role.ACTIVIST):
            given["role"], user.role = str(user.role), Role.LEADER.value
        elif uid not in people and given["role"] and user.role == Role.LEADER:
            user.role = given["role"]
        for field, model, column, status, finder in (
                ("departments", UserDepartment, "department_id", "active", seat_department_ids),
                ("directions", UserDirection, "direction_id", "approved", seat_direction_ids)):
            before = set(given.get(field, []))
            wanted = await finder(session, people.get(uid, []))
            member = {getattr(row, column): row for row in await session.scalars(
                select(model).where(model.user_id == uid))}
            for did in wanted - set(member):
                session.add(model(user_id=uid, status=status, **{column: did}))
            for did in (before - wanted) & set(member):
                await session.delete(member[did])
            given[field] = sorted((before & wanted) | (wanted - set(member)))
        if uid not in people:
            await session.delete(state)
            result["closed"] += 1
        elif state is None:
            session.add(AppSetting(key=f"{STATE}{uid}", value=given))
            result["opened"] += 1
        elif state.value != given:
            state.value = given
        if old_role != user.role:
            await audit(session, actor_id=None, action="user.role_changed", entity_type="user", entity_id=uid,
                        old_value={"role": str(old_role)},
                        new_value={"role": str(user.role), "reason": "leadership_seat_2027"})
    await session.flush()
    from app.services.leader_space import route
    await route(session, await roster(session, settings, today), chair)
    return result


async def reconcile_job(settings: Settings, session_factory) -> None:
    async with session_factory() as session:
        result = await reconcile(session, settings, datetime.now(YEREVAN).date())
        await session.commit()
    if any(result.values()):
        logger.info("Leadership access opened=%s closed=%s released=%s", *result.values())
